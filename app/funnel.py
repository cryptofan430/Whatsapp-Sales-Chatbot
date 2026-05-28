import logging
from pathlib import Path
from typing import Any

import yaml

from app.config import get_settings, project_root
from app.integrations.asaas import AsaasClient
from app.integrations.google_drive import GoogleDriveClient
from app.integrations.kommo import KommoClient
from app.integrations.whatsapp import WhatsAppClient
from app.models import InboundMessage, Session
from app.storage import get_session, save_session

logger = logging.getLogger(__name__)


class FunnelEngine:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.whatsapp = WhatsAppClient()
        self.kommo = KommoClient()
        self.asaas = AsaasClient()
        self.drive = GoogleDriveClient()
        self._config = self._load_funnel()

    def _load_funnel(self) -> dict[str, Any]:
        path = Path(self.settings.funnel_config_path)
        if not path.is_absolute():
            path = project_root() / path
        with path.open(encoding="utf-8") as f:
            return yaml.safe_load(f)

    def _step(self, step_id: str) -> dict[str, Any] | None:
        return self._config.get("steps", {}).get(step_id)

    def _format(self, text: str, session: Session) -> str:
        delivery = self.drive.get_delivery_link() or "(link não configurado)"
        return text.format(
            product_value=f"{self.settings.product_value:.2f}".replace(".", ","),
            payment_url=session.payment_url or "",
            delivery_link=delivery,
        )

    async def handle_message(self, message: InboundMessage) -> list[str]:
        session = get_session(message.phone)
        replies: list[str] = []

        normalized = message.text.strip().lower()
        if normalized in ("0", "menu") and message.text != "__advance__":
            session.step_id = self._config.get("start", "welcome")
            save_session(session)

        step = self._step(session.step_id)
        if not step:
            session.step_id = self._config.get("start", "welcome")
            save_session(session)
            step = self._step(session.step_id)

        await self._sync_kommo(session, message)
        replies.extend(await self._process_step(step, message, session))

        for reply in replies:
            if reply:
                await self.whatsapp.send_text(message.phone, reply)

        return replies

    async def _process_step(
        self, step: dict[str, Any], message: InboundMessage, session: Session
    ) -> list[str]:
        step_type = step.get("type")
        if step_type == "options":
            return await self._handle_options(step, message, session)
        if step_type == "action":
            return await self._handle_action(step, message, session)
        if step_type == "message":
            text = self._format(step.get("text", ""), session)
            session.step_id = step.get("next", session.step_id)
            save_session(session)
            return [text]
        return ["Desculpe, não entendi. Digite *0* para o menu."]

    async def _sync_kommo(self, session: Session, message: InboundMessage) -> None:
        if not self.kommo.is_configured():
            return
        contact_id, lead_id = await self.kommo.ensure_lead_for_phone(
            message.phone, message.contact_name
        )
        if contact_id:
            session.kommo_contact_id = contact_id
        if lead_id:
            session.kommo_lead_id = lead_id
        save_session(session)

    async def _handle_options(
        self, step: dict, message: InboundMessage, session: Session
    ) -> list[str]:
        key = message.text.strip().lower()
        options = step.get("options", [])
        matched = next(
            (o for o in options if o.get("key", "").lower() == key),
            None,
        )

        if not matched:
            lines = [step.get("text", "Escolha uma opção:")]
            for opt in options:
                lines.append(f"*{opt['key']}* — {opt['label']}")
            return ["\n".join(lines)]

        next_step = matched.get("next")
        if next_step:
            session.step_id = next_step
            save_session(session)
            next_message = InboundMessage(phone=message.phone, text="__advance__")
            return await self._process_step(
                self._step(next_step) or step, next_message, session
            )

        return [step.get("text", "")]

    async def _handle_action(
        self, step: dict, message: InboundMessage, session: Session
    ) -> list[str]:
        if message.text == "__advance__":
            inner = self._step(session.step_id)
            if inner and inner.get("type") == "action":
                action = inner.get("action")
            else:
                return []
        else:
            action = step.get("action")

        if action == "create_payment_link":
            return await self._action_payment_link(step, session)
        if action == "verify_and_deliver":
            return await self._action_verify_deliver(step, session, message)
        if action == "kommo_handoff":
            return await self._action_handoff(step, session)

        return ["Ação não configurada."]

    async def _action_payment_link(
        self, step: dict, session: Session
    ) -> list[str]:
        customer = await self.asaas.find_or_create_customer(
            name=session.phone,
            phone=session.phone,
            external_reference=session.phone,
        )
        if not customer:
            return [step.get("failure_message", "Erro ao criar cliente de pagamento.")]

        session.asaas_customer_id = customer["id"]
        link = await self.asaas.create_payment_link(
            customer_id=customer["id"],
            name=self.settings.product_name,
            value=self.settings.product_value,
            external_reference=session.phone,
            callback_url=f"{self.settings.webhook_base_url}/payments/success",
        )
        if not link:
            return [step.get("failure_message", "Erro ao gerar link.")]

        session.asaas_payment_link_id = link.get("id")
        session.payment_url = self.asaas.extract_payment_url(link)
        session.payment_status = "PENDING"
        session.step_id = step.get("next", session.step_id)
        save_session(session)

        if session.kommo_lead_id and self.settings.kommo_status_payment_pending:
            await self.kommo.update_lead_status(
                session.kommo_lead_id, self.settings.kommo_status_payment_pending
            )
            await self.kommo.add_note(
                session.kommo_lead_id,
                f"Link de pagamento gerado: {session.payment_url}",
            )

        msg = self._format(step.get("success_message", ""), session)
        return [msg]

    async def _action_verify_deliver(
        self, step: dict, session: Session, message: InboundMessage
    ) -> list[str]:
        paid = session.payment_status in ("RECEIVED", "CONFIRMED", "RECEIVED_IN_CASH")

        if not paid and session.asaas_customer_id:
            payments = await self.asaas.list_payments_by_customer(
                session.asaas_customer_id, status="RECEIVED"
            )
            if payments:
                session.asaas_payment_id = payments[0]["id"]
                session.payment_status = payments[0].get("status")
                paid = True
                save_session(session)

        if not paid:
            return [step.get("pending_message", step.get("failure_message", ""))]

        if session.delivered:
            delivery = self.drive.get_delivery_link()
            return [
                self._format(
                    step.get("success_message", "Material: {delivery_link}"), session
                )
            ]

        delivery = self.drive.get_delivery_link()
        if not delivery:
            return ["Pagamento OK, mas o arquivo ainda não está configurado no Drive."]

        session.delivered = True
        session.step_id = step.get("next", session.step_id)
        save_session(session)

        if session.kommo_lead_id:
            if self.settings.kommo_status_paid:
                await self.kommo.update_lead_status(
                    session.kommo_lead_id, self.settings.kommo_status_paid
                )
            if self.settings.kommo_status_delivered:
                await self.kommo.update_lead_status(
                    session.kommo_lead_id, self.settings.kommo_status_delivered
                )
            await self.kommo.add_note(
                session.kommo_lead_id, "Material digital entregue via WhatsApp."
            )

        await self.whatsapp.send_document_link(
            message.phone, delivery, caption="Seu material digital"
        )
        return [self._format(step.get("success_message", ""), session)]

    async def _action_handoff(self, step: dict, session: Session) -> list[str]:
        if session.kommo_lead_id:
            await self.kommo.add_note(
                session.kommo_lead_id,
                "Cliente solicitou atendimento humano via chatbot.",
            )
        session.step_id = step.get("next", session.step_id)
        save_session(session)
        return [step.get("success_message", "Atendente notificado.")]

    async def on_payment_confirmed(self, phone: str, payment_id: str, status: str) -> None:
        session = get_session(phone)
        session.asaas_payment_id = payment_id
        session.payment_status = status
        save_session(session)

        if session.kommo_lead_id and self.settings.kommo_status_paid:
            await self.kommo.update_lead_status(
                session.kommo_lead_id, self.settings.kommo_status_paid
            )

        delivery = self.drive.get_delivery_link()
        if delivery and not session.delivered:
            session.delivered = True
            save_session(session)
            await self.whatsapp.send_document_link(
                phone, delivery, caption="Pagamento confirmado! Seu material:"
            )
            if session.kommo_lead_id and self.settings.kommo_status_delivered:
                await self.kommo.update_lead_status(
                    session.kommo_lead_id, self.settings.kommo_status_delivered
                )
