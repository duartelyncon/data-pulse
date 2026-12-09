"""Fluxo OAuth (conta Google do usuário) e clientes das APIs.

Uso direto:  python src/auth.py   -> faz o login (abre o navegador) e grava o token.
"""
from __future__ import annotations

import sys

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

from config import CLIENT_SECRET_PATH, TOKEN_PATH

SCOPES = [
    "https://www.googleapis.com/auth/analytics.readonly",
    "https://www.googleapis.com/auth/webmasters.readonly",
]


def _login() -> Credentials:
    if not CLIENT_SECRET_PATH.exists():
        sys.exit(
            f"Arquivo do cliente OAuth não encontrado em {CLIENT_SECRET_PATH}.\n"
            "Baixe o JSON do cliente OAuth (tipo App para computador) no Google Cloud e salve nesse caminho."
        )
    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET_PATH), SCOPES)
    print("Abrindo o navegador para login. Use a conta Google com acesso às propriedades dos clientes.")
    return flow.run_local_server(port=0, prompt="consent", open_browser=True)


def get_credentials(interactive: bool = True) -> Credentials:
    """Carrega o token salvo, renova se expirado ou faz login (se interactive)."""
    creds: Credentials | None = None
    if TOKEN_PATH.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)

    if creds and creds.valid:
        return creds

    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except RefreshError:
            creds = None  # token revogado ou inválido: refazer login

    if not creds or not creds.valid:
        if not interactive:
            raise RuntimeError("Sem token válido. Rode `python src/auth.py` para fazer login.")
        creds = _login()

    TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
    return creds


def ga4_data_client(creds: Credentials | None = None):
    from google.analytics.data_v1beta import BetaAnalyticsDataClient

    return BetaAnalyticsDataClient(credentials=creds or get_credentials(), transport="rest")


def ga4_admin_client(creds: Credentials | None = None):
    from google.analytics.admin_v1beta import AnalyticsAdminServiceClient

    return AnalyticsAdminServiceClient(credentials=creds or get_credentials(), transport="rest")


def gsc_service(creds: Credentials | None = None):
    from googleapiclient.discovery import build

    return build("searchconsole", "v1", credentials=creds or get_credentials(), cache_discovery=False)


if __name__ == "__main__":
    get_credentials()
    print(f"Login concluído. Token salvo em {TOKEN_PATH.relative_to(TOKEN_PATH.parents[1])}.")
