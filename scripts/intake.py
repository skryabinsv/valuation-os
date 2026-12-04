#!/usr/bin/env python3
"""Приём исходных данных проекта: реестр файлов с контрольными суммами.

    python3 scripts/intake.py register engagements/ALFA-2026-01 --from "финдиректор клиента"
    python3 scripts/intake.py verify engagements/ALFA-2026-01

register — добавляет новые файлы из sources/ в MANIFEST.csv (sha256, размер, дата, от кого) и
           снимает с них право записи. Изменённый файл с прежним именем — ошибка: исходники неизменяемы,
           новую версию кладут рядом под новым именем (…_v2).
verify   — проверяет, что файлы не менялись после регистрации и что все файлы зарегистрированы.
"""
import argparse
import csv
import datetime as dt
import hashlib
import os
import stat
import sys
from pathlib import Path

FIELDS = ["file", "sha256", "bytes", "received", "from", "description", "status"]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load(manifest: Path):
    if not manifest.exists():
        return []
    with manifest.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["register", "verify"])
    ap.add_argument("engagement", type=Path)
    ap.add_argument("--from", dest="sender", default="")
    ap.add_argument("--no-readonly", action="store_true", help="не снимать право записи")
    args = ap.parse_args()

    sources = args.engagement / "sources"
    manifest = args.engagement / "MANIFEST.csv"
    if not sources.is_dir():
        print(f"нет папки {sources}", file=sys.stderr)
        return 1
    rows = load(manifest)
    known = {r["file"]: r for r in rows}
    files = sorted(p for p in sources.rglob("*") if p.is_file() and not p.name.startswith("."))
    problems = 0

    for path in files:
        rel = path.relative_to(args.engagement).as_posix()
        digest = sha256(path)
        if rel in known:
            if known[rel]["sha256"] != digest:
                print(f"✗ {rel}: файл изменён после регистрации. Верните исходную версию, новую положите как …_v2.")
                problems += 1
            continue
        if args.action == "verify":
            print(f"✗ {rel}: не зарегистрирован (python3 scripts/intake.py register {args.engagement})")
            problems += 1
            continue
        rows.append({"file": rel, "sha256": digest, "bytes": path.stat().st_size,
                     "received": dt.date.today().isoformat(), "from": args.sender, "description": "",
                     "status": "registered"})
        if not args.no_readonly:
            os.chmod(path, path.stat().st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
        print(f"+ {rel}")
    for rel in known:
        if not (args.engagement / rel).exists():
            print(f"✗ {rel}: есть в реестре, но файла нет")
            problems += 1

    if args.action == "register":
        with manifest.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        print(f"Реестр: {manifest} ({len(rows)} файлов). Заполните столбец description.")
    else:
        print("Все исходники на месте и не менялись." if not problems else f"Проблем: {problems}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
