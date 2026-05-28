from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_host: str = "0.0.0.0"
    app_port: int = 8000
    app_secret_key: str = "change-me"
    webhook_base_url: str = "http://localhost:8000"

    whatsapp_access_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_verify_token: str = "kommo-chatbot-verify"

    kommo_subdomain: str = ""
    kommo_access_token: str = ""
    kommo_pipeline_id: int = 0
    kommo_status_new: int = 0
    kommo_status_payment_pending: int = 0
    kommo_status_paid: int = 0
    kommo_status_delivered: int = 0

    asaas_api_key: str = ""
    asaas_env: str = "sandbox"
    asaas_webhook_token: str = ""

    product_name: str = "Material Digital"
    product_value: float = 97.0
    product_billing_type: str = "UNDEFINED"

    google_application_credentials: str = ""
    google_drive_folder_id: str = ""
    google_drive_file_id: str = ""

    make_webhook_secret: str = ""

    database_path: str = "./data/sessions.db"
    funnel_config_path: str = "./config/funnel.yaml"

    @property
    def asaas_base_url(self) -> str:
        if self.asaas_env == "production":
            return "https://api.asaas.com"
        return "https://sandbox.asaas.com"

    @property
    def kommo_base_url(self) -> str:
        return f"https://{self.kommo_subdomain}.kommo.com/api/v4"


@lru_cache
def get_settings() -> Settings:
    return Settings()


def project_root() -> Path:
    return Path(__file__).resolve().parent.parent
