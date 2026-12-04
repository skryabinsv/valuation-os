---
description: Как подключить управленческие данные практики — выгрузки учёта времени и реестра проектов, формат столбцов, обновление
access: team
---

# Данные практики

Помощник считает загрузку и портфель через `semantic/practice.yml`. Нужны две выгрузки (CSV, UTF-8):

| Файл | Столбцы | Откуда |
|---|---|---|
| `timesheets.csv` | `employee,role,month,billable_hours,available_hours` | Тайм-трекер, выгрузка за месяц |
| `engagements_register.csv` | `code,client,service,status,fee_eur,start,due,manager` | CRM или реестр проектов |

Если столбцы называются иначе — поправьте `column:` в `semantic/practice.yml`, а не файл выгрузки. Обновление — новой выгрузкой раз в неделю перед `/weekly` или через MCP-подключение только на чтение (`docs/connectors.md`).

Пример данных — `demo/practice/`.
