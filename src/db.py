"""Camada de acesso ao banco (SQLAlchemy Core).

Todo acesso ao banco passa por aqui. Para migrar de SQLite para Postgres basta
trocar DATABASE_URL no .env; o upsert usa ON CONFLICT, suportado pelos dois.
"""
from __future__ import annotations

import csv
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Iterable

from sqlalchemy import (
    Column, Date, DateTime, Float, ForeignKey, Integer, MetaData, String, Table, Text,
    UniqueConstraint, create_engine, delete, event, func, insert, select, update,
)
from sqlalchemy.engine import Engine

from config import CLIENTS_CSV_PATH, database_url, settings

metadata = MetaData()


def _now() -> datetime:
    return datetime.now(timezone.utc)


clients = Table(
    "clients", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("slug", String(100), nullable=False, unique=True),
    Column("name", String(200), nullable=False),
    Column("domain", String(200), nullable=False),
    Column("main_url", String(500)),
    Column("platform", String(100)),
    Column("type", String(20), nullable=False, default="ecommerce"),  # ecommerce | leads
    Column("ga4_property_id", String(30)),
    Column("gsc_site", String(300)),
    Column("conversion_event", String(100)),
    Column("status", String(20), nullable=False, default="pending"),  # active | pending | inactive
    Column("pending_reason", String(200)),  # códigos separados por vírgula (ver PENDING_REASONS)
    # Quando o status/fontes foram decididos (por você ou pelo --apply). NULL = ainda não triado:
    # só esses clientes podem ser preenchidos automaticamente pelo list_properties.py --apply.
    Column("triaged_at", DateTime(timezone=True)),
    Column("notes", Text),
    Column("created_at", DateTime(timezone=True), default=_now),
    Column("updated_at", DateTime(timezone=True), default=_now, onupdate=_now),
)

_metric_cols = lambda: [  # noqa: E731
    Column("clicks", Integer, nullable=False, default=0),
    Column("impressions", Integer, nullable=False, default=0),
    Column("ctr", Float),
    Column("position", Float),
]

gsc_daily = Table(
    "gsc_daily", metadata,
    Column("client_id", Integer, ForeignKey("clients.id", ondelete="CASCADE"), primary_key=True),
    Column("date", Date, primary_key=True),
    *_metric_cols(),
)

gsc_page_daily = Table(
    "gsc_page_daily", metadata,
    Column("client_id", Integer, ForeignKey("clients.id", ondelete="CASCADE"), primary_key=True),
    Column("date", Date, primary_key=True),
    Column("page", Text, primary_key=True),
    *_metric_cols(),
)

gsc_query_daily = Table(
    "gsc_query_daily", metadata,
    Column("client_id", Integer, ForeignKey("clients.id", ondelete="CASCADE"), primary_key=True),
    Column("date", Date, primary_key=True),
    Column("query", Text, primary_key=True),
    *_metric_cols(),
)

# Agregados semanais (semana começando na segunda) do detalhe diário mais antigo que
# retention.page_query_daily_days. Somam todas as linhas diárias da semana (sem corte de top N),
# para que cliques e impressões batam com a soma do diário. ctr = clicks/impressions;
# position = média ponderada por impressões; days = dias da semana em que o item apareceu.
gsc_page_weekly = Table(
    "gsc_page_weekly", metadata,
    Column("client_id", Integer, ForeignKey("clients.id", ondelete="CASCADE"), primary_key=True),
    Column("week_start", Date, primary_key=True),
    Column("page", Text, primary_key=True),
    *_metric_cols(),
    Column("days", Integer, nullable=False, default=0),
)

gsc_query_weekly = Table(
    "gsc_query_weekly", metadata,
    Column("client_id", Integer, ForeignKey("clients.id", ondelete="CASCADE"), primary_key=True),
    Column("week_start", Date, primary_key=True),
    Column("query", Text, primary_key=True),
    *_metric_cols(),
    Column("days", Integer, nullable=False, default=0),
)

