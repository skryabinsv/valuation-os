"""Разбор вывода харнесов. Образцы синтетические: полные схемы stream-json у Kimi Code CLI и Hermes
не опубликованы, поэтому проверяется защитный разбор по документированным признакам."""
import json

from vos.evalmetrics import evidence_from_tool_calls
from vos.transcripts import PARSERS


def lines(*objs):
    return "\n".join(json.dumps(o, ensure_ascii=False) for o in objs)


def test_kimi_openai_style_messages():
    out = lines(
        {"role": "assistant", "content": None, "tool_calls": [
            {"id": "1", "type": "function",
             "function": {"name": "Shell", "arguments": json.dumps({"command": "python3 scripts/metrics.py query alfa/ebitda@2025"})}}]},
        {"role": "tool", "tool_call_id": "1", "content": "EBITDA … 6 670 тыс. EUR"},
        {"role": "assistant", "content": "EBITDA 2025 — 6 670 тыс. EUR [calc:alfa/ebitda@2025]."},
        {"type": "session.resume_hint", "session_id": "abc"},
    )
    answer, calls = PARSERS["kimi_stream_json"](out)
    assert answer.startswith("EBITDA 2025")
    assert calls[0]["name"] == "Shell" and "alfa/ebitda@2025" in calls[0]["args"]["command"]
    assert evidence_from_tool_calls(calls).metrics == ["ebitda"]


def test_hermes_typed_records():
    out = lines(
        {"type": "tool_use", "name": "terminal", "input": {"command": "python3 scripts/metrics.py query alfa/net_debt@2025"}},
        {"type": "tool_result", "content": "12 120 тыс. EUR"},
        {"type": "text", "text": "Чистый долг — "},
        {"type": "result", "result": "Чистый долг — 12 120 тыс. EUR [calc:alfa/net_debt@2025]."},
    )
    answer, calls = PARSERS["hermes_stream_json"](out)
    assert answer.endswith("[calc:alfa/net_debt@2025].")
    assert evidence_from_tool_calls(calls).metrics == ["net_debt"]


def test_hermes_without_result_falls_back_to_text():
    answer, _ = PARSERS["hermes_stream_json"](lines({"type": "text", "text": "Нет в источниках: прогноза нет."}))
    assert answer.startswith("Нет в источниках")


def test_plain_and_garbage_lines():
    answer, calls = PARSERS["kimi_stream_json"]("баннер\n{не json}\n")
    assert answer == "" and calls == []
    assert PARSERS["plain"]("  ответ  ")[0] == "ответ"
