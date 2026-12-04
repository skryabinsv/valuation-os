from vos.numbers import extract_numbers, matches_absolute, matches_flexible, numbers_in


def raws(text):
    return [n.raw for n in extract_numbers(text)]


def test_russian_formats_and_scale():
    nums = extract_numbers("Выручка 51 870 тыс. EUR, кредит 12,5 млн EUR, маржа 12,9%, мультипликатор 7,8x")
    assert [n.raw for n in nums] == ["51 870", "12,5", "12,9", "7,8"]
    assert nums[0].absolute == 51_870_000
    assert nums[1].absolute == 12_500_000
    assert nums[2].kind == "percent"
    assert nums[3].kind == "multiple"


def test_skips_years_dates_ids_counts_and_standards():
    text = ("1. В 2025 году по договору КД-17/2023 от 31.12.2025, ставка EURIBOR 3M, "
            "проект ALFA-2026-01, 3 этапа, аренда по МСФО 16 и IAS 36, период 2026-11")
    assert raws(text) == []


def test_negative_and_accounting_brackets():
    nums = extract_numbers("Расход -450 и (300) тыс. EUR")
    assert [n.value for n in nums] == [-450, -300]


def test_strict_scale_match():
    n = extract_numbers("12 500 EUR")[0]
    assert not matches_absolute(n, 12_500_000)
    n = extract_numbers("12 500 тыс. EUR")[0]
    assert matches_absolute(n, 12_500_000)
    n = extract_numbers("57,9 млн EUR")[0]
    assert matches_absolute(n, 57_876_000)  # округление до одного знака


def test_flexible_match_against_source():
    source = numbers_in("Задолженность на 31.12.2025: 12,5 млн EUR")
    assert matches_flexible(extract_numbers("12 500 тыс. EUR")[0], source)
    assert not matches_flexible(extract_numbers("12 700 тыс. EUR")[0], source)
