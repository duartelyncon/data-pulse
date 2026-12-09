"""Coletas disparadas pela interface, rodando em segundo plano (processo separado).

Cada job grava um log em data/logs/jobs/<slug>-<data>.log; a tela acompanha lendo esse log.
A última linha "JOB_EXIT=<código>" marca o fim.

    python src/jobs.py backfill <slug>      # 90 dias e depois o histórico completo
    python src/jobs.py catchup <slug>       # só preenche o período parado (--days 7 + lacunas)
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from config import DATA_DIR, ROOT_DIR

JOBS_DIR = Path(os.getenv("DASHBOARD_JOBS_DIR") or DATA_DIR / "logs" / "jobs")  # variável só para testes


def start(kind: str, slug: str) -> Path:
    """Dispara o job num processo separado e devolve o caminho do log."""
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    log = JOBS_DIR / f"{slug}-{kind}-{datetime.now():%Y%m%d-%H%M%S}.log"
    flags = 0
    if os.name == "nt":  # sem janela de console e independente da API
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
    with open(log, "w", encoding="utf-8") as fh:
        subprocess.Popen([sys.executable, str(ROOT_DIR / "src" / "jobs.py"), kind, slug],
                         stdout=fh, stderr=subprocess.STDOUT, cwd=ROOT_DIR, env=env, creationflags=flags)
    return log


def list_jobs(limit: int = 20) -> list[dict]:
    if not JOBS_DIR.exists():
        return []
    out = []
    for log in sorted(JOBS_DIR.glob("*.log"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]:
        text = log.read_text(encoding="utf-8", errors="replace")
        lines = [ln for ln in text.splitlines() if ln.strip()]
        exit_line = next((ln for ln in reversed(lines) if ln.startswith("JOB_EXIT=")), None)
        status = "running" if exit_line is None else ("ok" if exit_line == "JOB_EXIT=0" else "error")
        slug, kind = log.stem.rsplit("-", 3)[0], log.stem.rsplit("-", 3)[1]
        out.append({"slug": slug, "kind": kind, "log": log, "status": status,
                    "started": datetime.fromtimestamp(log.stat().st_ctime),
                    "updated": datetime.fromtimestamp(log.stat().st_mtime),
                    "errors": [ln for ln in lines if "ERRO" in ln or "Traceback" in ln],
                    "tail": lines[-12:]})
    return out


def _run(kind: str, slug: str) -> int:
    import collect

    def args(**kw):
        base = {"days": 7, "backfill": None, "client": [slug], "source": "all", "full_history": False}
        return argparse.Namespace(**{**base, **kw})

    if kind == "backfill":
        print(f"Etapa 1/2: últimos 90 dias de {slug}", flush=True)
        rc1 = collect.run(args(backfill=90))
        print(f"Etapa 2/2: histórico completo de {slug} (GSC 16 meses, GA4 o que houver)", flush=True)
        rc2 = collect.run(args(full_history=True))
        return rc1 or rc2
    if kind == "catchup":
        return collect.run(args())
    raise SystemExit(f"tipo de job desconhecido: {kind}")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).parent))
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("kind", choices=["backfill", "catchup"])
    p.add_argument("slug")
    a = p.parse_args()
    code = 1
    try:
        code = _run(a.kind, a.slug)
    except Exception:  # noqa: BLE001
        import traceback
        traceback.print_exc()
    print(f"JOB_EXIT={code}", flush=True)
    sys.exit(code)
