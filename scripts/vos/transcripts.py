"""Разбор вывода харнесов в единый транскрипт: ответ + вызовы инструментов.

Формат транскрипта (одна строка JSONL на вопрос):
{"id": "q01", "answer": "...", "tool_calls": [{"name": "Bash", "args": {...}}],
 "retrieved_files": [...], "harness": "claude-code", "model": "...", "run_id": "...", "ts": "..."}

Парсеры написаны защитно: форматы потокового вывода у харнесов меняются между версиями.
Если вызовы инструментов не удалось извлечь, eval судит по цитатам ответа и помечает это.
"""

from __future__ import annotations

import json
from typing import Dict, List, Tuple


def _json_lines(text: str):
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            yield json.loads(line)
        except json.JSONDecodeError:
            continue


def parse_claude_stream_json(stdout: str) -> Tuple[str, List[Dict]]:
    """Claude Code: `claude -p ... --output-format stream-json --verbose`."""
    answer, calls, texts = "", [], []
    for ev in _json_lines(stdout):
        if ev.get("type") == "assistant":
            for block in (ev.get("message") or {}).get("content", []) or []:
                if block.get("type") == "tool_use":
                    calls.append({"name": block.get("name", ""), "args": block.get("input") or {}})
                elif block.get("type") == "text":
                    texts.append(block.get("text", ""))
        elif ev.get("type") == "result" and isinstance(ev.get("result"), str):
            answer = ev["result"]
    return answer or (texts[-1] if texts else ""), calls


def parse_codex_json(stdout: str) -> Tuple[str, List[Dict]]:
    """Codex CLI: `codex exec --json ...`. Берём команды и последнее сообщение агента."""
    answer, calls = "", []
    for ev in _json_lines(stdout):
        item = ev.get("item") if isinstance(ev.get("item"), dict) else ev
        itype = item.get("type") or item.get("item_type") or ""
        if "command" in item and isinstance(item.get("command"), (str, list)):
            cmd = item["command"] if isinstance(item["command"], str) else " ".join(item["command"])
            calls.append({"name": "shell", "args": {"command": cmd}})
        elif itype in ("agent_message", "assistant_message", "message") and isinstance(item.get("text"), str):
            answer = item["text"]
    return answer, calls


def parse_plain(stdout: str) -> Tuple[str, List[Dict]]:
    """Любой харнес: весь вывод — это ответ, вызовов инструментов нет."""
    return stdout.strip(), []


PARSERS = {
    "claude_stream_json": parse_claude_stream_json,
    "codex_json": parse_codex_json,
    "plain": parse_plain,
}
