"""Retenção do detalhe por página e por consulta do GSC.

    python src/retention.py --build     # gera/completa gsc_page_weekly e gsc_query_weekly
    python src/retention.py --verify    # confere semanal x soma do diário, por cliente e semana
    python src/retention.py --purge     # apaga o diário antigo (só se a conferência passar)
    python src/retention.py --vacuum    # devolve o espaço ao disco (SQLite)
    python src/retention.py --all       # build + verify + purge (o que o collect.py chama)

Regras:
- gsc_daily e ga4_daily nunca são tocados (totais diários completos, para sempre).
- Detalhe diário de páginas/consultas: mantido nos últimos `retention.page_query_daily_days`
  dias. O corte é alinhado à segunda-feira, para só agregar semanas inteiras.
- Antes do corte: agregado por semana. Uma semana que já tem agregado nunca é recalculada,
  porque o diário dela pode já ter sido apagado (ou ter voltado só em parte num backfill).
- O purge só acontece depois da conferência: cliques e impressões de cada (cliente, semana)
  precisam bater exatamente com a soma do diário. Qualquer divergência cancela o purge.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta

from sqlalchemy import text

import db
from config import settings

TABLES = {  # tabela diária -> (tabela semanal, coluna do item)
    "gsc_page_daily": ("gsc_page_weekly", "page"),
    "gsc_query_daily": ("gsc_query_weekly", "query"),
}


def cfg() -> dict:
    return settings().get("retention", {})


def cutoff(today: date | None = None) -> date:
    """Primeiro dia mantido no diário: segunda-feira da semana de (hoje - N dias)."""
    days = int(cfg().get("page_query_daily_days", 180))
    d = (today or date.today()) - timedelta(days=days)
    return d - timedelta(days=d.weekday())


def _week_expr(col: str = "date") -> str:
    """Expressão SQL da segunda-feira da semana de `col`."""
    dialect = db.get_engine().dialect.name
    if dialect == "sqlite":
        return f"date({col}, 'weekday 0', '-6 days')"
    if dialect == "postgresql":
        return f"date_trunc('week', {col})::date"
    raise NotImplementedError(dialect)


def build(cut: date) -> dict:
    """Agrega semanas anteriores ao corte que ainda não têm agregado. Retorna linhas inseridas."""
    wk = _week_expr("d.date")
    out = {}
    with db.get_engine().begin() as conn:
        for daily, (weekly, item) in TABLES.items():
            res = conn.execute(text(f"""
                INSERT INTO {weekly} (client_id, week_start, {item}, clicks, impressions, ctr, position, days)
                SELECT d.client_id, {wk} AS week_start, d.{item},
                       SUM(d.clicks), SUM(d.impressions),
                       CASE WHEN SUM(d.impressions) > 0 THEN 1.0 * SUM(d.clicks) / SUM(d.impressions) END,
                       CASE WHEN SUM(d.impressions) > 0
                            THEN SUM(d.position * d.impressions) / SUM(d.impressions) END,
                       COUNT(*)
                FROM {daily} d
                WHERE d.date < :cut
                  AND NOT EXISTS (SELECT 1 FROM {weekly} w
                                  WHERE w.client_id = d.client_id AND w.week_start = {wk})
                GROUP BY d.client_id, {wk}, d.{item}
            """), {"cut": cut})
            out[weekly] = res.rowcount
    return out


def verify(cut: date) -> list[dict]:
    """Compara, por (tabela, cliente, semana), a soma do diário com o agregado semanal."""
    wk = _week_expr()
    rows = []
    with db.get_engine().connect() as conn:
        for daily, (weekly, item) in TABLES.items():
            res = conn.execute(text(f"""
                WITH d AS (
                    SELECT client_id, {wk} AS week_start, SUM(clicks) c, SUM(impressions) i,
                           COUNT(DISTINCT {item}) n
                    FROM {daily} WHERE date < :cut GROUP BY client_id, {wk}
                ), w AS (
                    SELECT client_id, week_start, SUM(clicks) c, SUM(impressions) i, COUNT(*) n
                    FROM {weekly} WHERE week_start < :cut GROUP BY client_id, week_start
                )
                SELECT d.client_id, d.week_start, d.c, d.i, d.n, w.c, w.i, w.n
                FROM d LEFT JOIN w ON w.client_id = d.client_id AND w.week_start = d.week_start
            """), {"cut": cut})
            for cid, week, dc, di, dn, wc, wi, wn in res:
                rows.append({"table": daily, "client_id": cid, "week": str(week),
                             "daily_clicks": dc, "weekly_clicks": wc, "daily_impr": di, "weekly_impr": wi,
                             "daily_items": dn, "weekly_items": wn,
                             "ok": dc == wc and di == wi and dn == wn})
    return rows


def purge(cut: date) -> dict:
    out = {}
    with db.get_engine().begin() as conn:
        for daily in TABLES:
            out[daily] = conn.execute(text(f"DELETE FROM {daily} WHERE date < :cut"), {"cut": cut}).rowcount
    return out


def vacuum() -> None:
    engine = db.get_engine()
    if engine.dialect.name == "sqlite":
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text("PRAGMA wal_checkpoint(TRUNCATE)"))
            conn.execute(text("VACUUM"))


def run_all(verbose: bool = True) -> bool:
    """build + verify + purge, registrado em collection_log (source='retention').

    Retorna False (sem apagar nada) se a conferência falhar.
    """
    cut = cutoff()
    log_id = db.log_start(None, "retention", None, cut)
    try:
        ok, summary, purged_total = _run_all(cut, verbose)
    except Exception as exc:
        db.log_finish(log_id, "error", error=f"{type(exc).__name__}: {exc}")
        raise
    db.log_finish(log_id, "ok" if ok else "error", rows=purged_total, details=summary,
                  error=None if ok else "conferência semanal x diário divergente; nada apagado")
    return ok


def _run_all(cut: date, verbose: bool) -> tuple[bool, str, int]:
    built = build(cut)
    checks = verify(cut)
    bad = [c for c in checks if not c["ok"]]
    if verbose:
        print(f"Retenção: corte {cut}; semanais inseridas {built}; "
              f"{len(checks)} (cliente, semana) conferidos, {len(bad)} divergentes.")
    if bad:
        print("Retenção CANCELADA: divergências entre semanal e diário. Nada foi apagado.")
        for c in bad[:20]:
            print("  ", c)
        return False, f"corte {cut}; resumidas {built}; {len(bad)} divergências", 0
    purged = purge(cut)
    summary = (f"corte {cut}; resumidas em semanal: páginas {built['gsc_page_weekly']}, consultas "
               f"{built['gsc_query_weekly']}; apagadas do diário: páginas {purged['gsc_page_daily']}, "
               f"consultas {purged['gsc_query_daily']}; {len(checks)} semanas conferidas")
    if verbose:
        print(f"Retenção: {summary}")
    return True, summary, sum(purged.values())


def _print_verify(cut: date) -> bool:
    checks = verify(cut)
    names = {c["id"]: c["name"] for c in db.list_clients()}
    agg: dict = {}
    for c in checks:
        k = (names.get(c["client_id"], c["client_id"]), c["table"])
        a = agg.setdefault(k, {"weeks": 0, "bad": 0, "dc": 0, "wc": 0, "di": 0, "wi": 0, "from": c["week"], "to": c["week"]})
        a["weeks"] += 1
        a["bad"] += 0 if c["ok"] else 1
        a["dc"] += c["daily_clicks"] or 0
        a["wc"] += c["weekly_clicks"] or 0
        a["di"] += c["daily_impr"] or 0
        a["wi"] += c["weekly_impr"] or 0
        a["from"], a["to"] = min(a["from"], c["week"]), max(a["to"], c["week"])
    print(f"Corte: {cut} (diário mantido a partir desta data)\n")
    print(f"{'Cliente':<26}{'tabela':<17}{'semanas':>8}  {'período':<23}{'cliques diário':>15}{'semanal':>10}"
          f"{'impr. diário':>14}{'semanal':>12}{'diverg.':>9}")
    for (name, table), a in sorted(agg.items()):
        print(f"{name:<26}{table.replace('gsc_', '').replace('_daily', ''):<17}{a['weeks']:>8}  "
              f"{a['from'] + ' a ' + a['to']:<23}{a['dc']:>15}{a['wc']:>10}{a['di']:>14}{a['wi']:>12}{a['bad']:>9}")
    bad = sum(a["bad"] for a in agg.values())
    print(f"\n{len(checks)} combinações (tabela, cliente, semana) conferidas; {bad} divergentes.")
    return bad == 0


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--build", action="store_true")
    p.add_argument("--verify", action="store_true")
    p.add_argument("--purge", action="store_true")
    p.add_argument("--vacuum", action="store_true")
    p.add_argument("--all", action="store_true")
    a = p.parse_args()
    db.init_db()
    cut = cutoff()
    if a.all:
        ok = run_all()
        if a.vacuum and ok:
            vacuum()
        sys.exit(0 if ok else 1)
    if a.build:
        print("Semanais inseridas:", build(cut))
    if a.verify:
        _print_verify(cut)
    if a.purge:
        bad = [c for c in verify(cut) if not c["ok"]]
        if bad:
            sys.exit(f"Purge cancelado: {len(bad)} divergências. Nada foi apagado.")
        print("Linhas apagadas:", purge(cut))
    if a.vacuum:
        vacuum()
        print("VACUUM concluído.")


if __name__ == "__main__":
    main()
