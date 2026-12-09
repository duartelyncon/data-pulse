"""API local do dashboard (FastAPI). Escuta só em 127.0.0.1.

    .venv\\Scripts\\python.exe src\\api.py            # http://127.0.0.1:8600  (docs em /api/docs)

Reaproveita as funções existentes (metrics, alerts, db, properties, jobs, client_ops).
Proteções para uso local: só aceita Host localhost/127.0.0.1 (contra DNS rebinding) e as
rotas de escrita exigem o cabeçalho X-Dashboard: 1 (uma página de outro site não consegue
enviá-lo sem permissão de CORS, que esta API não concede).
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
from datetime import date, datetime
from pathlib import Path
from typing import Literal

sys.path.insert(0, str(Path(__file__).parent))

from fastapi import Body, FastAPI, File, HTTPException, Query, Request, UploadFile  # noqa: E402
from fastapi.middleware.trustedhost import TrustedHostMiddleware  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse, Response  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel  # noqa: E402

import alerts  # noqa: E402
import api_data as data  # noqa: E402
import client_ops  # noqa: E402
import db  # noqa: E402
import properties  # noqa: E402

HOST = "127.0.0.1"
PORT = int(os.getenv("DASHBOARD_API_PORT", "8600"))
WRITE_HEADER = "x-dashboard"

app = FastAPI(title="Dashboard de clientes — API local", docs_url="/api/docs", openapi_url="/api/openapi.json",
              redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])


@app.middleware("http")
async def require_write_header(request: Request, call_next):
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get(WRITE_HEADER) != "1":
        return JSONResponse({"detail": "Escrita recusada: falta o cabeçalho X-Dashboard: 1."}, status_code=403)
    return await call_next(request)


def ok(payload) -> JSONResponse:
    return JSONResponse(data.clean(payload))


def _client_or_404(slug: str) -> dict:
    c = db.get_client(slug)
    if not c:
        raise HTTPException(404, f"Cliente não encontrado: {slug}")
    return c


def _period_args(period: str | None, start: date | None, end: date | None):
    if period and period not in data.PERIOD_PRESETS:
        raise HTTPException(400, f"Período inválido: use {', '.join(data.PERIOD_PRESETS)} ou start/end.")
    if (start is None) != (end is None):
        raise HTTPException(400, "Informe start e end juntos.")
    if start and end and start > end:
        raise HTTPException(400, "start depois de end.")
    return period, start, end


# ================================================================ leitura
@app.get("/api/status", tags=["geral"], summary="Cabeçalho e menu: contagens, última coleta, alertas, rotina diária")
def get_status():
    return ok(data.status())


@app.get("/api/meta", tags=["geral"], summary="Listas para formulários (tipos, plataformas, motivos, períodos)")
def get_meta():
    return ok({"annotation_types": db.ANNOTATION_TYPES, "platforms": client_ops.known_platforms(),
               "pending_reasons": {k: v[1] for k, v in db.PENDING_REASONS.items()},
               "statuses": data.STATUS_LABEL, "alert_types": alerts.ALERT_TYPES,
               "severities": data.SEVERITY_LABEL, "reviews": data.REVIEW_LABEL,
               "periods": list(data.PERIOD_PRESETS), "required_sources": sorted(db.required_sources())})


@app.get("/api/overview", tags=["visão geral"], summary="Uma linha por cliente ativo, ordenada pelas maiores quedas")
def get_overview():
    return ok(data.overview())


@app.get("/api/clients", tags=["clientes"], summary="Carteira completa (todos os status)")
def get_clients():
    return ok(data.clients_list())


@app.get("/api/clients/export", tags=["clientes"], summary="Exporta a carteira em CSV (formato do clientes.inicial.csv)")
def export_clients():
    return Response(db.export_clients_csv_text().encode("utf-8"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="clientes.csv"'})


@app.get("/api/clients/{slug}", tags=["cliente"], summary="Cadastro, semáforo, datas com dados e contagens")
def get_client(slug: str):
    d = data.client_detail(slug)
    if d is None:
        raise HTTPException(404, f"Cliente não encontrado: {slug}")
    return ok(d)


@app.get("/api/clients/{slug}/summary", tags=["cliente"], summary="KPIs do período contra o período anterior")
def get_client_summary(slug: str, period: str | None = None, start: date | None = None, end: date | None = None):
    _client_or_404(slug)
    return ok(data.client_summary(slug, *_period_args(period, start, end)))


@app.get("/api/clients/{slug}/series", tags=["cliente"], summary="Séries GSC e GA4 (orgânico e por canal) + anotações")
def get_client_series(slug: str, period: str | None = None, start: date | None = None, end: date | None = None,
                      grain: Literal["day", "week", "month"] = "day",
                      compare: Literal["none", "prev", "yoy"] = "none"):
    _client_or_404(slug)
    return ok(data.client_series(slug, *_period_args(period, start, end), grain=grain, compare=compare))


@app.get("/api/clients/{slug}/channels", tags=["cliente"], summary="Sessões por canal no período e no anterior")
def get_client_channels(slug: str, period: str | None = None, start: date | None = None, end: date | None = None):
    _client_or_404(slug)
    return ok(data.client_channels(slug, *_period_args(period, start, end)))


@app.get("/api/clients/{slug}/movers", tags=["cliente"], summary="Páginas ou consultas que mais ganharam/perderam (A vs B)")
def get_client_movers(slug: str, kind: Literal["page", "query"] = "page", a_start: date | None = None,
                      a_end: date | None = None, b_start: date | None = None, b_end: date | None = None,
                      n: int | None = Query(None, ge=1, le=500)):
    _client_or_404(slug)
    a = (a_start, a_end) if a_start and a_end else None
    b = (b_start, b_end) if b_start and b_end else None
    return ok(data.client_movers(slug, kind, a, b, n))


@app.get("/api/clients/{slug}/candidates", tags=["propriedades"],
         summary="Propriedades GA4 e sites GSC candidatos para o cliente (★ pelo domínio, vínculos)")
def get_client_candidates(slug: str, domain: str | None = None):
    c = _client_or_404(slug)
    return ok(data.candidates(domain or c["domain"], c))


@app.get("/api/clients/{slug}/history-check", tags=["propriedades"],
         summary="Quantas linhas de histórico seriam apagadas ao trocar a propriedade")
def get_history_check(slug: str, ga4: str | None = None, gsc: str | None = None):
    c = _client_or_404(slug)
    return ok({"to_clear": client_ops.history_to_clear(c, ga4 or None, gsc or None)})


@app.get("/api/candidates", tags=["propriedades"], summary="Candidatos para um cliente novo, pelo domínio")
def get_candidates(domain: str):
    return ok(data.candidates(domain, None))


@app.get("/api/properties", tags=["propriedades"], summary="Cache de propriedades do Google (GA4 ou GSC)")
def get_properties(source: Literal["ga4", "gsc"], domain: str | None = None, include_ignored: bool = False):
    return ok({"rows": data.property_rows(source, domain, None, include_ignored),
               "refreshed_at": properties.cache_refreshed_at()})


@app.get("/api/properties/ignored", tags=["propriedades"], summary="Propriedades marcadas como ignorar/abandonada")
def get_ignored():
    return ok({"ignored": data.ignored_properties()})


@app.get("/api/alerts", tags=["alertas"], summary="Alertas (filtros separados por vírgula)")
def get_alerts(status: str | None = None, client: str | None = None, severity: str | None = None,
               kind: str | None = None, review: str | None = None):
    return ok(data.alerts_list(status, client, severity, kind, review))


@app.get("/api/annotations", tags=["anotações"], summary="Anotações (mais recentes primeiro)")
def get_annotations(client: str | None = None, type: str | None = None):  # noqa: A002
    return ok(data.annotations_list(client, type))


@app.get("/api/jobs", tags=["coletas"], summary="Coletas disparadas pela interface (em andamento e recentes)")
def get_jobs(limit: int = Query(20, ge=1, le=100)):
    return ok(data.jobs_list(limit))


@app.get("/api/portfolio", tags=["visão geral"],
         summary="Totais da carteira com variação, tendência de 90 dias, maiores altas/quedas e status")
def get_portfolio(period: Literal["7d", "28d", "90d"] = "28d"):
    return ok(data.portfolio_data(period))


@app.get("/api/insights/overview", tags=["insights"], summary="Insights da visão geral (alertas e saldo da carteira)")
def get_insights_overview(period: Literal["7d", "28d", "90d"] = "28d"):
    import insights
    return ok({"insights": insights.overview_insights(period)})


@app.get("/api/insights/alerts", tags=["insights"], summary="Insights da tela Alertas (prioridade e tracking em frase)")
def get_insights_alerts():
    import insights
    return ok({"insights": insights.alerts_page_insights()})


@app.get("/api/clients/{slug}/insights", tags=["insights"],
         summary="Insights do cliente: o que mudou (aritmética) e tracking em frase")
def get_client_insights(slug: str):
    _client_or_404(slug)
    return ok(data.client_insights(slug))


# ================================================================ escrita: alertas
class ReviewIn(BaseModel):
    review: Literal["new", "seen", "resolved"]
    note: str | None = None


@app.post("/api/alerts/{alert_id}/review", tags=["alertas"], summary="Marca o alerta como Novo, Visto ou Resolvido, com nota")
def post_alert_review(alert_id: int, body: ReviewIn):
    with db.get_engine().connect() as conn:
        if conn.execute(db.alerts.select().where(db.alerts.c.id == alert_id)).first() is None:
            raise HTTPException(404, f"Alerta não encontrado: {alert_id}")
    alerts.review(alert_id, body.review, (body.note or "").strip() or None)
    row = next((a for a in data.alerts_list()["alerts"] if a["id"] == alert_id), None)
    return ok({"alert": row})


# ================================================================ escrita: anotações
class AnnotationIn(BaseModel):
    client: str  # slug
    date: date
    type: str
    text: str


def _save_annotation(body: AnnotationIn, annotation_id: int | None):
    c = _client_or_404(body.client)
    if body.type not in db.ANNOTATION_TYPES:
        raise HTTPException(400, f"Tipo inválido. Use um de: {', '.join(db.ANNOTATION_TYPES)}.")
    if not body.text.strip():
        raise HTTPException(400, "Escreva o texto da anotação.")
    aid = db.save_annotation(c["id"], body.date, body.type, body.text, annotation_id)
    return next(a for a in data.annotations_list()["annotations"] if a["id"] == aid)


def _annotation_exists(annotation_id: int) -> bool:
    with db.get_engine().connect() as conn:
        return conn.execute(db.annotations.select().where(db.annotations.c.id == annotation_id)).first() is not None


@app.post("/api/annotations", tags=["anotações"], summary="Cria uma anotação", status_code=201)
def post_annotation(body: AnnotationIn):
    return JSONResponse(data.clean({"annotation": _save_annotation(body, None)}), status_code=201)


@app.put("/api/annotations/{annotation_id}", tags=["anotações"], summary="Edita uma anotação")
def put_annotation(annotation_id: int, body: AnnotationIn):
    if not _annotation_exists(annotation_id):
        raise HTTPException(404, f"Anotação não encontrada: {annotation_id}")
    return ok({"annotation": _save_annotation(body, annotation_id)})


@app.delete("/api/annotations/{annotation_id}", tags=["anotações"], summary="Remove uma anotação")
def delete_annotation(annotation_id: int):
    if not _annotation_exists(annotation_id):
        raise HTTPException(404, f"Anotação não encontrada: {annotation_id}")
    db.delete_annotation(annotation_id)
    return ok({"deleted": annotation_id})


# ================================================================ escrita: clientes
class ClientFields(BaseModel):
    name: str | None = None
    domain: str | None = None
    main_url: str | None = None
    platform: str | None = None
    type: Literal["ecommerce", "leads"] | None = None
    conversion_event: str | None = None
    notes: str | None = None
    ga4_property_id: str | None = None
    gsc_site: str | None = None
    clear_history: bool = True   # apaga o histórico da propriedade anterior se ela mudou
    collect: bool = True         # dispara a coleta em segundo plano quando o cliente fica ativo


class NewClientIn(ClientFields):
    name: str
    domain: str
    slug: str | None = None      # vazio: gerado a partir do nome


def _apply(slug: str, body: ClientFields, target_status: str, job: str | None, job_if_changed: bool = False):
    c = _client_or_404(slug)
    sent = body.model_dump(exclude_unset=True)
    fields = {k: v for k, v in sent.items() if k in client_ops.EDITABLE}
    ga4 = sent["ga4_property_id"] if "ga4_property_id" in sent else c["ga4_property_id"]
    gsc = sent["gsc_site"] if "gsc_site" in sent else c["gsc_site"]
    if job_if_changed:  # salvar um ativo: só coleta se a propriedade mudou
        job = "backfill" if ((ga4 or None) != c["ga4_property_id"] or (gsc or None) != c["gsc_site"]) else None
    try:
        res = client_ops.save_client(c, fields, ga4, gsc, target_status, job if body.collect else None,
                                     clear=body.clear_history)
    except client_ops.ValidationError as exc:
        raise HTTPException(400, {"errors": exc.errors}) from exc
    return ok({**res, "client": data.client_row(db.get_client(slug))})


@app.post("/api/clients", tags=["clientes"], summary="Novo cliente (ativo com GA4 e GSC; senão, pendente)", status_code=201)
def post_client(body: NewClientIn):
    fields = body.model_dump(include=set(client_ops.EDITABLE))
    try:
        res = client_ops.create_client(fields, body.slug, body.ga4_property_id, body.gsc_site, collect=body.collect)
    except client_ops.ValidationError as exc:
        raise HTTPException(400, {"errors": exc.errors}) from exc
    return JSONResponse(data.clean({**res, "client": data.client_row(db.get_client(res["slug"]))}), status_code=201)


@app.put("/api/clients/{slug}", tags=["clientes"],
         summary="Salva alterações mantendo o status (ativo: coleta o histórico se a propriedade mudou)")
def put_client(slug: str, body: ClientFields):
    c = _client_or_404(slug)
    return _apply(slug, body, c["status"], None, job_if_changed=c["status"] == "active")


@app.post("/api/clients/{slug}/resolve", tags=["clientes"],
          summary="Resolver pendência: salva e ativa se GA4 e GSC estiverem definidos (coleta o histórico)")
def post_resolve(slug: str, body: ClientFields = Body(default_factory=ClientFields)):
    return _apply(slug, body, "active", "backfill")


@app.post("/api/clients/{slug}/save-pending", tags=["clientes"], summary="Salvar sem ativar (continua pendente)")
def post_save_pending(slug: str, body: ClientFields = Body(default_factory=ClientFields)):
    return _apply(slug, body, "pending", None)


@app.post("/api/clients/{slug}/inactivate", tags=["clientes"],
          summary="Inativar: pausa a coleta e tira da visão geral (histórico fica guardado)")
def post_inactivate(slug: str, body: ClientFields = Body(default_factory=ClientFields)):
    return _apply(slug, body, "inactive", None)


@app.post("/api/clients/{slug}/reactivate", tags=["clientes"],
          summary="Reativar: volta a coletar e preenche o período parado")
def post_reactivate(slug: str, body: ClientFields = Body(default_factory=ClientFields)):
    return _apply(slug, body, "active", "catchup")


@app.delete("/api/clients/{slug}", tags=["clientes"],
            summary="Exclui o cliente e TODO o histórico (exige confirm=<slug>)")
def delete_client(slug: str, confirm: str = Query(..., description="Digite o slug do cliente para confirmar")):
    c = _client_or_404(slug)
    if confirm != slug:
        raise HTTPException(400, "Confirmação não confere: digite exatamente o slug do cliente.")
    if any(j["slug"] == slug and j["status"] == "running" for j in data.jobs_list(50)["jobs"]):
        raise HTTPException(409, "Há uma coleta em andamento para este cliente. Espere terminar para excluir.")
    counts = db.client_data_counts(c["id"])
    db.delete_client(c["id"])
    return ok({"deleted": slug, "rows_deleted": sum(counts.values())})


@app.post("/api/clients/import", tags=["clientes"], summary="Importa CSV (só insere slugs novos; nunca altera existentes)")
async def post_import(file: UploadFile = File(...)):
    before = {c["slug"] for c in db.list_clients()}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "import.csv"
        path.write_bytes(await file.read())
        try:
            n = db.import_clients_csv(path)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(400, f"Não foi possível importar: {type(exc).__name__}: {exc}") from exc
    new = [data.client_row(c) for c in db.list_clients() if c["slug"] not in before]
    return ok({"inserted": n, "clients": new})


# ================================================================ escrita: propriedades
class IgnoreIn(BaseModel):
    source: Literal["ga4", "gsc"]
    key: str
    reason: str | None = None


@app.post("/api/properties/ignore", tags=["propriedades"], summary="Marca uma propriedade como ignorar/abandonada")
def post_ignore(body: IgnoreIn):
    db.ignore_property(body.source, body.key, body.reason or "marcada na interface")
    return ok({"ignored": data.ignored_properties()})


@app.post("/api/properties/unignore", tags=["propriedades"], summary="Restaura uma propriedade ignorada")
def post_unignore(body: IgnoreIn):
    db.unignore_property(body.source, body.key)
    return ok({"ignored": data.ignored_properties()})


_refresh = {"state": "idle", "progress": 0.0, "message": "", "started": None, "finished": None,
            "result": None, "error": None}
_refresh_lock = threading.Lock()


def _run_refresh():
    def progress(f, m):
        _refresh.update(progress=round(min(float(f), 1.0), 3), message=m)
    try:
        res = properties.refresh_cache(progress)
        _refresh.update(state="ok", result=res, progress=1.0)
    except Exception as exc:  # noqa: BLE001
        _refresh.update(state="error", error=f"{type(exc).__name__}: {exc}")
    finally:
        _refresh["finished"] = datetime.now().astimezone()


@app.post("/api/properties/refresh", tags=["propriedades"], status_code=202,
          summary="Recarrega as propriedades do Google em segundo plano (leva alguns minutos)")
def post_refresh():
    with _refresh_lock:
        if _refresh["state"] == "running":
            return JSONResponse(data.clean(_refresh), status_code=202)
        _refresh.update(state="running", progress=0.0, message="Iniciando...", started=datetime.now().astimezone(),
                        finished=None, result=None, error=None)
        threading.Thread(target=_run_refresh, daemon=True).start()
    return JSONResponse(data.clean(_refresh), status_code=202)


@app.get("/api/properties/refresh", tags=["propriedades"], summary="Andamento da recarga de propriedades")
def get_refresh():
    return ok({**_refresh, "refreshed_at": properties.cache_refreshed_at()})


# ================================================================ interface (web/)
WEB_DIR = Path(__file__).resolve().parent.parent / "web"
PAGES = {"/": "visao-geral.html", "/clientes": "clientes.html", "/cliente": "cliente.html",
         "/alertas": "alertas.html", "/anotacoes": "anotacoes.html"}
NO_CACHE = {"Cache-Control": "no-cache"}


def _page_route(file: str):
    def handler():
        return FileResponse(WEB_DIR / file, headers=NO_CACHE)
    return handler


for _path, _file in PAGES.items():
    app.add_api_route(_path, _page_route(_file), methods=["GET"], include_in_schema=False)


class _NoCacheStatic(StaticFiles):
    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        resp.headers["Cache-Control"] = "no-cache"
        return resp


if (WEB_DIR / "static").exists():
    app.mount("/static", _NoCacheStatic(directory=WEB_DIR / "static"), name="static")
    app.mount("/js", _NoCacheStatic(directory=WEB_DIR / "js"), name="js")


def main() -> None:
    import uvicorn
    db.init_db()
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")


if __name__ == "__main__":
    main()
