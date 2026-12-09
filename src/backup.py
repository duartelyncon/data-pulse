"""Backup do banco SQLite.

    python src/backup.py                       # faz um backup agora (data/backups/dashboard-auto-*.db)
    python src/backup.py --list                # lista os backups
    python src/backup.py --restore ARQUIVO     # restaura (feche o dashboard antes)

Backups automáticos: semanais, feitos pelo run_daily.py; ficam os 4 mais recentes.
Backups com outro nome (ex.: dashboard-pre-retencao-*.db) nunca são apagados automaticamente.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path

from config import DATA_DIR, database_url

# DASHBOARD_BACKUP_DIR só existe para testes (não apontar para outro lugar no uso normal)
BACKUP_DIR = Path(os.getenv("DASHBOARD_BACKUP_DIR") or DATA_DIR / "backups")
AUTO_PREFIX = "dashboard-auto-"


def db_path() -> Path:
    url = database_url()
    if not url.startswith("sqlite:///"):
        raise RuntimeError("Backup automático só para SQLite.")
    return Path(url[len("sqlite:///"):])


def make_backup(prefix: str = AUTO_PREFIX) -> Path:
    """Cópia consistente (API de backup do SQLite, inclui o WAL) e checagem de integridade."""
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target = BACKUP_DIR / f"{prefix}{datetime.now():%Y%m%d-%H%M%S}.db"
    src = sqlite3.connect(db_path())
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
        check = dst.execute("PRAGMA quick_check").fetchone()[0]
    finally:
        src.close()
        dst.close()
    if check != "ok":
        target.unlink(missing_ok=True)
        raise RuntimeError(f"Backup com problema de integridade: {check}")
    return target


def auto_backups() -> list[Path]:
    return sorted(BACKUP_DIR.glob(f"{AUTO_PREFIX}*.db"), key=lambda p: p.stat().st_mtime, reverse=True)


def prune(keep: int = 4) -> list[Path]:
    removed = []
    for p in auto_backups()[keep:]:
        try:
            p.unlink()
            removed.append(p)
        except PermissionError:  # arquivo aberto por outro programa: tenta de novo na próxima rodada
            print(f"Não foi possível apagar {p.name} agora (em uso).")
    return removed


def weekly_if_due(every_days: int = 7, keep: int = 4) -> tuple[Path | None, list[Path]]:
    """Faz backup se o automático mais recente tiver mais de `every_days` dias. Retorna (novo, removidos)."""
    latest = auto_backups()[:1]
    due = not latest or datetime.fromtimestamp(latest[0].stat().st_mtime) < datetime.now() - timedelta(days=every_days)
    new = make_backup() if due else None
    return new, prune(keep)


def restore(source: Path) -> Path:
    """Restaura um backup. Antes, guarda o banco atual como dashboard-antes-de-restaurar-*.db."""
    source = Path(source)
    if not source.exists():
        raise FileNotFoundError(source)
    check = sqlite3.connect(source).execute("PRAGMA quick_check").fetchone()[0]
    if check != "ok":
        raise RuntimeError(f"O arquivo de backup tem problema de integridade: {check}")
    safety = make_backup(prefix="dashboard-antes-de-restaurar-")
    target = db_path()
    for suffix in ("-wal", "-shm"):
        Path(str(target) + suffix).unlink(missing_ok=True)
    shutil.copy2(source, target)
    return safety


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--list", action="store_true")
    p.add_argument("--restore", metavar="ARQUIVO")
    a = p.parse_args()
    if a.list:
        for f in sorted(BACKUP_DIR.glob("*.db"), key=lambda x: x.stat().st_mtime, reverse=True):
            print(f"{datetime.fromtimestamp(f.stat().st_mtime):%d/%m/%Y %H:%M}  {f.stat().st_size / 1e6:6.0f} MB  {f}")
    elif a.restore:
        try:
            safety = restore(Path(a.restore))
        except PermissionError:
            sys.exit("O banco está em uso. Feche o dashboard (e espere a coleta terminar) e tente de novo.")
        print(f"Restaurado de {a.restore}. O banco anterior foi guardado em {safety}.")
    else:
        print(f"Backup criado: {make_backup()}")


if __name__ == "__main__":
    main()
