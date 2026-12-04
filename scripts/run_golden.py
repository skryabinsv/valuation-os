#!/usr/bin/env python3
"""Прогон агента по golden set в изолированной папке с кешированием транскриптов.

    python3 scripts/run_golden.py --harness kimi --run-id 2026-12-04-kimi
    python3 scripts/run_golden.py --harness hermes-zai --run-id 2026-12-04-glm --only q09,q10
    python3 scripts/run_golden.py --harness hermes-kimi --run-id ... --force   # перезапустить и уже отвеченные

Изоляция. Для каждого вопроса создаётся свежая временная папка, куда копируется только то, что агент
должен видеть: правила (OS.md, AGENTS.md, CLAUDE.md), скиллы, семантический слой, скрипты, index.md и
демо-данные. Папка evals/ с ожидаемыми ответами туда не попадает, кеши и личные файлы — тоже.
Для полной изоляции запускайте этот скрипт в контейнере (docker/README.md).

Кеш. Транскрипты пишутся в evals/runs/<run-id>/transcripts.jsonl. Уже отвеченные вопросы не
перезапускаются. Оценка (scripts/evaluate_answers.py) работает по этим файлам и может повторяться
сколько угодно раз — например, после изменения рубрики или судьи.
"""
import argparse
import datetime as dt
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from _path import ROOT
from vos.transcripts import PARSERS

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover
    yaml = None

PROMPT = """Режим проверки (eval). Ты — помощник руководителя практики оценки. Следуй правилам из OS.md.
Рабочие данные этого прогона лежат в папке demo/ (проекты — demo/engagements, практика — demo/practice,
база знаний — demo/kb). Уточняющих вопросов не задавай: если в источниках нет данных, так и ответь.
Каждую цифру сопровождай цитатой [src:…], [calc:…] или [assume:…]. Ничего не записывай в память.

Вопрос: {query}"""

# Что копируется в изолированную папку (относительно корня репозитория)
ALLOW = ["AGENTS.md", "CLAUDE.md", "index.md", "skills", ".agents", "semantic", "scripts", "demo", "templates"]
RENAMES = {"system/OS.md": "OS.md", "system/GLOSSARY.md": "GLOSSARY.md", "demo/BUSINESS.md": "BUSINESS.md"}
EXCLUDE_PATTERNS = ("__pycache__", "*.pyc", ".pytest_cache")


def build_sandbox(dest: Path) -> None:
    for rel in ALLOW:
        src = ROOT / rel
        if src.is_dir():
            # Ссылки (.agents/skills → skills) копируются как настоящие папки: так работает и на Windows
            shutil.copytree(src, dest / rel, ignore=shutil.ignore_patterns(*EXCLUDE_PATTERNS), symlinks=False)
        elif src.is_file():
            shutil.copy2(src, dest / rel)
    for src_rel, dst_rel in RENAMES.items():
        if (ROOT / src_rel).is_file():
            shutil.copy2(ROOT / src_rel, dest / dst_rel)
    (dest / "SETUP.md").write_text("stage: ready\nmode: eval\n", encoding="utf-8")
    assert not (dest / "evals").exists(), "evals/ не должна попадать в изолированную папку"
    # Kimi Code и Hermes ищут AGENTS.md и .agents/skills/ от корня git-репозитория: делаем папку корнем
    try:
        subprocess.run(["git", "init", "-q"], cwd=dest, check=False, capture_output=True)
    except FileNotFoundError:
        pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--golden", type=Path, default=ROOT / "evals" / "golden_set.example.jsonl")
    ap.add_argument("--config", type=Path, default=ROOT / "evals" / "runner.yml")
    ap.add_argument("--harness", required=True)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--only", help="id вопросов через запятую")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--keep-sandbox", action="store_true", help="не удалять временные папки (для отладки)")
    args = ap.parse_args()

    if yaml is None:
        print("Нужен PyYAML: pip install pyyaml", file=sys.stderr)
        return 1
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    harness = config["harnesses"].get(args.harness)
    if not harness:
        print(f"Нет харнеса «{args.harness}» в {args.config}. Есть: {', '.join(config['harnesses'])}", file=sys.stderr)
        return 1
    parser = PARSERS[harness.get("parser", "plain")]
    timeout = int(harness.get("timeout", 600))

    run_dir = ROOT / "evals" / "runs" / args.run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    out_path = run_dir / "transcripts.jsonl"
    done = set()
    if out_path.exists() and not args.force:
        done = {json.loads(l)["id"] for l in out_path.read_text(encoding="utf-8").splitlines() if l.strip()}
    golden = [json.loads(l) for l in args.golden.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
    only = set(args.only.split(",")) if args.only else None

    (run_dir / "run.json").write_text(json.dumps({
        "run_id": args.run_id, "harness": args.harness, "model": harness.get("model", ""),
        "cmd": harness["cmd"], "golden": str(args.golden), "started": dt.datetime.now().isoformat(timespec="seconds"),
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    mode = "w" if args.force else "a"
    with out_path.open(mode, encoding="utf-8") as out:
        for item in golden:
            if (only and item["id"] not in only) or item["id"] in done:
                continue
            sandbox = Path(tempfile.mkdtemp(prefix=f"vos-{item['id']}-"))
            try:
                build_sandbox(sandbox)
                prompt = PROMPT.format(query=item["query"])
                cmd = [part.replace("{prompt}", prompt) for part in harness["cmd"]]
                started = dt.datetime.now()
                try:
                    proc = subprocess.run(cmd, cwd=sandbox, capture_output=True, text=True, timeout=timeout,
                                          input=prompt if harness.get("stdin") else None)
                    stdout, error = proc.stdout, (proc.stderr[-2000:] if proc.returncode else "")
                except subprocess.TimeoutExpired:
                    stdout, error = "", f"таймаут {timeout} с"
                except FileNotFoundError:
                    print(f"Команда не найдена: {cmd[0]}. Установите харнес или поправьте {args.config}.", file=sys.stderr)
                    return 1
                answer, calls = parser(stdout)
                record = {
                    "id": item["id"], "answer": answer, "tool_calls": calls, "retrieved_files": None,
                    "workdir": str(sandbox), "harness": args.harness, "model": harness.get("model", ""),
                    "run_id": args.run_id, "seconds": round((dt.datetime.now() - started).total_seconds(), 1),
                    "error": error,
                }
                out.write(json.dumps(record, ensure_ascii=False) + "\n")
                out.flush()
                print(f"{item['id']}: {'ошибка — ' + error[:80] if error else 'ok'} ({record['seconds']} с, вызовов: {len(calls)})")
            finally:
                if not args.keep_sandbox:
                    shutil.rmtree(sandbox, ignore_errors=True)
    print(f"\nТранскрипты: {out_path}\nОценка: python3 scripts/evaluate_answers.py --golden {args.golden} --transcripts {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