ga4_daily = Table(
    "ga4_daily", metadata,
    Column("client_id", Integer, ForeignKey("clients.id", ondelete="CASCADE"), primary_key=True),
    Column("date", Date, primary_key=True),
    Column("channel_group", String(100), primary_key=True),
    Column("sessions", Integer, nullable=False, default=0),
    Column("engaged_sessions", Integer, nullable=False, default=0),
    Column("users", Integer, nullable=False, default=0),
    Column("key_events", Float, nullable=False, default=0),
    Column("transactions", Integer, nullable=False, default=0),
    Column("revenue", Float, nullable=False, default=0),
)

annotations = Table(
    "annotations", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("client_id", Integer, ForeignKey("clients.id", ondelete="CASCADE"), nullable=False),
    Column("date", Date, nullable=False),
    Column("type", String(50), nullable=False),
    Column("text", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), default=_now),
)

alerts = Table(
    # Um alerta é identificado por (cliente, tipo, métrica). Enquanto a condição vale, o mesmo
    # registro aberto é atualizado a cada rodada (last_seen, valores, severidade); quando deixa
    # de valer, é encerrado (status='closed'). Se a condição voltar depois, nasce um registro novo.
    "alerts", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("client_id", Integer, ForeignKey("clients.id", ondelete="CASCADE"), nullable=False),
    Column("type", String(50), nullable=False),  # ver alerts.ALERT_TYPES
    Column("metric", String(50), nullable=False),
    Column("severity", String(20), nullable=False),  # critical | attention | positive
    Column("status", String(10), nullable=False, default="open"),  # open | closed
    Column("date", Date, nullable=False),  # último dia completo considerado na última avaliação
    Column("first_seen", DateTime(timezone=True), nullable=False, default=_now),
    Column("last_seen", DateTime(timezone=True), nullable=False, default=_now),
    Column("closed_at", DateTime(timezone=True)),
    Column("current_value", Float),
    Column("reference_value", Float),
    Column("change_pct", Float),
    Column("text", Text),
    Column("command", Text),  # não usado (a ferramenta de dataLayer não é integrada)
    Column("review", String(10), nullable=False, default="new"),  # new | seen | resolved
    Column("review_note", Text),
    Column("reviewed_at", DateTime(timezone=True)),
)

# Última leitura das propriedades GA4 e sites GSC da conta logada, com métricas de apoio
# para escolher a propriedade certa. Renovada pelo botão "Recarregar propriedades do Google".
property_cache = Table(
    "property_cache", metadata,
    Column("source", String(10), primary_key=True),  # ga4 | gsc
    Column("property_key", String(300), primary_key=True),  # ID GA4 ou siteUrl GSC
    Column("name", String(300)),  # GA4: nome da propriedade
    Column("account", String(300)),  # GA4: conta
    Column("uris", Text),  # GA4: URLs dos data streams, separadas por espaço
    Column("hosts", Text),  # hosts normalizados (sem www), separados por espaço
    Column("gsc_type", String(10)),  # GSC: domain | prefix
    Column("permission", String(50)),  # GSC: nível de permissão
    Column("sessions_28d", Integer),
    Column("transactions_28d", Integer),
    Column("last_data_date", Date),  # GA4: último dia com sessões
    Column("clicks_28d", Integer),  # GSC
    Column("metrics_error", Text),
    Column("refreshed_at", DateTime(timezone=True), default=_now),
)

ignored_properties = Table(
    "ignored_properties", metadata,
    Column("source", String(10), primary_key=True),  # ga4 | gsc
    Column("property_key", String(300), primary_key=True),  # ID da propriedade GA4 ou siteUrl do GSC
    Column("reason", Text),
    Column("created_at", DateTime(timezone=True), default=_now),
)

collection_log = Table(
    "collection_log", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("client_id", Integer, ForeignKey("clients.id", ondelete="CASCADE")),
    Column("source", String(10), nullable=False),  # ga4 | gsc
    Column("started_at", DateTime(timezone=True), nullable=False, default=_now),
    Column("finished_at", DateTime(timezone=True)),
    Column("status", String(20), nullable=False, default="running"),  # running | ok | error
    Column("date_from", Date),
    Column("date_to", Date),
    Column("rows", Integer),
    Column("error_message", Text),
    Column("details", Text),  # resumo livre (ex.: linhas resumidas/apagadas pela retenção)
)


