"""Barra commits com segredos ou dados de clientes.

Uso:
    python scripts/check_secrets.py            # arquivos preparados para o commit (git diff --cached)
    python scripts/check_secrets.py --all      # todos os arquivos versionados
    python scripts/check_secrets.py ARQ ...    # arquivos específicos

O que procura:
- arquivos que nunca devem ser versionados (credenciais, .env, bancos, dados locais);
- chaves e tokens (Google OAuth/API, chaves privadas, GitHub, AWS);
- e-mails (exceto os de exemplo e o noreply do GitHub) e caminhos absolutos da máquina;
- nomes, domínios e IDs dos clientes cadastrados no banco local (data/dashboard.db) e os termos
  listados em .secrets-denylist (um por linha; o arquivo fica fora do Git).

Nunca imprime o valor encontrado inteiro: só arquivo, linha, tipo e um trecho mascarado.
Sai com código 1 se encontrar algo, o que faz o hook de pre-commit cancelar o commit.
"""
from __future__ import annotations

import re
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "dashboard.db"
DENYLIST_PATH = ROOT / ".secrets-denylist"

FORBIDDEN_PATHS = [
    (re.compile(r"(^|/)credentials/"), "pasta de credenciais"),
    (re.compile(r"(^|/)\.env$"), "arquivo .env"),
    (re.compile(r"(^|/)(client_secret|token)[^/]*\.json$"), "credencial do Google"),
    (re.compile(r"(^|/)data/"), "dados locais (banco, logs, backups)"),
    (re.compile(r"\.(db|sqlite|sqlite3|db-journal)$"), "arquivo de banco"),
    (re.compile(r"(^|/)local/"), "pasta de arquivos pessoais"),
    (re.compile(r"(^|/)\.secrets-denylist$"), "lista local de termos proibidos"),
]

PATTERNS = [
    (re.compile(r"GOCSPX-[0-9A-Za-z_-]{10,}"), "segredo de cliente OAuth do Google"),
    (re.compile(r"ya29\.[0-9A-Za-z_-]{20,}"), "token de acesso do Google"),
    (re.compile(r"1//0[0-9A-Za-z_-]{20,}"), "refresh token do Google"),
    (re.compile(r"AIza[0-9A-Za-z_-]{35}"), "chave de API do Google"),
    (re.compile(r"[0-9]+-[0-9a-z]{32}\.apps\.googleusercontent\.com"), "ID de cliente OAuth do Google"),
    (re.compile(r'"(refresh_token|client_secret|private_key)"\s*:\s*"[^"]{8,}'), "campo de credencial em JSON"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "chave privada"),
    (re.compile(r"gh[pousr]_[0-9A-Za-z]{30,}"), "token do GitHub"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "chave de acesso da AWS"),
    (re.compile(r"(?i)\b(password|passwd|senha|api[_-]?key|secret)\b\s*[:=]\s*['\"][^'\"\s]{6,}['\"]"), "senha ou chave em texto"),
    (re.compile(r"(?i)\b[A-Z]:\\Users\\[^\\\s\"']+|/c/Users/[^/\s\"']+|/Users/[^/\s\"']+|/home/[^/\s\"']+"), "caminho absoluto da máquina"),
]
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(\.[\w-]+)+\b")
EMAIL_OK = re.compile(r"(@users\.noreply\.github\.com|@example\.(com|org|net)|@exemplo\.)", re.I)
BINARY_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".woff", ".woff2", ".ttf", ".pdf", ".zip"}
SELF = "scripts/check_secrets.py"


def git(*args: str) -> list[str]:
    out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)
    return [line for line in out.stdout.splitlines() if line.strip()]


def client_terms() -> list[str]:
    """Nomes, slugs, domínios, URLs e IDs dos clientes reais, lidos do banco local (se existir)."""
    terms: set[str] = set()
    if DB_PATH.exists():
        try:
            con = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
            rows = con.execute("select name, slug, domain, main_url, ga4_property_id, gsc_site from clients").fetchall()
            con.close()
            for row in rows:
                for value in row:
                    v = str(value or "").strip()
                    if len(v) >= 4:
                        terms.add(v)
                        if v.startswith(("http://", "https://")):
                            terms.add(re.sub(r"^https?://(www\.)?", "", v).rstrip("/"))
        except sqlite3.Error as exc:
            print(f"aviso: não consegui ler os clientes do banco ({exc.__class__.__name__}); seguindo sem eles")
    if DENYLIST_PATH.exists():
        for line in DENYLIST_PATH.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and len(line) >= 3:
                terms.add(line)
    return sorted(terms, key=len, reverse=True)


def mask(value: str) -> str:
    value = value.strip()
    return value[:3] + "…" if len(value) > 4 else "…"


def scan(paths: list[str]) -> list[str]:
    problems: list[str] = []
    terms = client_terms()
    # só termos inteiros: "casa" não deve casar dentro de "casamento"
    term_rx = re.compile(r"(?<!\w)(" + "|".join(re.escape(t) for t in terms) + r")(?!\w)", re.I) if terms else None
    for rel in paths:
        rel = rel.replace("\\", "/")
        for rx, why in FORBIDDEN_PATHS:
            if rx.search(rel):
                problems.append(f"{rel}: {why} não pode ser versionado")
        path = ROOT / rel
        if rel == SELF or not path.is_file() or path.suffix.lower() in BINARY_EXT:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for n, line in enumerate(text.splitlines(), 1):
            for rx, why in PATTERNS:
                m = rx.search(line)
                if m:
                    problems.append(f"{rel}:{n}: {why} ({mask(m.group(0))})")
            for m in EMAIL.finditer(line):
                if not EMAIL_OK.search(m.group(0)) and not re.match(r"^[\w.+-]+@\d", m.group(0)):
                    problems.append(f"{rel}:{n}: e-mail ({mask(m.group(0))})")
            if term_rx:
                m = term_rx.search(line)
                if m:
                    problems.append(f"{rel}:{n}: dado de cliente real ({mask(m.group(0))})")
    return problems


def main(argv: list[str]) -> int:
    if "--all" in argv:
        paths = git("ls-files")
    elif argv:
        paths = argv
    else:
        paths = git("diff", "--cached", "--name-only", "--diff-filter=ACMR")
    if not paths:
        return 0
    problems = scan(paths)
    if problems:
        print("check_secrets: encontrei dados que não podem ir para o repositório:\n")
        for p in problems:
            print("  -", p)
        print(f"\n{len(problems)} problema(s). Corrija ou tire os arquivos do commit (git restore --staged ARQ).")
        return 1
    print(f"check_secrets: {len(paths)} arquivo(s) verificados, nada sensível encontrado.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
