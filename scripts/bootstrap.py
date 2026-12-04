#!/usr/bin/env python3
"""Разворачивает рабочую систему из шаблонов, ничего не перезаписывая.

    python3 scripts/bootstrap.py            # создать недостающее
    python3 scripts/bootstrap.py --dry-run  # показать, что будет создано

Что создаётся (если ещё нет):
  OS.md, GLOSSARY.md, BUSINESS.md, DATA_POLICY.md     — из system/
  me/                                                 — личная зона (в .gitignore)
  kb/                                                 — стартовая база знаний из demo/kb (статус seed)
  engagements/_TEMPLATE/                              — заготовка папки проекта (в .gitignore)
  practice/                                           — заготовка управленческих данных

Перед записью проверяется, что me/ и engagements/ исключены из git: личное и клиентское
не должно уйти в репозиторий.
"""
import argparse
import shutil
import subprocess
import sys

from _path import ROOT

PUBLIC_TEMPLATE_HINTS = ("skryabinsv/valuation-os",)
COPIES = [
    ("system/OS.md", "OS.md"),
    ("system/GLOSSARY.md", "GLOSSARY.md"),
    ("system/BUSINESS.template.md", "BUSINESS.md"),
    ("system/DATA_POLICY.template.md", "DATA_POLICY.md"),
    ("system/me", "me"),
    ("demo/kb", "kb"),
    ("templates/engagement", "engagements/_TEMPLATE"),
    ("templates/practice", "practice"),
]


def git(*args):
    try:
        return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)
    except FileNotFoundError:
        return None


def privacy_ok() -> bool:
    inside = git("rev-parse", "--is-inside-work-tree")
    if inside is None or inside.returncode != 0:
        print("! Папка не под git. Это нормально, но для истории и отката лучше завести приватный репозиторий.")
        return True
    for probe in ("me/profile.md", "engagements/X/sources/a.pdf"):
        res = git("check-ignore", "-q", "--no-index", probe)
        if res is None or res.returncode != 0:
            print(f"✗ {probe.split('/')[0]}/ не исключена в .gitignore. Остановлено, чтобы личное не попало в git.")
            return False
    tracked = git("ls-files", "--", "me", "engagements")
    if tracked and tracked.stdout.strip():
        print("✗ В git уже есть файлы из me/ или engagements/. Уберите их из индекса (git rm --cached) и повторите.")
        return False
    remote = git("remote", "get-url", "origin")
    url = remote.stdout.strip() if remote and remote.returncode == 0 else ""
    if any(h in url for h in PUBLIC_TEMPLATE_HINTS):
        print("! origin указывает на публичный шаблон. Перед тем как класть материалы в kb/, создайте свой "
              "приватный репозиторий (Use this template → Private) и смените origin.")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if not privacy_ok():
        return 1
    created, kept = 0, 0
    for src_rel, dst_rel in COPIES:
        src, dst = ROOT / src_rel, ROOT / dst_rel
        if not src.exists():
            print(f"! нет шаблона {src_rel}")
            continue
        files = [src] if src.is_file() else sorted(p for p in src.rglob("*") if p.is_file())
        for f in files:
            target = dst if src.is_file() else dst / f.relative_to(src)
            if target.exists():
                kept += 1
                continue
            created += 1
            if args.dry_run:
                print(f"создам {target.relative_to(ROOT)}")
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, target)
    print(f"{'Будет создано' if args.dry_run else 'Создано'}: {created}, уже было: {kept}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