# ---------------------------------------------------------------- engine
_engine: Engine | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        url = database_url()
        # timeout maior: a coleta agendada e um backfill disparado pela tela podem gravar ao mesmo tempo
        connect_args = {"timeout": 30} if url.startswith("sqlite") else {}
        _engine = create_engine(url, future=True, connect_args=connect_args)
        if url.startswith("sqlite"):
            @event.listens_for(_engine, "connect")
            def _sqlite_pragmas(dbapi_conn, _):  # noqa: ANN001
                cur = dbapi_conn.cursor()
                cur.execute("PRAGMA foreign_keys=ON")
                cur.execute("PRAGMA journal_mode=WAL")
                cur.close()
    return _engine


def _migrate(engine: Engine) -> None:
    """Migrações simples de bancos criados por versões anteriores."""
    from sqlalchemy import inspect, text
    cols = {c["name"] for c in inspect(engine).get_columns("clients")}
    log_cols = {c["name"] for c in inspect(engine).get_columns("collection_log")}
    if "details" not in log_cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE collection_log ADD COLUMN details TEXT"))
    alert_cols = {c["name"] for c in inspect(engine).get_columns("alerts")}
    if "status" not in alert_cols:  # estrutura antiga, nunca usada: recria
        with engine.begin() as conn:
            if conn.execute(text("SELECT COUNT(*) FROM alerts")).scalar():
                raise RuntimeError("Tabela alerts antiga com dados: migração manual necessária.")
            conn.execute(text("DROP TABLE alerts"))
        alerts.create(engine)
    if "triaged_at" not in cols:
        # Clientes que já existiam quando a coluna foi criada foram triados manualmente
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE clients ADD COLUMN triaged_at TIMESTAMP"))
            conn.execute(text("UPDATE clients SET triaged_at = :now"), {"now": _now()})
    if "status" not in cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE clients ADD COLUMN status VARCHAR(20) NOT NULL DEFAULT 'pending'"))
            conn.execute(text("ALTER TABLE clients ADD COLUMN pending_reason VARCHAR(200)"))
            if "active" in cols:
                conn.execute(text("UPDATE clients SET status = CASE WHEN active = 1 THEN 'active' ELSE 'inactive' END"))
                conn.execute(text("ALTER TABLE clients DROP COLUMN active"))
        # reaplica a regra: 'active' sem as fontes exigidas vira 'pending'
        for c in list_clients():
            set_client_status(c["id"], c["status"])


def init_db() -> None:
    """Cria as tabelas e importa o clientes.inicial.csv se a tabela clients estiver vazia."""
    engine = get_engine()
    metadata.create_all(engine)
    _migrate(engine)
    with engine.begin() as conn:
        count = conn.execute(select(func.count()).select_from(clients)).scalar_one()
    if count == 0 and CLIENTS_CSV_PATH.exists():
        n = import_clients_csv(CLIENTS_CSV_PATH)
        print(f"Banco inicializado: {n} clientes importados de {CLIENTS_CSV_PATH.name}.")


# ---------------------------------------------------------------- clients
# ---- status e pendências
STATUSES = ("active", "pending", "inactive")
STATUS_LABELS = {"active": "ativo", "pending": "pendente", "inactive": "inativo"}
PENDING_REASONS = {  # código -> (rótulo no CSV, texto na interface)
    "ga4_ambiguous": ("ga4_ambiguo", "Propriedade GA4 ambígua"),
    "gsc_ambiguous": ("gsc_ambiguo", "Site do GSC ambíguo"),
    "no_ga4": ("sem_ga4", "Sem GA4"),
    "no_gsc": ("sem_gsc", "Sem GSC"),
    "no_data": ("sem_dados", "Propriedade vinculada sem dados"),
}
_REASON_FROM_LABEL = {label: code for code, (label, _) in PENDING_REASONS.items()}
_STATUS_FROM_LABEL = {label: code for code, label in STATUS_LABELS.items()}


def required_sources() -> set[str]:
    return set(settings().get("clients", {}).get("required_sources", ["ga4", "gsc"]))


def parse_reasons(value: str | None) -> list[str]:
    """Aceita códigos ou rótulos do CSV, separados por vírgula ou ponto e vírgula."""
    out = []
    for part in (value or "").replace(";", ",").split(","):
        code = _REASON_FROM_LABEL.get(part.strip(), part.strip())
        if code in PENDING_REASONS and code not in out:
            out.append(code)
    return out


