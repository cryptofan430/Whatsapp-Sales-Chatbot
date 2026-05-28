from dataclasses import dataclass, field
from typing import Any


@dataclass
class InboundMessage:
    phone: str
    text: str
    message_id: str | None = None
    contact_name: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class Session:
    phone: str
    step_id: str = "welcome"
    kommo_lead_id: int | None = None
    kommo_contact_id: int | None = None
    asaas_customer_id: str | None = None
    asaas_payment_id: str | None = None
    asaas_payment_link_id: str | None = None
    payment_url: str | None = None
    payment_status: str | None = None
    delivered: bool = False
