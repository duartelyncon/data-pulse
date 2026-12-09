"""Caminhos e configurações do projeto (lidos de .env e config.yaml)."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


def _path(env_name: str, default: str) -> Path:
    value = Path(os.getenv(env_name, default))
    return value if value.is_absolute() else ROOT_DIR / value


CLIENT_SECRET_PATH = _path("GOOGLE_CLIENT_SECRET_PATH", "credentials/client_secret.json")
TOKEN_PATH = _path("GOOGLE_TOKEN_PATH", "credentials/token.json")
# Carga inicial: só é lida quando a tabela clients está vazia. Depois, a fonte da verdade é o banco.
# A carteira real fica em data/ (fora do Git); clientes.exemplo.csv mostra o formato.
CLIENTS_CSV_PATH = _path("CLIENTS_CSV_PATH", "data/clientes.inicial.csv")
DATA_DIR = ROOT_DIR / "data"


def database_url() -> str:
    url = os.getenv("DATABASE_URL", "sqlite:///data/dashboard.db")
    if url.startswith("sqlite:///") and not url.startswith("sqlite:////"):
        # caminho relativo do SQLite resolvido a partir da raiz do projeto
        rel = url[len("sqlite:///"):]
        if not Path(rel).is_absolute():
            db_path = ROOT_DIR / rel
            db_path.parent.mkdir(parents=True, exist_ok=True)
            url = f"sqlite:///{db_path.as_posix()}"
    return url


@lru_cache(maxsize=1)
def settings() -> dict:
    with open(ROOT_DIR / "config.yaml", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}
