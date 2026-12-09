"""Cache das propriedades GA4 e sites GSC da conta logada, com métricas de apoio.

    python src/properties.py --refresh     # recarrega tudo da API (mesmo que o botão da tela Clientes)

Para cada propriedade GA4: nome, ID, conta, data streams, sessões e transações dos últimos
28 dias e o último dia com sessões. Para cada site GSC: tipo (domínio ou prefixo) e cliques
dos últimos 28 dias.
"""
from __future__ import annotations

import argparse
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from typing import Callable

from sqlalchemy import delete, select

import db
from auth import ga4_admin_client, ga4_data_client, get_credentials, gsc_service
from collect import with_retry
from list_properties import fetch_ga4_properties, fetch_gsc_sites, normalize_host

Progress = Callable[[float, str], None]
WORKERS = 6
_local = threading.local()


def _ga4_client(creds):
    if not hasattr(_local, "ga4"):
        _local.ga4 = ga4_data_client(creds)
    return _local.ga4


def _ga4_metrics(creds, property_id: str) -> dict:
    """Uma consulta por propriedade: sessões/transações por dia nos últimos 400 dias."""
    from google.analytics.data_v1beta.types import DateRange, Dimension, Metric, RunReportRequest
    try:
        resp = with_retry(_ga4_client(creds).run_report, RunReportRequest(
            property=f"properties/{property_id}",
            date_ranges=[DateRange(start_date="400daysAgo", end_date="yesterday")],
            dimensions=[Dimension(name="date")],
            metrics=[Metric(name="sessions"), Metric(name="transactions")], limit=1000))
    except Exception as exc:  # noqa: BLE001
        return {"metrics_error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    since = date.today() - timedelta(days=28)
    sessions = transactions = 0
    last = None
    for r in resp.rows:
        d = r.dimension_values[0].value
        day = date(int(d[:4]), int(d[4:6]), int(d[6:]))
        s, t = float(r.metric_values[0].value or 0), float(r.metric_values[1].value or 0)
        if s > 0 and (last is None or day > last):
            last = day
        if day >= since:
            sessions += s
            transactions += t
    return {"sessions_28d": int(sessions), "transactions_28d": int(transactions), "last_data_date": last}


def _gsc_clicks(service, site: str) -> dict:
    end = date.today() - timedelta(days=3)
    try:
        resp = with_retry(service.searchanalytics().query(siteUrl=site, body={
            "startDate": (end - timedelta(days=27)).isoformat(), "endDate": end.isoformat(),
            "type": "web"}).execute)
        rows = resp.get("rows", [])
        return {"clicks_28d": int(rows[0]["clicks"]) if rows else 0}
    except Exception as exc:  # noqa: BLE001
        return {"metrics_error": f"{type(exc).__name__}: {str(exc)[:200]}"}


def refresh_cache(progress: Progress | None = None) -> dict:
    """Recarrega o cache inteiro a partir da API. Retorna contagens."""
    say = progress or (lambda f, m: print(f"[{f:4.0%}] {m}", flush=True))
    creds = get_credentials(interactive=False)
    say(0.02, "Lendo propriedades GA4 e data streams (Admin API)...")
    props = fetch_ga4_properties(creds)
    say(0.30, f"{len(props)} propriedades GA4. Lendo sites do Search Console...")
    sites = fetch_gsc_sites(creds)
    now = datetime.now(timezone.utc)

    rows = []
    done = 0
    say(0.35, f"Calculando sessões e transações dos últimos 28 dias ({len(props)} propriedades)...")
    with ThreadPoolExecutor(WORKERS) as pool:
        futures = {pool.submit(_ga4_metrics, creds, p.property_id): p for p in props}
        for fut in as_completed(futures):
            p = futures[fut]
            rows.append({"source": "ga4", "property_key": p.property_id, "name": p.name, "account": p.account,
                         "uris": " ".join(p.uris), "hosts": " ".join(sorted(p.hosts)), "gsc_type": None,
                         "permission": None, "clicks_28d": None, "refreshed_at": now,
                         "sessions_28d": None, "transactions_28d": None, "last_data_date": None,
                         "metrics_error": None, **fut.result()})
            done += 1
            if done % 20 == 0 or done == len(props):
                say(0.35 + 0.55 * done / max(len(props), 1), f"GA4: {done}/{len(props)} propriedades")

    say(0.92, f"Calculando cliques dos últimos 28 dias ({len(sites)} sites)...")
    service = gsc_service(creds)
    for s in sites:
        url = s["siteUrl"]
        rows.append({"source": "gsc", "property_key": url, "name": url, "account": None, "uris": url,
                     "hosts": normalize_host(url), "gsc_type": "domain" if url.startswith("sc-domain:") else "prefix",
                     "permission": s.get("permissionLevel"), "sessions_28d": None, "transactions_28d": None,
                     "last_data_date": None, "refreshed_at": now, "clicks_28d": None, "metrics_error": None,
                     **_gsc_clicks(service, url)})

    with db.get_engine().begin() as conn:  # troca o cache inteiro de uma vez
        conn.execute(delete(db.property_cache))
        for i in range(0, len(rows), 500):
            conn.execute(db.property_cache.insert(), rows[i:i + 500])
    say(1.0, f"Pronto: {len(props)} propriedades GA4 e {len(sites)} sites GSC.")
    return {"ga4": len(props), "gsc": len(sites)}


# ---------------------------------------------------------------- leitura do cache
def cached(source: str, include_ignored: bool = False) -> list[dict]:
    with db.get_engine().connect() as conn:
        rows = [dict(r._mapping) for r in conn.execute(
            select(db.property_cache).where(db.property_cache.c.source == source))]
    if not include_ignored:
        ignored = db.ignored_keys(source)
        rows = [r for r in rows if r["property_key"] not in ignored]
    return rows


def cache_refreshed_at() -> datetime | None:
    with db.get_engine().connect() as conn:
        value = conn.execute(select(db.property_cache.c.refreshed_at).limit(1)).scalar()
    if value and value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone() if value else None


def suggestions(source: str, domain: str, rows: list[dict]) -> list[str]:
    """Chaves cujo host (stream GA4 ou site GSC) é o domínio do cliente."""
    dom = normalize_host(domain)
    return [r["property_key"] for r in rows if dom and dom in (r["hosts"] or "").split()]


def linked_elsewhere(source: str, key: str, client_id: int | None) -> list[str]:
    col = "ga4_property_id" if source == "ga4" else "gsc_site"
    return [c["name"] for c in db.list_clients() if c[col] == key and c["id"] != client_id]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--refresh", action="store_true")
    if p.parse_args().refresh:
        db.init_db()
        print(refresh_cache())


if __name__ == "__main__":
    main()
