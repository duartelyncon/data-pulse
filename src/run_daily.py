"""Rotina diária: backup semanal, coleta incremental (7 dias), alertas e retenção.

    python src/run_daily.py

Pensada para o Agendador de Tarefas do Windows (ver scripts/agendar-tarefa.ps1). Cada etapa roda
mesmo que a anterior falhe; o resultado fica em data/logs/daily/ e na tabela collection_log
(source='daily'), e falhas aparecem em destaque na visão geral do dashboard.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from config import DATA_DIR, settings  # noqa: E402

LOG_DIR = Path(os.getenv("DASHBOARD_LOG_DIR") or DATA_DIR / "logs" / "daily")  # variável só para testes
LOCK = LOG_DIR / "run_daily.lock"
KEEP_LOG_DAYS = 60


class Tee:
    """Escreve no console (quando houver) e no arquivo de log."""

    def __init__(self, path: Path):
        self.file = open(path, "a", encoding="utf-8")
        self.console = sys.__stdout__

    def write(self, data):
        self.file.write(data)
        self.file.flush()
        if self.console:
            try:
                self.console.write(data)
            except Exception:  # noqa: BLE001
                pass

    def flush(self):
        self.file.flush()


def acquire_lock() -> bool:
    if LOCK.exists() and time.time() - LOCK.stat().st_mtime < 6 * 3600:
        return False
    LOCK.write_text(str(os.getpid()), encoding="utf-8")
    return True


def main() -> int:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / f"run_daily-{datetime.now():%Y%m%d-%H%M%S}.log"
    sys.stdout = sys.stderr = Tee(log_path)
    for old in LOG_DIR.glob("run_daily-*.log"):  # limpeza de logs antigos
        if datetime.fromtimestamp(old.stat().st_mtime) < datetime.now() - timedelta(days=KEEP_LOG_DAYS):
            old.unlink(missing_ok=True)

    if not acquire_lock():
        print(f"[{datetime.now():%H:%M:%S}] Outra execução do run_daily está em andamento. Saindo.")
        return 0

    import db
    db.init_db()
    log_id = db.log_start(None, "daily", None, None)
    results, failures = [], []

    def step(name: str, fn):
        print(f"\n[{datetime.now():%H:%M:%S}] ===== {name}", flush=True)
        t0 = time.time()
        try:
            ok, summary = fn()
            results.append(f"{name}: {summary}")
            if not ok:
                failures.append(f"{name}: {summary}")
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            msg = f"{type(exc).__name__}: {str(exc)[:300]}"
            results.append(f"{name}: ERRO {msg}")
            failures.append(f"{name}: {msg}")
        print(f"[{datetime.now():%H:%M:%S}] ===== {name} terminou em {time.time() - t0:.0f}s", flush=True)

    def do_backup():
        import backup
        new, removed = backup.weekly_if_due()
        return True, (f"criado {new.name}" if new else "não era dia (último automático tem menos de 7 dias)") + (
            f"; removidos {len(removed)} antigos" if removed else "")

    def do_collect():
        import collect
        args = argparse.Namespace(days=7, backfill=None, client=None, source="all", full_history=False,
                                  no_retention=True)
        rc = collect.run(args)
        return rc == 0, "ok" if rc == 0 else "terminou com erro em pelo menos um cliente (ver detalhes)"

    def do_alerts():
        import alerts
        s = alerts.run()
        return True, f"abertos {s['opened']}, atualizados {s['updated']}, encerrados {s['closed']}"

    def do_retention():
        if not settings().get("retention", {}).get("enabled"):
            return True, "desligada no config.yaml"
        import retention
        ok = retention.run_all()
        return ok, "ok" if ok else "conferência divergente; nada apagado"

    try:
        step("Backup semanal", do_backup)
        step("Coleta incremental (7 dias)", do_collect)
        step("Alertas", do_alerts)
        step("Retenção", do_retention)
    finally:
        status = "error" if failures else "ok"
        db.log_finish(log_id, status, details=" | ".join(results) + f" | log: {log_path.name}",
                      error=" | ".join(failures) or None)
        LOCK.unlink(missing_ok=True)
        print(f"\n[{datetime.now():%H:%M:%S}] Rotina diária {'com FALHAS' if failures else 'concluída'}. "
              f"Log: {log_path}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
