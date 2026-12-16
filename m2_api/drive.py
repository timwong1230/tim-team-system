"""Read-only Google Drive connector. No dependency on Streamlit secrets."""
import json
import os

from fastapi import HTTPException


def configured():
    return bool(not os.getenv("M2_STAGING_DATABASE_URL") and os.getenv("M2_DRIVE_SERVICE_ACCOUNT_JSON"))


def service():
    if not configured():
        raise HTTPException(503, "未連接 Google Drive。")
    from google.oauth2.service_account import Credentials
    from googleapiclient.discovery import build

    try:
        creds = Credentials.from_service_account_info(
            json.loads(os.environ["M2_DRIVE_SERVICE_ACCOUNT_JSON"]),
            scopes=["https://www.googleapis.com/auth/drive.readonly"],
        )
        return build("drive", "v3", credentials=creds, cache_discovery=False)
    except (ValueError, KeyError, TypeError):
        raise HTTPException(503, "請檢查 Google Drive 服務設定。") from None
