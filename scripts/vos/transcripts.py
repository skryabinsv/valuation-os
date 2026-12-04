"""Разбор вывода харнесов в единый транскрипт: ответ + вызовы инструментов.

Формат транскрипта (одна строка JSONL на вопрос):
{"id": "q01", "answer": "...", "tool_calls": [{"name": "shell", "args": {...}}],
 "retrieved_files": [...], "harness": "kimi", "model": "...", "run_id": "...", "ts": "..."}

Парсеры написаны защитно: полные схемы потокового вывода у Kimi Code CLI и Hermes не опубликованы
и меняются между версиями. Парсер ищет в каждой строке JSONL знакомые признаки ответа и вызова
инструмента. Если вызовы извлечь не удалось, eval судит по цитатам ответа и помечает это в отчёте.
Перед первым прогоном проверьте разбор на одном вопросе (`--only q09 --keep-sandbox`).
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Tuple


def _json_lines(text: str):
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            yield obj


def _args(value: Any) -> Dict:
    """Аргументы вызова бывают словарём или JSON-строкой (формат OpenAI)."""
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else {"raw": value}
        except json.JSONDecodeError:
            return {"raw": value}
    return {}


def _text(content: Any) -> str:
    """Текст сообщения: строка или список частей [{"type": "text", "text": ...}]."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") in (None, "text"))
    return ""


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


def parse_kimi_stream_json(stdout: str) -> Tuple[str, List[Dict]]:
    """Kimi Code CLI: `kimi -p ... --output-format stream-json`.

    По документации каждая строка — JSON-объект: сообщения с `role` и `content`, вызовы инструментов
    (`tool_calls`), результаты инструментов и служебная подсказка сессии. Итоговый ответ — последнее
    сообщение ассистента с текстом и без `tool_calls`.
    """
    answer, calls = "", []
    for ev in _json_lines(stdout):
        msg = ev.get("message") if isinstance(ev.get("message"), dict) else ev
        if msg.get("role") != "assistant":
            continue
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function") if isinstance(tc.get("function"), dict) else tc
            calls.append({"name": fn.get("name", ""), "args": _args(fn.get("arguments", fn.get("input")))})
        text = _text(msg.get("content"))
        if text and not msg.get("tool_calls"):
            answer = text
    return answer, calls


def parse_hermes_stream_json(stdout: str) -> Tuple[str, List[Dict]]:
    """Hermes Agent: `hermes chat -q ... --oneshot --format stream-json`.

    По документации записи бывают `text`, `tool_use`, `tool_result` и итоговая `result`.
    Имена полей внутри записей не опубликованы, поэтому берутся несколько вариантов.
    """
    answer, calls, texts = "", [], []
    for ev in _json_lines(stdout):
        kind = ev.get("type") or ev.get("event") or ""
        if kind in ("tool_use", "tool_call"):
            name = ev.get("name") or ev.get("tool") or ev.get("tool_name") or ""
            args = ev.get("input", ev.get("args", ev.get("arguments")))
            calls.append({"name": name, "args": _args(args)})
        elif kind == "text":
            texts.append(_text(ev.get("text", ev.get("content"))))
        elif kind == "result":
            final = ev.get("result", ev.get("text", ev.get("content")))
            if isinstance(final, (str, list)):
                answer = _text(final) if isinstance(final, list) else final
    return answer or "".join(texts).strip(), calls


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
    "kimi_stream_json": parse_kimi_stream_json,
    "hermes_stream_json": parse_hermes_stream_json,
    "claude_stream_json": parse_claude_stream_json,
    "codex_json": parse_codex_json,
    "plain": parse_plain,
}
