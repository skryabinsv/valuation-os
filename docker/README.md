---
description: Как прогнать eval в контейнере — полная изоляция агента от кешей, личных файлов и ожидаемых ответов
---

# Прогон eval в контейнере

`scripts/run_golden.py` уже изолирует каждый вопрос во временной папке без `evals/`. Контейнер добавляет изоляцию от домашней папки, кешей харнеса и других проектов на машине.

```bash
docker build -t valuation-os-eval -f docker/Dockerfile .

# Установите харнес внутри образа. Kimi Code CLI: npm install -g @moonshot-ai/kimi-code
# Hermes Agent — по инструкции на hermes-agent.nousresearch.com

docker run --rm -it \
  -v "$PWD":/work:ro \
  -v "$PWD/evals/runs":/work/evals/runs \
  -e KIMI_API_KEY -e GLM_API_KEY \
  valuation-os-eval \
  python3 scripts/run_golden.py --harness hermes-kimi --run-id docker-2026-12-04
```

- Код и данные смонтированы только на чтение, записывать можно только в `evals/runs`.
- Ключ API передаётся переменной окружения, не хранится в образе.
- Клиентские данные в контейнер не монтируйте: экзамен идёт на `demo/`.

Это шаблон: имя пакета харнеса и переменные окружения проверьте по документации своего харнеса.