def format_reasons(codes: list[str]) -> str | None:
    return ",".join(codes) if codes else None


def reason_text(value: str | None) -> str:
    return "; ".join(PENDING_REASONS[c][1] for c in parse_reasons(value))


def apply_status_rule(status: str, ga4: str | None, gsc: str | None,
                      reasons: list[str] | None = None) -> tuple[str, list[str]]:
    """Regra única de status. Retorna (status, motivos).

    - Fonte preenchida remove os motivos daquela fonte.
    - Sem nenhum motivo restante, cada fonte exigida vazia gera no_ga4/no_gsc
      (motivos informados explicitamente são mantidos como estão).
    - 'active' sem todas as fontes exigidas (config.yaml) vira 'pending'.
    - Cliente 'active' não guarda motivo.
    """
    reasons = list(reasons or [])
    for source, value in (("ga4", ga4), ("gsc", gsc)):
        if value:
            reasons = [r for r in reasons if r not in (f"{source}_ambiguous", f"no_{source}")]
    missing = [s for s, v in (("ga4", ga4), ("gsc", gsc)) if not v and s in required_sources()]
    if not reasons:
        reasons = [f"no_{s}" for s in missing]
    if status == "active" and missing:
        status = "pending"
    return status, ([] if status == "active" else reasons)


# Colunas do CSV (português) -> colunas do banco (inglês)
CSV_TO_DB = {
    "slug": "slug", "nome": "name", "dominio": "domain", "url_principal": "main_url",
    "plataforma": "platform", "tipo": "type", "ga4_property_id": "ga4_property_id",
    "gsc_site": "gsc_site", "evento_conversao": "conversion_event", "status": "status",
    "motivo_pendencia": "pending_reason", "observacoes": "notes",
}


def _csv_row_to_client(row: dict) -> dict:
    data = {db_col: (row.get(csv_col) or "").strip() or None for csv_col, db_col in CSV_TO_DB.items()}
    raw = (data["status"] or "").lower()
    explicit = raw in _STATUS_FROM_LABEL or raw in STATUSES
    if explicit:
        status = _STATUS_FROM_LABEL.get(raw, raw)
    else:  # formato antigo: coluna ativo sim/nao
        legacy = (row.get("ativo") or "").strip().lower()
        status = "inactive" if legacy in ("nao", "não", "0", "false") else "active"
    status, reasons = apply_status_rule(status, data["ga4_property_id"], data["gsc_site"],
                                        parse_reasons(data["pending_reason"]))
    data["status"], data["pending_reason"] = status, format_reasons(reasons)
    # Status explícito no CSV (coluna status) = decisão sua: conta como triado
    data["triaged_at"] = _now() if explicit else None
    return data


def export_clients_csv(path: Path) -> int:
    """Exporta a tabela clients no formato do clientes.inicial.csv."""
    rows = list_clients()
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(CSV_TO_DB))
        writer.writeheader()
        for c in rows:
            out = {csv_col: c.get(db_col) or "" for csv_col, db_col in CSV_TO_DB.items()}
            out["status"] = STATUS_LABELS[c["status"]]
            out["motivo_pendencia"] = ";".join(PENDING_REASONS[r][0] for r in parse_reasons(c["pending_reason"]))
            writer.writerow(out)
    return len(rows)


def import_clients_csv(path: Path) -> int:
    """Importa clientes de um CSV no formato do clientes.inicial.csv. Retorna quantos foram inseridos.

    Só insere slugs que ainda não existem no banco. Cliente existente nunca é alterado
    (nem status, nem propriedades, nem nenhum outro campo): o banco é a fonte da verdade.
    """
    with open(path, encoding="utf-8-sig", newline="") as fh:
        rows = [_csv_row_to_client(r) for r in csv.DictReader(fh) if (r.get("slug") or "").strip()]
    inserted = 0
    with get_engine().begin() as conn:
        for data in rows:
            exists = conn.execute(select(clients.c.id).where(clients.c.slug == data["slug"])).first()
            if exists is None:
                conn.execute(insert(clients).values(**data))
                inserted += 1
    return inserted


