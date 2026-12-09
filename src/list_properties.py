"""Lista propriedades GA4 e sites do Search Console da conta logada e casa com os clientes.

    python src/list_properties.py           # só mostra o relatório
    python src/list_properties.py --apply   # tria clientes novos no banco

Lê os clientes do banco (fonte da verdade). Com --apply, só mexe em clientes ainda não
triados (clients.triaged_at vazio): preenche só as fontes vazias com os casamentos sem
dúvida, registra GA4/GSC ambíguo como motivo de pendência, ativa o cliente quando as
fontes exigidas ficam definidas e o marca como triado. Clientes já triados nunca são alterados.
Propriedades marcadas como ignorar (ignored_properties) não são sugeridas.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass, field
from urllib.parse import urlparse

from auth import get_credentials, ga4_admin_client, ga4_data_client, gsc_service
from collect import with_retry
import db
from config import DATA_DIR


def normalize_host(value: str | None) -> str:
    """'https://www.Loja.com.br/x' -> 'loja.com.br'; 'sc-domain:loja.com.br' -> 'loja.com.br'."""
    if not value:
        return ""
    v = value.strip().lower()
    if v.startswith("sc-domain:"):
        v = v[len("sc-domain:"):]
    if "://" not in v:
        v = "http://" + v
    host = urlparse(v).hostname or ""
    return host[4:] if host.startswith("www.") else host


@dataclass
class Ga4Property:
    property_id: str
    name: str
    account: str
    hosts: set[str] = field(default_factory=set)
    uris: list[str] = field(default_factory=list)


def fetch_ga4_properties(creds) -> list[Ga4Property]:
    admin = ga4_admin_client(creds)
    props: list[Ga4Property] = []
    for acc in admin.list_account_summaries():
        for ps in acc.property_summaries:
            pid = ps.property.split("/")[-1]
            prop = Ga4Property(pid, ps.display_name, acc.display_name)
            try:
                for stream in with_retry(lambda: list(admin.list_data_streams(parent=ps.property))):
                    uri = stream.web_stream_data.default_uri if stream.web_stream_data else ""
                    if uri:
                        prop.uris.append(uri)
                        prop.hosts.add(normalize_host(uri))
            except Exception as exc:  # sem permissão para ler streams, por exemplo
                print(f"  aviso: não foi possível ler os streams de {pid} ({ps.display_name}): {exc}")
            props.append(prop)
    return props


def fetch_gsc_sites(creds) -> list[dict]:
    resp = gsc_service(creds).sites().list().execute()
    return [s for s in resp.get("siteEntry", []) if s.get("permissionLevel") != "siteUnverifiedUser"]


def match_ga4(domain: str, props: list[Ga4Property]) -> tuple[str | None, list[str]]:
    """Retorna (id escolhido ou None, candidatos descritos)."""
    by_stream = [p for p in props if domain in p.hosts]
    if len(by_stream) == 1:
        return by_stream[0].property_id, [f"{by_stream[0].property_id} {by_stream[0].name}"]
    if by_stream:
        return None, [f"{p.property_id} {p.name} ({', '.join(p.uris)})" for p in by_stream]
    root = domain.split(".")[0]
    by_name = [p for p in props if root and root in p.name.lower().replace(" ", "")]
    return None, [f"{p.property_id} {p.name} (só pelo nome; streams: {', '.join(p.uris) or 'nenhum'})"
                  for p in by_name]


def sessions_28d(data_client, property_id: str) -> str:
    """Sessões dos últimos 28 dias, para ajudar a escolher entre candidatas."""
    from google.analytics.data_v1beta.types import DateRange, Metric, RunReportRequest
    try:
        resp = with_retry(data_client.run_report, RunReportRequest(
            property=f"properties/{property_id}",
            date_ranges=[DateRange(start_date="28daysAgo", end_date="yesterday")],
            metrics=[Metric(name="sessions")]))
        value = resp.rows[0].metric_values[0].value if resp.rows else "0"
        return f"{int(float(value)):,}".replace(",", ".") + " sessões/28d"
    except Exception as exc:  # noqa: BLE001
        return f"sessões indisponíveis: {type(exc).__name__}"


def match_gsc(domain: str, main_url: str | None, sites: list[dict]) -> tuple[str | None, list[str]]:
    cands = [s["siteUrl"] for s in sites if normalize_host(s["siteUrl"]) == domain]
    if not cands:
        return None, []
    domain_props = [c for c in cands if c.startswith("sc-domain:")]
    if len(domain_props) == 1:
        return domain_props[0], cands
    if len(cands) == 1:
        return cands[0], cands
    if main_url:
        exact = [c for c in cands if c.rstrip("/").lower() == main_url.rstrip("/").lower()]
        if len(exact) == 1:
            return exact[0], cands
    return None, cands


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true",
                        help="grava os casamentos sem dúvida nos clientes ainda não triados")
    args = parser.parse_args()

    db.init_db()
    creds = get_credentials()
    print("Lendo propriedades GA4 (Admin API)...")
    ignored_ga4, ignored_gsc = db.ignored_keys("ga4"), db.ignored_keys("gsc")
    props = [p for p in fetch_ga4_properties(creds) if p.property_id not in ignored_ga4]
    print("Lendo sites do Search Console...")
    sites = [s for s in fetch_gsc_sites(creds) if s["siteUrl"] not in ignored_gsc]
    print(f"\nA conta logada enxerga {len(props)} propriedades GA4 e {len(sites)} sites no Search Console"
          f" (fora {len(ignored_ga4)} GA4 e {len(ignored_gsc)} GSC marcados como ignorar).\n")

    clients = db.list_clients()
    report, doubtful = [], []
    used_props, used_sites = set(), set()
    not_found_ga4, not_found_gsc = [], []
    applied = []

    for client in clients:
        domain = normalize_host(client["domain"])
        ga4_id, ga4_cands = match_ga4(domain, props)
        gsc_site, gsc_cands = match_gsc(domain, client["main_url"], sites)
        used_props.update(filter(None, [ga4_id, client["ga4_property_id"]]))
        used_props.update(c.split(" ")[0] for c in ga4_cands)
        used_sites.update(filter(None, [gsc_site, client["gsc_site"]]))
        used_sites.update(gsc_cands)

        if not ga4_cands:
            not_found_ga4.append(client["name"])
        elif ga4_id is None:
            doubtful.append((client["name"], "GA4", ga4_cands))
        if not gsc_cands:
            not_found_gsc.append(client["name"])
        elif gsc_site is None:
            doubtful.append((client["name"], "GSC", gsc_cands))

        # Só mexe em cliente ainda não triado (marcador explícito), e só nas fontes vazias
        if args.apply and client["triaged_at"] is None:
            ga4_new = client["ga4_property_id"] or ga4_id
            gsc_new = client["gsc_site"] or gsc_site
            reasons = []
            if not ga4_new and ga4_cands:
                reasons.append("ga4_ambiguous")
            if not gsc_new and gsc_cands:
                reasons.append("gsc_ambiguous")
            wanted = "inactive" if client["status"] == "inactive" else "active"
            status, final = db.set_client_status(client["id"], wanted, ga4=ga4_new, gsc=gsc_new,
                                                 reasons=reasons)
            applied.append((client["name"], status, final))

        report.append({
            "slug": client["slug"], "nome": client["name"], "dominio": domain,
            "status": db.STATUS_LABELS[client["status"]],
            "ga4_atual": client["ga4_property_id"] or "", "ga4_sugerido": ga4_id or "",
            "ga4_candidatos": " | ".join(ga4_cands),
            "gsc_atual": client["gsc_site"] or "", "gsc_sugerido": gsc_site or "",
            "gsc_candidatos": " | ".join(gsc_cands),
        })

    # --------------------------------------------------------- relatório
    w = max(len(r["nome"]) for r in report)
    print(f"{'Cliente':<{w}}  {'Status':<9} {'GA4 sugerido':<13} GSC sugerido")
    print("-" * (w + 70))
    for r in report:
        ga4 = r["ga4_sugerido"] or ("?" if r["ga4_candidatos"] else "-")
        gsc = r["gsc_sugerido"] or ("?" if r["gsc_candidatos"] else "-")
        print(f"{r['nome']:<{w}}  {r['status']:<9} {ga4:<13} {gsc}")
    print("\n  '-' = não encontrado   '?' = duvidoso (ver abaixo)")

    if doubtful:
        print("\nCasos duvidosos (confirmar manualmente):")
        data_client = ga4_data_client(creds)
        for nome, fonte, cands in doubtful:
            print(f"  {nome} [{fonte}]")
            for c in cands:
                extra = f"  -> {sessions_28d(data_client, c.split(' ')[0])}" if fonte == "GA4" else ""
                print(f"      - {c}{extra}")

    if not_found_ga4 or not_found_gsc:
        print("\nClientes NÃO encontrados na conta logada.")
        print("Se o acesso a eles está em outro e-mail, eles não aparecem aqui: dê acesso à conta")
        print("usada no login ou rode o login com a conta certa.")
        if not_found_ga4:
            print(f"  Sem GA4 ({len(not_found_ga4)}): {', '.join(not_found_ga4)}")
        if not_found_gsc:
            print(f"  Sem GSC ({len(not_found_gsc)}): {', '.join(not_found_gsc)}")

    orphan_props = [p for p in props if p.property_id not in used_props]
    orphan_sites = [s["siteUrl"] for s in sites if s["siteUrl"] not in used_sites]
    DATA_DIR.mkdir(exist_ok=True)
    orphans_path = DATA_DIR / "properties_sem_cliente.csv"
    with open(orphans_path, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["fonte", "id_ou_site", "nome", "conta", "urls"])
        for p in orphan_props:
            writer.writerow(["GA4", p.property_id, p.name, p.account, " ".join(p.uris)])
        for site in orphan_sites:
            writer.writerow(["GSC", site, "", "", ""])
    print(f"\n{len(orphan_props)} propriedades GA4 e {len(orphan_sites)} sites GSC acessíveis não casaram com"
          f" nenhum cliente (lista em data/{orphans_path.name}).")
    report_path = DATA_DIR / "properties_report.csv"
    with open(report_path, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(report[0].keys()))
        writer.writeheader()
        writer.writerows(report)
    print(f"Relatório completo salvo em data/{report_path.name}")

    # --------------------------------------------------------- gravação
    if args.apply:
        if applied:
            print("\nClientes triados agora:")
            for name, status, reasons in applied:
                extra = f" ({db.reason_text(db.format_reasons(reasons))})" if reasons else ""
                print(f"  {name}: {db.STATUS_LABELS[status]}{extra}")
        else:
            print("\nNenhum cliente novo para triar. Clientes já triados não são alterados;"
                  " use a tela Clientes para resolver pendências.")
    else:
        print("Nada foi gravado. Rode com --apply para triar clientes novos.")


if __name__ == "__main__":
    main()
