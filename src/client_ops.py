"""Operações de cadastro de clientes usadas pela API.

Mesma regra para as duas telas: validação, troca de propriedade com limpeza opcional do
histórico antigo, status pela regra única do db.apply_status_rule e disparo da coleta.
"""
from __future__ import annotations

import re
import unicodedata

from sqlalchemy import delete

import db
import jobs
from list_properties import normalize_host

DEFAULT_PLATFORMS = ["Nuvemshop", "Tray", "VTEX", "Magento", "Loja Integrada", "LINX Commerce", "Shopify",
                     "Irroba", "WordPress", "WooCommerce", "Wake", "Bagy"]
EDITABLE = ("name", "domain", "main_url", "platform", "type", "conversion_event", "notes")


def slugify(text: str) -> str:
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def known_platforms() -> list[str]:
    return sorted({c["platform"] for c in db.list_clients() if c["platform"]} | set(DEFAULT_PLATFORMS))


def normalize_fields(data: dict) -> dict:
    """Limpa os campos editáveis (strings vazias viram None, domínio sem protocolo/www)."""
    out = {}
    for k in EDITABLE:
        if k not in data:
            continue
        v = data[k]
        v = v.strip() if isinstance(v, str) else v
        out[k] = v or None
    if "name" in out:
        out["name"] = out["name"] or ""
    if "domain" in out:
        raw = out["domain"] or ""
        out["domain"] = normalize_host(raw) or raw
    if out.get("type") not in (None, "ecommerce", "leads"):
        out["type"] = "ecommerce"
    return out


def validate(data: dict, client_id: int | None, slug: str | None = None) -> list[str]:
    errs = []
    if not data.get("name"):
        errs.append("Informe o nome.")
    if not data.get("domain"):
        errs.append("Informe o domínio.")
    others = [c for c in db.list_clients() if c["id"] != client_id]
    if slug is not None:
        if not re.fullmatch(r"[a-z0-9-]+", slug or ""):
            errs.append("Slug inválido: use letras minúsculas, números e hífen.")
        elif any(c["slug"] == slug for c in others):
            errs.append(f"Já existe um cliente com o slug {slug}.")
    if data.get("domain"):
        dup = [c["name"] for c in others if normalize_host(c["domain"]) == data["domain"]]
        if dup:
            errs.append(f"O domínio {data['domain']} já está cadastrado em: {', '.join(dup)}.")
    return errs


def history_to_clear(client: dict, ga4: str | None, gsc: str | None) -> dict:
    """Fontes cuja propriedade mudou e que já têm histórico coletado (de outra propriedade)."""
    counts = db.client_data_counts(client["id"])
    out = {}
    if ga4 != client["ga4_property_id"] and counts["ga4_daily"]:
        out["ga4"] = counts["ga4_daily"]
    if gsc != client["gsc_site"]:
        n = sum(v for k, v in counts.items() if k.startswith("gsc_"))
        if n:
            out["gsc"] = n
    return out


def clear_history(client_id: int, sources: list[str]) -> None:
    tables = {"ga4": [db.ga4_daily],
              "gsc": [db.gsc_daily, db.gsc_page_daily, db.gsc_query_daily, db.gsc_page_weekly, db.gsc_query_weekly]}
    with db.get_engine().begin() as conn:
        for s in sources:
            for t in tables[s]:
                conn.execute(delete(t).where(t.c.client_id == client_id))


class ValidationError(Exception):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def save_client(client: dict, data: dict, ga4: str | None, gsc: str | None, target_status: str,
                start_job: str | None, clear: bool = True) -> dict:
    """Salva campos + propriedades e aplica o status pela regra. Dispara a coleta se ficar ativo.

    `data` só precisa ter os campos alterados; os demais ficam como estão.
    """
    data = normalize_fields(data)
    merged = {**{k: client.get(k) for k in EDITABLE}, **data}
    errs = validate(merged, client["id"])
    if errs:
        raise ValidationError(errs)
    ga4, gsc = (ga4 or None), (gsc or None)
    to_clear = history_to_clear(client, ga4, gsc)
    cleared = []
    if to_clear and clear:
        clear_history(client["id"], list(to_clear))
        cleared = list(to_clear)
    if data:
        db.update_client(client["id"], **data)
    status, reasons = db.set_client_status(client["id"], target_status, ga4=ga4, gsc=gsc)
    log = jobs.start(start_job, client["slug"]) if status == "active" and start_job else None
    return {"status": status, "reasons": reasons, "reason_text": db.reason_text(db.format_reasons(reasons)),
            "cleared": cleared, "job_log": log.name if log else None}


def create_client(data: dict, slug: str | None, ga4: str | None, gsc: str | None, collect: bool = True) -> dict:
    data = normalize_fields(data)
    # Padrões do formulário: e-commerce com evento purchase
    data["type"] = data.get("type") or "ecommerce"
    if not data.get("conversion_event") and data["type"] == "ecommerce":
        data["conversion_event"] = "purchase"
    slug = slug if slug is not None else slugify(data.get("name", ""))
    errs = validate(data, None, slug)
    if errs:
        raise ValidationError(errs)
    cid, status, reasons = db.create_client({**data, "slug": slug, "ga4_property_id": ga4 or None,
                                             "gsc_site": gsc or None})
    log = jobs.start("backfill", slug) if status == "active" and collect else None
    return {"id": cid, "slug": slug, "status": status, "reasons": reasons,
            "reason_text": db.reason_text(db.format_reasons(reasons)), "job_log": log.name if log else None}