def list_clients(status: str | Iterable[str] | None = None, slugs: Iterable[str] | None = None) -> list[dict]:
    stmt = select(clients).order_by(clients.c.name)
    if status:
        stmt = stmt.where(clients.c.status.in_([status] if isinstance(status, str) else list(status)))
    if slugs:
        stmt = stmt.where(clients.c.slug.in_(list(slugs)))
    with get_engine().connect() as conn:
        return [dict(r._mapping) for r in conn.execute(stmt)]


def get_client(slug: str) -> dict | None:
    found = list_clients(slugs=[slug])
    return found[0] if found else None


def update_client(client_id: int, **values) -> None:
    with get_engine().begin() as conn:
        conn.execute(update(clients).where(clients.c.id == client_id).values(**values))


_KEEP = object()


def set_client_status(client_id: int, status: str, ga4=_KEEP, gsc=_KEEP,
                      reasons: list[str] | None = None) -> tuple[str, list[str]]:
    """Grava status e fontes passando pela regra e marca o cliente como triado.

    ga4/gsc omitidos mantêm o valor atual. Retorna o status e os motivos efetivamente
    gravados: 'active' sem as fontes exigidas vira 'pending'. Sem `reasons`, mantém
    os motivos já gravados.
    """
    if status not in STATUSES:
        raise ValueError(f"status inválido: {status}")
    with get_engine().connect() as conn:
        cur = dict(conn.execute(select(clients).where(clients.c.id == client_id)).one()._mapping)
    ga4 = cur["ga4_property_id"] if ga4 is _KEEP else (ga4 or None)
    gsc = cur["gsc_site"] if gsc is _KEEP else (gsc or None)
    if reasons is None:
        reasons = parse_reasons(cur["pending_reason"])
    final, final_reasons = apply_status_rule(status, ga4, gsc, reasons)
    update_client(client_id, status=final, pending_reason=format_reasons(final_reasons),
                  ga4_property_id=ga4, gsc_site=gsc, triaged_at=_now())
    return final, final_reasons


def create_client(data: dict, status: str = "active") -> tuple[int, str, list[str]]:
    """Cadastra um cliente pela interface (já triado). Retorna (id, status, motivos)."""
    with get_engine().begin() as conn:
        res = conn.execute(insert(clients).values(
            **{k: v for k, v in data.items() if k not in ("status", "pending_reason", "reasons")},
            status="pending", created_at=_now(), updated_at=_now()))
        cid = res.inserted_primary_key[0]
    final, reasons = set_client_status(cid, status, reasons=data.get("reasons"))
    return cid, final, reasons


def delete_client(client_id: int) -> None:
    """Apaga o cliente e TODO o histórico coletado dele (cascata)."""
    child_tables = (gsc_daily, gsc_page_daily, gsc_query_daily, gsc_page_weekly, gsc_query_weekly,
                    ga4_daily, annotations, alerts, collection_log)
    with get_engine().begin() as conn:
        for t in child_tables:  # explícito, sem depender de PRAGMA foreign_keys
            conn.execute(delete(t).where(t.c.client_id == client_id))
        conn.execute(delete(clients).where(clients.c.id == client_id))


def client_data_counts(client_id: int) -> dict:
    out = {}
    with get_engine().connect() as conn:
        for t in (gsc_daily, gsc_page_daily, gsc_query_daily, gsc_page_weekly, gsc_query_weekly, ga4_daily):
            out[t.name] = conn.execute(select(func.count()).select_from(t).where(t.c.client_id == client_id)).scalar()
    return out


def export_clients_csv_text() -> str:
    import io
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "clientes.csv"
        export_clients_csv(path)
        return path.read_text(encoding="utf-8")


# ---------------------------------------------------------------- anotações
ANNOTATION_TYPES = ["Migração", "Troca de tema/layout", "Mudança no GTM/tracking", "Publicação de conteúdo",
                    "Mudança técnica de SEO", "Campanha/promoção", "Problema no site", "Outro"]


def list_annotations(client_id: int | None = None) -> list[dict]:
    stmt = select(annotations, clients.c.name.label("client")).join(clients, clients.c.id == annotations.c.client_id)
    if client_id:
        stmt = stmt.where(annotations.c.client_id == client_id)
    with get_engine().connect() as conn:
        return [dict(r._mapping) for r in conn.execute(stmt.order_by(annotations.c.date.desc()))]


