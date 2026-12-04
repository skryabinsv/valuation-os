"""Извлечение и сравнение чисел в русском и английском тексте.

Задача модуля — найти в ответе помощника каждую «фактическую» цифру и уметь сравнить её
с числом из источника с учётом масштаба (тыс., млн), процентов, мультипликаторов и округления.

Что не считается фактической цифрой (пропускается):
- годы (1900–2100) без масштаба и единиц;
- даты (31.12.2025, 2025-12-31, 2026-11);
- маркеры списков в начале строки («1.», «2)»);
- целые числа до 12 без единиц — это счёт («3 этапа», «2 источника»);
- части идентификаторов (КД-17/2023, ALFA-2026-01, Q3, 3M).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence

_SPACES = "    "

# Даты и периоды маскируются до поиска чисел
_DATE_PATTERNS = [
    re.compile(r"(?<!\d)\d{1,2}\.\d{1,2}\.\d{2,4}(?!\d)"),  # 31.12.2025
    re.compile(r"(?<!\d)\d{4}-\d{2}(?:-\d{2})?(?!\d)"),  # 2025-12-31, 2026-11
    re.compile(r"(?<!\d)\d{1,2}/\d{1,2}/\d{2,4}(?!\d)"),  # 12/31/2025
    re.compile(r"(?<!\d)\d{1,2}:\d{2}(?!\d)"),  # 10:30
]

_NUM_RE = re.compile(
    r"(?<![\w.,\-/])"  # не середина слова, числа или идентификатора
    r"(?P<neg>[-−]\s?)?"
    r"(?P<num>\d{1,3}(?:[    ]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
)

_SCALE_RE = re.compile(
    r"^(?P<word>тыс(?:\.|яч\w*)?|млн\.?|миллион\w*|млрд\.?|миллиард\w*|трлн\.?|"
    r"thousand\w*|k|mn|m|million\w*|bn|billion\w*)(?![\w])",
    re.IGNORECASE,
)
_SCALE_VALUES = {
    "тыс": 1e3, "тысяч": 1e3, "thousand": 1e3, "k": 1e3,
    "млн": 1e6, "миллион": 1e6, "mn": 1e6, "m": 1e6, "million": 1e6,
    "млрд": 1e9, "миллиард": 1e9, "bn": 1e9, "billion": 1e9,
    "трлн": 1e12,
}
_ATTACHED_SCALE_RE = re.compile(r"^(?P<word>k|mn|m|bn|тыс\.?|млн\.?|млрд\.?)(?![\w])")
_PERCENT_RE = re.compile(r"^(%|п\.\s?п\.|процент\w*|percent\w*|pp\b)", re.IGNORECASE)
_MULTIPLE_RE = re.compile(r"^[xх×](?![\w])", re.IGNORECASE)
_LIST_MARKER_RE = re.compile(r"^\s*(?:[#>*\-+]\s*)*$")

# Множители для «гибкого» сравнения с источником, где масштаб неизвестен
FLEX_MULTIPLIERS = (1e-9, 1e-6, 1e-3, 1.0, 1e3, 1e6, 1e9)


@dataclass
class Number:
    raw: str
    value: float  # как написано, без учёта масштаба, со знаком
    decimals: int  # знаков после запятой — для допуска на округление
    scale: float = 1.0  # множитель из слова «тыс.», «млн» и т.п.
    kind: str = "plain"  # plain | percent | multiple
    has_scale_word: bool = False
    start: int = 0
    end: int = 0
    skipped: Optional[str] = None  # причина, если число не считается фактическим

    @property
    def absolute(self) -> float:
        return self.value * self.scale


def _mask_dates(text: str) -> str:
    for pattern in _DATE_PATTERNS:
        text = pattern.sub(lambda m: " " * len(m.group(0)), text)
    return text


def _parse_value(num: str) -> tuple[float, int]:
    s = num
    for ch in _SPACES:
        s = s.replace(ch, "")
    # Английская запись тысяч: 51,870,000 или 1,234.5
    if re.fullmatch(r"\d{1,3}(,\d{3}){2,}(\.\d+)?", s) or re.fullmatch(r"\d{1,3}(,\d{3})+\.\d+", s):
        s = s.replace(",", "")
    else:
        s = s.replace(",", ".")
    decimals = len(s.split(".", 1)[1]) if "." in s else 0
    return float(s), decimals


def extract_numbers(text: str, keep_all: bool = False) -> List[Number]:
    """Находит числа в тексте. keep_all=True возвращает и пропущенные (с причиной в .skipped)."""
    masked = _mask_dates(text)
    found: List[Number] = []
    for m in _NUM_RE.finditer(masked):
        raw = m.group(0)
        value, decimals = _parse_value(m.group("num"))
        if m.group("neg"):
            value = -value
        end = m.end()
        rest = masked[end:]
        number = Number(raw=raw.strip(), value=value, decimals=decimals, start=m.start(), end=end)

        # Сразу за числом буква: допускаем только «x», «%» и масштаб слитно (12.5m)
        if rest[:1] and (rest[0].isalpha() or rest[0].isdigit()):
            if _MULTIPLE_RE.match(rest):
                number.kind = "multiple"
            elif _PERCENT_RE.match(rest):
                number.kind = "percent"
            elif _ATTACHED_SCALE_RE.match(rest):
                # Только строчные суффиксы: «12.5m», «40k». «3M» — это срок (3 месяца), а не миллионы
                word = _ATTACHED_SCALE_RE.match(rest).group("word")
                number.scale, number.has_scale_word = _scale_of(word), True
            else:
                number.skipped = "identifier"
        else:
            stripped = rest.lstrip(_SPACES + "\t")
            # Открывающая скобка «(450)» — бухгалтерский минус
            if masked[m.start() - 1 : m.start()] == "(" and stripped[:1] == ")":
                number.value = -abs(number.value)
                stripped = stripped[1:].lstrip()
            if _PERCENT_RE.match(stripped):
                number.kind = "percent"
            elif _MULTIPLE_RE.match(stripped):
                number.kind = "multiple"
            else:
                sm = _SCALE_RE.match(stripped)
                if sm:
                    number.scale, number.has_scale_word = _scale_of(sm.group("word")), True

        if number.skipped is None:
            number.skipped = _skip_reason(number, masked)
        if keep_all or number.skipped is None:
            found.append(number)
    return found


def _scale_of(word: str) -> float:
    w = word.lower().rstrip(".")
    for key, val in _SCALE_VALUES.items():
        if w == key or (len(key) > 2 and w.startswith(key)):
            return val
    return 1.0


_REFERENCE_PREFIX_RE = re.compile(
    r"(?:МСФО|IFRS|IAS|IVS|ФСО|ПБУ|ISO|ASC|ст\.|статья|статьи|пункт|п\.|раздел|глава|№|N)[\s\u00a0]*\(?$",
    re.IGNORECASE,
)


def _skip_reason(n: Number, text: str) -> Optional[str]:
    plain_int = n.kind == "plain" and not n.has_scale_word and n.decimals == 0
    if plain_int and _REFERENCE_PREFIX_RE.search(text[max(0, n.start - 12) : n.start]):
        return "reference"  # номер стандарта, статьи, пункта: «МСФО 16», «IAS 36», «п. 4»
    compact = not any(ch in n.raw for ch in _SPACES)
    if plain_int and compact and 1900 <= abs(n.value) <= 2100:
        return "year"
    line_start = text.rfind("\n", 0, n.start) + 1
    prefix = text[line_start : n.start]
    after = text[n.end : n.end + 2]
    if plain_int and _LIST_MARKER_RE.match(prefix) and after[:1] in (".", ")"):
        return "list_marker"
    if plain_int and abs(n.value) <= 12:
        return "count"
    return None


def close_enough(answer: Number, target: float, rel_tol: float = 1e-3) -> bool:
    """Сравнивает число из ответа с целевым значением, выраженным в тех же единицах, что и ответ."""
    shown = abs(answer.value)
    target = abs(target)
    if target == 0:
        return shown == 0
    tol = max(rel_tol * target, 0.5 * 10 ** (-answer.decimals))
    return math.isclose(shown, target, abs_tol=tol)


def matches_absolute(answer: Number, target_abs: float, context_scale: Optional[float] = None,
                     reporting_scale: Optional[float] = None, rel_tol: float = 1e-3) -> bool:
    """Строгое сравнение с известным абсолютным значением (EUR, а не тыс. EUR).

    Если в ответе есть слово масштаба — сравниваем точно с учётом масштаба.
    Если нет — допускаем масштаб из контекста (заголовок таблицы) или масштаб отчётности проекта.
    Число без масштаба и без контекста сравнивается как есть: «12 500» не равно 12,5 млн.
    """
    if answer.kind in ("percent", "multiple"):
        return close_enough(answer, target_abs, rel_tol)
    if answer.has_scale_word:
        return close_enough(answer, target_abs / answer.scale, rel_tol)
    scales = [1.0]
    if context_scale:
        scales.append(context_scale)
    if reporting_scale:
        scales.append(reporting_scale)
    return any(close_enough(answer, target_abs / s, rel_tol) for s in scales)


def matches_flexible(answer: Number, candidates: Iterable[Number], rel_tol: float = 1e-3) -> Optional[Number]:
    """Гибкое сравнение с числами из источника, у которых масштаб может быть не указан.

    Проверяет, что «цифры те же» с точностью до степени тысячи и перевода доли в проценты.
    Строгость масштаба обеспечивают ожидаемые значения в golden set и реестр фактов.
    """
    answer_abs_unit = answer.scale if answer.has_scale_word else 1.0
    for cand in candidates:
        base = abs(cand.value) * cand.scale
        options = [base * m for m in FLEX_MULTIPLIERS]
        if answer.kind == "percent" and cand.kind != "percent":
            options += [base * 100]
        for opt in options:
            if close_enough(answer, opt / answer_abs_unit, rel_tol):
                return cand
    return None


def numbers_in(text: str) -> List[Number]:
    """Все числа источника, включая годы и счёт: для поиска совпадений в источнике."""
    return [n for n in extract_numbers(text, keep_all=True) if n.skipped != "identifier"]


def format_number(value: float, decimals: int = 0) -> str:
    s = f"{abs(value):,.{decimals}f}".replace(",", " ").replace(".", ",")
    return ("-" if value < 0 else "") + s


def scale_word_in(text: str) -> Optional[float]:
    """Масштаб, упомянутый в строке (для заголовков таблиц вида «Показатель, тыс. EUR»)."""
    m = re.search(r"(?<![\w])(тыс\.?|млн\.?|млрд\.?|thousand|million|billion)(?![\w])", text, re.IGNORECASE)
    return _scale_of(m.group(1)) if m else None


__all__ = [
    "Number",
    "extract_numbers",
    "numbers_in",
    "close_enough",
    "matches_absolute",
    "matches_flexible",
    "format_number",
    "scale_word_in",
]
