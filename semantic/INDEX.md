---
description: Карта семантического слоя — тема вопроса, файл, метрики с примерами запросов; агент открывает нужный файл, а не весь слой
---

# Карта семантического слоя

Агент не читает все YAML подряд: находит тему здесь и открывает один файл. Запрос: `python3 scripts/metrics.py query <область>/<метрика>@<период>`.

| Тема вопроса | Файл | Метрики | Пример запроса |
|---|---|---|---|
| Выручка, прибыль, EBITDA, нормализация | `semantic/financials.yml` | `revenue`, `ebit`, `ebitda`, `normalization_adjustments`, `adjusted_ebitda`, `ebitda_margin`, `net_income` | `alfa/adjusted_ebitda@2025` |
| Баланс, оборотный капитал | `semantic/financials.yml` | `cash`, `short_term_debt`, `long_term_debt`, `lease_liabilities`, `trade_receivables`, `inventory`, `trade_payables`, `net_working_capital` | `alfa/net_working_capital@2025` |
| Долг и долговая нагрузка | `semantic/valuation.yml` | `total_debt`, `net_debt`, `net_debt_to_ebitda` | `alfa/net_debt@2025` |
| Мультипликаторы аналогов | `semantic/valuation.yml` | `median_ev_ebitda`, `mean_ev_ebitda`, `peer_count` | `alfa/median_ev_ebitda@2025` |
| Стоимость (сравнительный подход) | `semantic/valuation.yml` | `ev_market_approach`, `equity_value_market_approach` | `alfa/equity_value_market_approach@2025` |
| Загрузка команды | `semantic/practice.yml` | `billable_hours`, `available_hours`, `utilization` | `practice/utilization@2026-11` |
| Портфель проектов | `semantic/practice.yml` | `fee_in_progress`, `active_engagements` | `practice/fee_in_progress@all` |
| Метрики конкретного проекта | `engagements/<код>/calcs.yml` | по проекту | `<код>/<метрика>@<период>` |

База по умолчанию — аудированная. Управленческая: `alfa/revenue@2025?basis=management`.

Новая метрика: сначала в `calcs.yml` проекта; понадобилась во втором проекте — в общий файл слоя и строку сюда.