def save_annotation(client_id: int, day: date, type_: str, text_: str, annotation_id: int | None = None) -> int:
    values = {"client_id": client_id, "date": day, "type": type_, "text": text_.strip()}
    with get_engine().begin() as conn:
        if annotation_id:
            conn.execute(update(annotations).where(annotations.c.id == annotation_id).values(**values))
            return annotation_id
        return conn.execute(insert(annotations).values(**values, created_at=_now())).inserted_primary_key[0]


def delete_annotation(annotation_id: int) -> None:
    with get_engine().begin() as conn:
        conn.execute(delete(annotations).where(annotations.c.id == annotation_id))


def count_pending() -> int:
    with get_engine().connect() as conn:
        return conn.execute(select(func.count()).select_from(clients)
                            .where(clients.c.status == "pending")).scalar_one()


def ignored_keys(source: str) -> set[str]:
    with get_engine().connect() as conn:
        return set(conn.execute(select(ignored_properties.c.property_key)
                                .where(ignored_properties.c.source == source)).scalars())


def ignore_property(source: str, key: str, reason: str | None = None) -> None:
    upsert(ignored_properties, [{"source": source, "property_key": key, "reason": reason,
                                 "created_at": _now()}])


def unignore_property(source: str, key: str) -> None:
    with get_engine().begin() as conn:
        conn.execute(delete(ignored_properties).where(ignored_properties.c.source == source,
                                                      ignored_properties.c.property_key == key))


# ---------------------------------------------------------------- dados
def _insert_stmt(table: Table):
    dialect = get_engine().dialect.name
    if dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert as dialect_insert
    elif dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert as dialect_insert
    else:  # pragma: no cover
        raise NotImplementedError(f"Upsert não implementado para {dialect}")
    return dialect_insert(table)


def upsert(table: Table, rows: list[dict], chunk_size: int = 500) -> int:
    """Insere ou atualiza pela chave primária da tabela."""
    if not rows:
        return 0
    pk = [c.name for c in table.primary_key.columns]
    with get_engine().begin() as conn:
        for i in range(0, len(rows), chunk_size):
            chunk = rows[i:i + chunk_size]
            stmt = _insert_stmt(table).values(chunk)
            update_cols = {c: stmt.excluded[c] for c in chunk[0] if c not in pk}
            conn.execute(stmt.on_conflict_do_update(index_elements=pk, set_=update_cols))
    return len(rows)


def replace_days(table: Table, client_id: int, days: Iterable[date], rows: list[dict]) -> int:
    """Apaga e regrava os dias informados (para tabelas de top N, em que itens saem do ranking)."""
    days = list(days)
    with get_engine().begin() as conn:
        if days:
            conn.execute(delete(table).where(table.c.client_id == client_id, table.c.date.in_(days)))
        for i in range(0, len(rows), 500):
            conn.execute(insert(table), rows[i:i + 500])
    return len(rows)


def replace_range(table: Table, client_id: int, start: date, end: date, rows: list[dict]) -> int:
    """Apaga e regrava o intervalo [start, end] de um cliente numa única transação."""
    with get_engine().begin() as conn:
        conn.execute(delete(table).where(table.c.client_id == client_id, table.c.date >= start,
                                         table.c.date <= end))
        for i in range(0, len(rows), 500):
            conn.execute(insert(table), rows[i:i + 500])
    return len(rows)


def max_date(table: Table, client_id: int) -> date | None:
    with get_engine().connect() as conn:
        return conn.execute(select(func.max(table.c.date)).where(table.c.client_id == client_id)).scalar()


# ---------------------------------------------------------------- log
def log_start(client_id: int, source: str, date_from: date, date_to: date) -> int:
    with get_engine().begin() as conn:
        res = conn.execute(insert(collection_log).values(
            client_id=client_id, source=source, date_from=date_from, date_to=date_to,
            started_at=_now(), status="running"))
        return res.inserted_primary_key[0]


def log_finish(log_id: int, status: str, rows: int | None = None, error: str | None = None,
               details: str | None = None) -> None:
    with get_engine().begin() as conn:
        conn.execute(update(collection_log).where(collection_log.c.id == log_id).values(
            finished_at=_now(), status=status, rows=rows, error_message=error, details=details))
