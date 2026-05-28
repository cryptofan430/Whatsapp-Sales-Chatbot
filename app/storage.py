import sqlite3
from contextlib import contextmanager
from pathlib import Path

from app.config import get_settings
from app.models import Session


def _ensure_db(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                phone TEXT PRIMARY KEY,
                step_id TEXT NOT NULL,
                kommo_lead_id INTEGER,
                kommo_contact_id INTEGER,
                asaas_customer_id TEXT,
                asaas_payment_id TEXT,
                asaas_payment_link_id TEXT,
                payment_url TEXT,
                payment_status TEXT,
                delivered INTEGER DEFAULT 0
            )
            """
        )


@contextmanager
def _connection():
    path = Path(get_settings().database_path)
    _ensure_db(path)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def get_session(phone: str) -> Session:
    with _connection() as conn:
        row = conn.execute(
            "SELECT * FROM sessions WHERE phone = ?", (phone,)
        ).fetchone()
        if not row:
            return Session(phone=phone)
        return Session(
            phone=row["phone"],
            step_id=row["step_id"],
            kommo_lead_id=row["kommo_lead_id"],
            kommo_contact_id=row["kommo_contact_id"],
            asaas_customer_id=row["asaas_customer_id"],
            asaas_payment_id=row["asaas_payment_id"],
            asaas_payment_link_id=row["asaas_payment_link_id"],
            payment_url=row["payment_url"],
            payment_status=row["payment_status"],
            delivered=bool(row["delivered"]),
        )


def save_session(session: Session) -> None:
    with _connection() as conn:
        conn.execute(
            """
            INSERT INTO sessions (
                phone, step_id, kommo_lead_id, kommo_contact_id,
                asaas_customer_id, asaas_payment_id, asaas_payment_link_id,
                payment_url, payment_status, delivered
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(phone) DO UPDATE SET
                step_id = excluded.step_id,
                kommo_lead_id = excluded.kommo_lead_id,
                kommo_contact_id = excluded.kommo_contact_id,
                asaas_customer_id = excluded.asaas_customer_id,
                asaas_payment_id = excluded.asaas_payment_id,
                asaas_payment_link_id = excluded.asaas_payment_link_id,
                payment_url = excluded.payment_url,
                payment_status = excluded.payment_status,
                delivered = excluded.delivered
            """,
            (
                session.phone,
                session.step_id,
                session.kommo_lead_id,
                session.kommo_contact_id,
                session.asaas_customer_id,
                session.asaas_payment_id,
                session.asaas_payment_link_id,
                session.payment_url,
                session.payment_status,
                int(session.delivered),
            ),
        )
