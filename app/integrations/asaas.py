import logging
from typing import Any

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


class AsaasClient:
    """Asaas payments — customers, payment links, status."""

    def __init__(self) -> None:
        self.settings = get_settings()

    def is_configured(self) -> bool:
        return bool(self.settings.asaas_api_key)

    def _headers(self) -> dict[str, str]:
        return {
            "access_token": self.settings.asaas_api_key,
            "Content-Type": "application/json",
        }

    async def _request(
        self, method: str, path: str, json: dict | None = None, params: dict | None = None
    ) -> dict[str, Any] | None:
        if not self.is_configured():
            logger.warning("Asaas not configured; skipping %s %s", method, path)
            return None

        url = f"{self.settings.asaas_base_url}/v3{path}"
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.request(
                method, url, headers=self._headers(), json=json, params=params
            )
            response.raise_for_status()
            return response.json()

    async def find_or_create_customer(
        self, name: str, phone: str, external_reference: str
    ) -> dict | None:
        digits = "".join(c for c in phone if c.isdigit())
        existing = await self._request(
            "GET", "/customers", params={"phone": digits, "limit": 1}
        )
        if existing and existing.get("data"):
            return existing["data"][0]

        payload = {
            "name": name or digits,
            "mobilePhone": digits,
            "externalReference": external_reference,
            "notificationDisabled": False,
        }
        return await self._request("POST", "/customers", json=payload)

    async def create_payment_link(
        self,
        customer_id: str,
        name: str,
        value: float,
        external_reference: str,
        callback_url: str | None = None,
    ) -> dict | None:
        payload: dict[str, Any] = {
            "name": name,
            "value": value,
            "billingType": self.settings.product_billing_type,
            "chargeType": "DETACHED",
            "customer": customer_id,
            "externalReference": external_reference,
            "dueDateLimitDays": 3,
        }
        if callback_url:
            payload["callback"] = {"successUrl": callback_url, "autoRedirect": True}

        return await self._request("POST", "/paymentLinks", json=payload)

    async def get_payment(self, payment_id: str) -> dict | None:
        return await self._request("GET", f"/payments/{payment_id}")

    async def list_payments_by_customer(
        self, customer_id: str, status: str | None = "RECEIVED"
    ) -> list[dict]:
        params: dict[str, Any] = {"customer": customer_id, "limit": 10}
        if status:
            params["status"] = status
        result = await self._request("GET", "/payments", params=params)
        if not result:
            return []
        return result.get("data", [])

    def extract_payment_url(self, payment_link: dict) -> str | None:
        return (
            payment_link.get("url")
            or payment_link.get("invoiceUrl")
            or payment_link.get("bankSlipUrl")
        )
