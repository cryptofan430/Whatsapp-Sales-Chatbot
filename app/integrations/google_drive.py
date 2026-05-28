import logging
from typing import Any

from google.oauth2 import service_account
from googleapiclient.discovery import build

from app.config import get_settings

logger = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]


class GoogleDriveClient:
    """Verify and share digital material from Google Drive."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self._service = None

    def is_configured(self) -> bool:
        return bool(
            self.settings.google_application_credentials
            and self.settings.google_drive_file_id
        )

    def _get_service(self):
        if self._service is not None:
            return self._service
        creds = service_account.Credentials.from_service_account_file(
            self.settings.google_application_credentials,
            scopes=SCOPES,
        )
        self._service = build("drive", "v3", credentials=creds, cache_discovery=False)
        return self._service

    def get_file_metadata(self, file_id: str | None = None) -> dict[str, Any] | None:
        if not self.is_configured():
            logger.warning("Google Drive not configured")
            return None

        file_id = file_id or self.settings.google_drive_file_id
        service = self._get_service()
        return (
            service.files()
            .get(fileId=file_id, fields="id,name,mimeType,webViewLink,webContentLink")
            .execute()
        )

    def get_delivery_link(self, file_id: str | None = None) -> str | None:
        meta = self.get_file_metadata(file_id)
        if not meta:
            return None
        return meta.get("webViewLink") or meta.get("webContentLink")

    def list_folder_files(self, folder_id: str | None = None) -> list[dict[str, Any]]:
        folder_id = folder_id or self.settings.google_drive_folder_id
        if not folder_id or not self.settings.google_application_credentials:
            return []

        service = self._get_service()
        result = (
            service.files()
            .list(
                q=f"'{folder_id}' in parents and trashed=false",
                fields="files(id,name,webViewLink)",
                pageSize=50,
            )
            .execute()
        )
        return result.get("files", [])
