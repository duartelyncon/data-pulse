"""Roda a rotina diária só se ela ainda não rodou hoje. É o que a tarefa agendada chama.

    python src/rotina_se_pendente.py

A tarefa do Windows dispara às 07:00, ao entrar no Windows, ao acordar da suspensão e ao
desbloquear a tela (ver scripts/agendar-tarefa.ps1). Este script decide se roda:

- já houve uma rotina concluída com sucesso hoje  -> não faz nada;
- há uma rotina em andamento (iniciada há menos de 6 h) -> não faz nada;
- a última rotina de hoje terminou com falha há menos de 3 h -> espera (evita repetir a cada
  desbloqueio); depois disso tenta de novo;
- caso contrário -> roda src/run_daily.py (backup, coleta, alertas e retenção), sem mudar nada nela.

Cada decisão vira uma linha em data/logs/daily/gatilhos.log.
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import run_daily  # noqa: E402

RETRY_AFTER = timedelta(hours=3)
STUCK_AFTER = timedelta(hours=6)
GATILHOS_LOG = run_daily.LOG_DIR / "gatilhos.log"
KEEP_LINES = 500


def note(msg: str) -> None:
    run_daily.LOG_DIR.mkdir(parents=True, exist_ok=True)
    lines = GATILHOS_LOG.read_text(encoding="utf-8").splitlines() if GATILHOS_LOG.exists() else []
    lines.append(f"{datetime.now():%d/%m/%Y %H:%M:%S}  {msg}")
    GATILHOS_LOG.write_text("\n".join(lines[-KEEP_LINES:]) + "\n", encoding="utf-8")


def decide() -> tuple[bool, str]:
    import db
    import metrics
    db.init_db()
    d = metrics.daily_status()
    if not d.get("ran"):
        return True, "nenhuma rotina registrada ainda"
    now = datetime.now().astimezone()
    today = now.date()
    if d["last_ok"] and d["last_ok"].date() == today:
        return False, f"já concluída hoje às {d['last_ok']:%H:%M}"
    started = d["started"]
    if d["status"] == "running" and started and now - started < STUCK_AFTER:
        return False, f"rotina em andamento desde {started:%H:%M}"
    failed_today = started and started.date() == today and (d["status"] == "error" or not d["errors"].empty)
    if failed_today and now - started < RETRY_AFTER:
        return False, f"última tentativa de hoje ({started:%H:%M}) falhou; nova tentativa a partir de {started + RETRY_AFTER:%H:%M}"
    return True, "ainda não rodou hoje" if not failed_today else "nova tentativa depois de falha"


def main() -> int:
    try:
        run, why = decide()
    except Exception as e:  # noqa: BLE001  (na dúvida, roda: a própria rotina tem trava contra execução dupla)
        run, why = True, f"não consegui ler o histórico ({e.__class__.__name__}); rodando"
    note(("RODA: " if run else "pula: ") + why)
    if not run:
        return 0
    return run_daily.main()


if __name__ == "__main__":
    sys.exit(main())
