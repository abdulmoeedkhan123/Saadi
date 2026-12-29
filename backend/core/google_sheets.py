import json
from urllib.parse import quote

import requests
from django.conf import settings


SHEETS_API_ROOT = "https://sheets.googleapis.com/v4/spreadsheets"
SHEETS_SCOPE = "https://www.googleapis.com/auth/spreadsheets"


class GoogleSheetsConfigurationError(Exception):
    pass


class GoogleSheetsSchemaError(Exception):
    pass


class GoogleSheetsServiceError(Exception):
    def __init__(self, status_code=None):
        super().__init__("Google Sheets request failed.")
        self.status_code = status_code


class GoogleSheetsClient:
    def __init__(self, spreadsheet_id, session):
        self.spreadsheet_id = spreadsheet_id
        self.session = session

    @classmethod
    def from_settings(cls):
        spreadsheet_id = settings.GOOGLE_SHEETS_SPREADSHEET_ID
        credentials_json = settings.GOOGLE_SHEETS_SERVICE_ACCOUNT_JSON
        if not spreadsheet_id or not credentials_json:
            raise GoogleSheetsConfigurationError(
                "Google Sheets integration is not configured."
            )

        try:
            service_account_info = json.loads(credentials_json)
        except json.JSONDecodeError as error:
            raise GoogleSheetsConfigurationError(
                "Google Sheets service account configuration is invalid."
            ) from error
        if not isinstance(service_account_info, dict):
            raise GoogleSheetsConfigurationError(
                "Google Sheets service account configuration is invalid."
            )

        try:
            from google.auth.exceptions import GoogleAuthError
            from google.auth.transport.requests import AuthorizedSession
            from google.oauth2.service_account import Credentials
        except ImportError as error:
            raise GoogleSheetsConfigurationError(
                "Google authentication dependencies are not installed."
            ) from error

        try:
            credentials = Credentials.from_service_account_info(
                service_account_info,
                scopes=[SHEETS_SCOPE],
            )
        except (GoogleAuthError, TypeError, ValueError) as error:
            raise GoogleSheetsConfigurationError(
                "Google Sheets service account configuration is invalid."
            ) from error

        return cls(
            spreadsheet_id,
            AuthorizedSession(credentials),
        )

    def _request(self, method, range_name, *, params=None, body=None):
        spreadsheet_id = quote(self.spreadsheet_id, safe="")
        encoded_range = quote(range_name, safe="")
        url = f"{SHEETS_API_ROOT}/{spreadsheet_id}/values/{encoded_range}"
        try:
            response = self.session.request(
                method,
                url,
                params=params,
                json=body,
                timeout=15,
            )
            response.raise_for_status()
        except requests.RequestException as error:
            status_code = (
                error.response.status_code
                if error.response is not None
                else None
            )
            raise GoogleSheetsServiceError(status_code) from error

        try:
            return response.json()
        except ValueError as error:
            raise GoogleSheetsServiceError() from error

    def get_values(self, range_name):
        response = self._request(
            "GET",
            range_name,
            params={"valueRenderOption": "FORMATTED_VALUE"},
        )
        if not isinstance(response, dict):
            raise GoogleSheetsServiceError()
        values = response.get("values", [])
        if not isinstance(values, list):
            raise GoogleSheetsServiceError()
        return values

    def append_values(self, range_name, values):
        return self._request(
            "POST",
            range_name,
            params={
                "valueInputOption": "RAW",
                "insertDataOption": "INSERT_ROWS",
                "includeValuesInResponse": "true",
            },
            body={"values": [values]},
        )

    def update_values(self, range_name, values):
        return self._request(
            "PUT",
            range_name,
            params={"valueInputOption": "RAW"},
            body={"values": [values]},
        )
