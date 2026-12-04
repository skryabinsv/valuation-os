#!/usr/bin/env python3
"""Проверка и пополнение index.md — карты репозитория для поиска и для агента.

В index.md у каждого файла есть строка таблицы: | `путь` | описание |. Описания читает поиск
(scripts/retrieve.py) и агент, чтобы открыть нужный файл, а не читать всё подряд.

    python3 scripts/build_index.py --check     # код 1, если есть файлы без описания или устаревшие строки
    python3 scripts/build_index.py --update    # дописать недостающие строки (описание из frontmatter или заголовка)

Учитываются файлы под контролем git (личное и клиентское в .gitignore сюда не попадает).
Без git — все файлы, кроме me/, engagements/, evals/runs/ и служебных папок.
"""
import argparse
import re
import subprocess
import sys

from _path import ROOT
from vos.retrieval import parse_index

SKIP_PREFIXES = ("me/", "engagements/", "evals/runs/", ".git/", ".github/", "docs/assets/")
SKIP_NAMES = {".gitignore", ".gitattributes", ".gitkeep", ".DS_Store", "uv.lock"}
NEW_SECTION = "## Новые файлы — проверьте описания"


def tracked_files():
    try:
        out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "--cached", "--others", "--exclude-standard"],
                             capture_output=True, text=True, check=True).stdout
        files = [f for f in out.splitlines() if f]
    except (subprocess.CalledProcessError, FileNotFoundError):
        files = [p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*") if p.is_file()]
    return sorted(f for f in files if not f.startswith(SKIP_PREFIXES) and f.split("/")[-1] not in SKIP_NAMES
                  and "__pycache__" not in f and not f.endswith(".pyc") and f != "index.md")


def describe(rel: str) -> str:
    path = ROOT / rel
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return "(бинарный файл — опишите вручную)"
    m = re.search(r"^description:\s*(.+)$", text[:2000], re.MULTILINE)
    if m:
        return m.group(1).strip().strip("\"'")
    m = re.search(r'^"""(.+?)$', text, re.MULTILINE) if rel.endswith(".py") else None
    if m:
        return m.group(1).strip()
    m = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    return (m.group(1).strip() if m else "ОПИШИТЕ ФАЙЛ") + " (авто)"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--update", action="store_true")
    args = ap.parse_args()

    index_path = ROOT / "index.md"
    described = parse_index(index_path)
    files = tracked_files()
    missing = [f for f in files if f not in described]
    stale = [f for f in described if not (ROOT / f).exists()]

    if args.check:
        for f in missing:
            print(f"нет описания: {f}")
        for f in stale:
            print(f"устаревшая строка (файла нет): {f}")
        print(f"Файлов: {len(files)}, описано: {len(files) - len(missing)}, устаревших строк: {len(stale)}")
        return 1 if (missing or stale) else 0

    text = index_path.read_text(encoding="utf-8") if index_path.exists() else "# Карта репозитория\n"
    if stale:
        lines = [l for l in text.splitlines() if not any(f"`{s}`" in l for s in stale)]
        text = "\n".join(lines) + "\n"
    if missing:
        if NEW_SECTION not in text:
            text = text.rstrip() + f"\n\n{NEW_SECTION}\n\n| Файл | Описание |\n|---|---|\n"
        text = text.rstrip() + "\n" + "\n".join(f"| `{f}` | {describe(f)} |" for f in missing) + "\n"
    index_path.write_text(text, encoding="utf-8")
    print(f"Добавлено: {len(missing)}, удалено устаревших: {len(stale)}. Проверьте раздел «{NEW_SECTION}».")
    return 0


if __name__ == "__main__":
    sys.exit(main())
