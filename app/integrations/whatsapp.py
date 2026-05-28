import logging

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


class WhatsAppClient:
    def __init__(self) -> None:
        self.settings = get_settings()

    @property
    def _messages_url(self) -> str:
        pid = self.settings.whatsapp_phone_number_id
        return f"https://graph.facebook.com/v21.0/{pid}/messages"

    def is_configured(self) -> bool:
        return bool(
            self.settings.whatsapp_access_token
            and self.settings.whatsapp_phone_number_id
        )

    async def send_text(self, to: str, body: str) -> dict | None:
        if not self.is_configured():
            logger.warning("WhatsApp not configured; message not sent: %s", body[:80])
            return None

        phone = "".join(c for c in to if c.isdigit())
        payload = {
            "messaging_product": "whatsapp",
            "to": phone,
            "type": "text",
            "text": {"body": body},
        }
        headers = {
            "Authorization": f"Bearer {self.settings.whatsapp_access_token}",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                self._messages_url, json=payload, headers=headers
            )
            response.raise_for_status()
            return response.json()

    async def send_document_link(self, to: str, url: str, caption: str = "") -> dict | None:
        if not self.is_configured():
            logger.warning("WhatsApp not configured; document link not sent")
            return None

        phone = "".join(c for c in to if c.isdigit())
        payload = {
            "messaging_product": "whatsapp",
            "to": phone,
            "type": "text",
            "text": {"body": f"{caption}\n{url}".strip()},
        }
        headers = {
            "Authorization": f"Bearer {self.settings.whatsapp_access_token}",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                self._messages_url, json=payload, headers=headers
            )
            response.raise_for_status()
            return response.json()
