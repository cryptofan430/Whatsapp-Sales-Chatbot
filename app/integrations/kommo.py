import logging
from typing import Any

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


class KommoClient:
    """Kommo CRM API v4 — leads, contacts, pipeline status."""

    def __init__(self) -> None:
        self.settings = get_settings()

    def is_configured(self) -> bool:
        return bool(self.settings.kommo_subdomain and self.settings.kommo_access_token)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.settings.kommo_access_token}",
            "Content-Type": "application/json",
        }

    async def _request(
        self, method: str, path: str, json: list | dict | None = None
    ) -> dict[str, Any] | list[Any] | None:
        if not self.is_configured():
            logger.warning("Kommo not configured; skipping %s %s", method, path)
            return None

        url = f"{self.settings.kommo_base_url}{path}"
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.request(
                method, url, headers=self._headers(), json=json
            )
            if response.status_code == 204:
                return {}
            response.raise_for_status()
            if not response.content:
                return {}
            return response.json()

    async def find_contact_by_phone(self, phone: str) -> dict | None:
        digits = "".join(c for c in phone if c.isdigit())
        data = await self._request("GET", f"/contacts?query={digits}")
        if not data or not isinstance(data, dict):
            return None
        embedded = data.get("_embedded", {})
        contacts = embedded.get("contacts", [])
        return contacts[0] if contacts else None

    async def create_contact(self, name: str, phone: str) -> dict | None:
        digits = "".join(c for c in phone if c.isdigit())
        payload = [
            {
                "name": name or digits,
                "custom_fields_values": [
                    {
                        "field_code": "PHONE",
                        "values": [{"value": digits, "enum_code": "MOB"}],
                    }
                ],
            }
        ]
        result = await self._request("POST", "/contacts", json=payload)
        if not result or not isinstance(result, dict):
            return None
        contacts = result.get("_embedded", {}).get("contacts", [])
        return contacts[0] if contacts else None

    async def create_lead(
        self,
        name: str,
        contact_id: int,
        status_id: int | None = None,
        price: float | None = None,
    ) -> dict | None:
        pipeline_id = self.settings.kommo_pipeline_id
        status_id = status_id or self.settings.kommo_status_new
        lead: dict[str, Any] = {
            "name": name,
            "pipeline_id": pipeline_id,
            "status_id": status_id,
            "_embedded": {"contacts": [{"id": contact_id}]},
        }
        if price is not None:
            lead["price"] = int(price)
        result = await self._request("POST", "/leads", json=[lead])
        if not result or not isinstance(result, dict):
            return None
        leads = result.get("_embedded", {}).get("leads", [])
        return leads[0] if leads else None

    async def update_lead_status(self, lead_id: int, status_id: int) -> dict | None:
        payload = [{"id": lead_id, "status_id": status_id}]
        return await self._request("PATCH", "/leads", json=payload)

    async def add_note(self, lead_id: int, text: str) -> dict | None:
        payload = [
            {
                "entity_id": lead_id,
                "note_type": "common",
                "params": {"text": text},
            }
        ]
        return await self._request("POST", f"/leads/{lead_id}/notes", json=payload)

    async def ensure_lead_for_phone(
        self, phone: str, contact_name: str | None = None
    ) -> tuple[int | None, int | None]:
        contact = await self.find_contact_by_phone(phone)
        if not contact:
            contact = await self.create_contact(contact_name or phone, phone)
        if not contact:
            return None, None

        contact_id = contact["id"]
        leads_data = await self._request("GET", f"/contacts/{contact_id}/leads")
        lead_id = None
        if isinstance(leads_data, dict):
            leads = leads_data.get("_embedded", {}).get("leads", [])
            if leads:
                lead_id = leads[0]["id"]

        if not lead_id:
            lead = await self.create_lead(
                name=f"WhatsApp — {phone}",
                contact_id=contact_id,
                status_id=self.settings.kommo_status_new,
            )
            lead_id = lead["id"] if lead else None

        return contact_id, lead_id
