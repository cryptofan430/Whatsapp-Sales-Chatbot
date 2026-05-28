import logging
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse

from app.config import get_settings
from app.funnel import FunnelEngine
from app.models import InboundMessage

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="WhatsApp Sales Chatbot",
    description="Kommo + Asaas + Google Drive + Make integrations",
    version="1.0.0",
)

engine = FunnelEngine()


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


# --- WhatsApp Cloud API webhooks ---


@app.get("/webhooks/whatsapp")
async def whatsapp_verify(
    hub_mode: str = Query(None, alias="hub.mode"),
    hub_verify_token: str = Query(None, alias="hub.verify_token"),
    hub_challenge: str = Query(None, alias="hub.challenge"),
):
    settings = get_settings()
    if hub_mode == "subscribe" and hub_verify_token == settings.whatsapp_verify_token:
        return PlainTextResponse(hub_challenge or "")
    raise HTTPException(status_code=403, detail="Verification failed")


@app.post("/webhooks/whatsapp")
async def whatsapp_inbound(request: Request) -> dict[str, str]:
    body = await request.json()
    for entry in body.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            for msg in value.get("messages", []):
                if msg.get("type") != "text":
                    continue
                phone = msg.get("from", "")
                text = msg.get("text", {}).get("body", "")
                contact = _contact_name(value, phone)
                await engine.handle_message(
                    InboundMessage(
                        phone=phone,
                        text=text,
                        message_id=msg.get("id"),
                        contact_name=contact,
                        raw=body,
                    )
                )
    return {"status": "received"}


def _contact_name(value: dict, phone: str) -> str | None:
    for c in value.get("contacts", []):
        if c.get("wa_id") == phone:
            return c.get("profile", {}).get("name")
    return None


# --- Make.com scenario webhook (generic inbound) ---


@app.post("/webhooks/make")
async def make_inbound(
    request: Request,
    x_make_secret: str | None = Header(None, alias="X-Make-Secret"),
) -> dict[str, str]:
    settings = get_settings()
    if settings.make_webhook_secret and x_make_secret != settings.make_webhook_secret:
        raise HTTPException(status_code=401, detail="Invalid Make secret")

    payload = await request.json()
    phone = payload.get("phone") or payload.get("from") or payload.get("wa_id")
    text = payload.get("text") or payload.get("message") or payload.get("body", "")
    if not phone:
        raise HTTPException(status_code=422, detail="phone is required")

    await engine.handle_message(
        InboundMessage(
            phone=str(phone),
            text=str(text),
            contact_name=payload.get("name"),
            raw=payload,
        )
    )
    return {"status": "processed"}


# --- Asaas payment webhooks ---


@app.post("/webhooks/asaas")
async def asaas_webhook(
    request: Request,
    asaas_access_token: str | None = Header(None, alias="asaas-access-token"),
) -> dict[str, str]:
    settings = get_settings()
    if settings.asaas_webhook_token and asaas_access_token != settings.asaas_webhook_token:
        raise HTTPException(status_code=401, detail="Invalid Asaas token")

    event = await request.json()
    payment = event.get("payment", event)
    status = payment.get("status", "")
    external_ref = payment.get("externalReference") or payment.get("customer")

    if event.get("event") in (
        "PAYMENT_RECEIVED",
        "PAYMENT_CONFIRMED",
        "PAYMENT_RECEIVED_IN_CASH",
    ) or status in ("RECEIVED", "CONFIRMED", "RECEIVED_IN_CASH"):
        phone = _resolve_phone_from_payment(payment, external_ref)
        if phone:
            await engine.on_payment_confirmed(
                phone=phone,
                payment_id=payment.get("id", ""),
                status=status or event.get("event", ""),
            )

    return {"status": "ok"}


def _resolve_phone_from_payment(payment: dict, external_ref: Any) -> str | None:
    if external_ref and isinstance(external_ref, str):
        digits = "".join(c for c in external_ref if c.isdigit())
        if len(digits) >= 10:
            return external_ref
    customer = payment.get("customer")
    if isinstance(customer, dict):
        return customer.get("mobilePhone") or customer.get("phone")
    return None


@app.get("/payments/success")
async def payment_success_redirect() -> PlainTextResponse:
    return PlainTextResponse(
        "Pagamento recebido! Volte ao WhatsApp — enviaremos o material em instantes."
    )
