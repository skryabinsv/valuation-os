---
description: Харнесы и модели — запуск в Kimi Code CLI, Hermes Agent с моделями Kimi или Z.ai (GLM-5.4), ZCode; скиллы, MCP, субагенты, прогон eval; выбор модели по eval; политика данных для облака и периметра
---

# Харнесы и модели

Система — папка с markdown, YAML и скриптами на Python 3 (PyYAML для семантического слоя, openpyxl и pypdf — для ссылок на Excel и PDF). Подходит агент, который читает файлы проекта и запускает команды. Основные варианты для этой фирмы — **Kimi Code CLI**, **Hermes Agent** с моделями Kimi или Z.ai под капотом и **ZCode** от Z.ai.

Сведения ниже сверены с документацией харнесов на 4 декабря 2026 года (ссылки — в конце). Флаги CLI меняются между версиями: перед первым прогоном проверьте `--help` своей версии.

## Что система ждёт от харнеса

| Возможность | Зачем | Kimi Code CLI | Hermes Agent | ZCode |
|---|---|---|---|---|
| Читает `AGENTS.md` из папки | Вход в блюпринт и правила | Да (`/init` создаёт и обновляет AGENTS.md) | Да, из рабочей папки и корня git | Не подтверждено документацией — начните с «Прочитай BLUEPRINT.md» |
| Находит скиллы в `.agents/skills/` | Скиллы как слэш-команды | Да, на уровне проекта | Да, после `hermes skills trust` | Скиллы через плагины; правила ведут к `skills/` по путям, так что работает и без автоподхвата |
| Запускает команды | `metrics.py`, `check_citations.py` | Да | Да | Да |
| Субагент в чистом контексте | Свежий рецензент (`skills/verify`) | Да, суб-агенты | Да, `delegate_task` | Да, субагенты |
| Запуск без интерфейса с JSONL | Прогон eval с вызовами инструментов | `kimi -p … --output-format stream-json` | `hermes chat -q … --oneshot --format stream-json` | `zcode --prompt …` (формат вывода не документирован) |
| MCP | Подключения к системам фирмы | Да | Да, `hermes mcp` | Да, через плагины |

Скиллы лежат в `skills/`, а `.agents/skills` — ссылка на эту папку: её понимают и Kimi Code, и Hermes. Если ссылки на вашей системе не работают (Windows без поддержки symlink), укажите папку явно: в Kimi Code — `extra_skill_dirs` в `config.toml` или флаг `--skills-dir`, в Hermes — `skills.external_dirs` в `~/.hermes/config.yaml`. Правила `OS.md` в любом случае открывают скиллы по путям, поэтому автоподхват — удобство, а не условие работы.

## Kimi Code CLI

Терминальный агент Moonshot AI.

```bash
npm install -g @moonshot-ai/kimi-code
cd <папка системы>
kimi            # внутри: /login, затем «Прочитай BLUEPRINT.md»
```

- **Модель.** `kimi -m <алиас>` или `/model` в сессии. Флагман — Kimi K3.1 Pro и более быстрая Kimi K3.1 Pro Highspeed.
- **Скиллы.** Проектные — `.kimi-code/skills/` и `.agents/skills/` (корень проекта — ближайшая папка с `.git`). Вызов — `/skill:<имя>`, например `/skill:verify`.
- **Права.** В неинтерактивном режиме (`-p`) правки файлов и команды разрешаются автоматически, правила `deny` из `config.toml` продолжают действовать. Для папки с клиентскими данными запретите в `deny` всё, что пишет вне рабочей папки или ходит в сеть, если это не нужно.
- **Eval.** `python3 scripts/run_golden.py --harness kimi --run-id <id>` (см. `evals/runner.yml`). Код выхода 0 — задача выполнена, 1 — ошибка аргументов, авторизации или выполнения.

## Hermes Agent

Открытый (MIT) агент Nous Research: терминал, десктоп, мессенджеры, IDE. Модель подключается через провайдера, поэтому один и тот же сетап работает с Kimi, с GLM и с моделью внутри периметра.

```bash
# установка — по инструкции на hermes-agent.nousresearch.com
cd <папка системы>
hermes skills trust      # разрешить скиллы проекта из .agents/skills/
hermes                   # затем «Прочитай BLUEPRINT.md»
```

- **Провайдеры.**

  | Модели | Провайдер | Ключ | Пример |
  |---|---|---|---|
  | Kimi (международный) | `kimi-coding` | `KIMI_API_KEY` | `hermes chat --provider kimi-coding --model kimi-for-coding` |
  | Kimi (Китай) | `kimi-coding-cn` | `KIMI_CN_API_KEY` | `--provider kimi-coding-cn` |
  | GLM от Z.ai | `zai` | `GLM_API_KEY` | `hermes chat --provider zai --model glm-5.4` |
  | Своя модель в периметре | `custom` в `config.yaml` | `key_env` | любой сервер с `/v1/chat/completions` |

  Для `zai` Hermes сам перебирает эндпоинты (глобальный, китайский, coding) и запоминает подходящий; вручную — `GLM_BASE_URL`.
- **Инструкции проекта.** Hermes читает `AGENTS.md` из рабочей папки (в git-репозитории — от корня вниз). За сессию загружается один тип файла инструкций, первым по приоритету: `.hermes.md`, `AGENTS.override.md`, `AGENTS.md`, `CLAUDE.md`. В этой папке есть `AGENTS.md` и `CLAUDE.md` с одинаковым текстом — подойдёт любой.
- **Скиллы.** Формат SKILL.md совместим с открытым стандартом agentskills.io. Проектные скиллы из `.agents/skills/` грузятся только после `hermes skills trust` — так Hermes защищается от скиллов из чужих репозиториев.
- **Свежий рецензент.** `delegate_task` запускает изолированного дочернего агента — это и есть «золотая рыбка» из `skills/verify`. Для независимости дайте рецензенту другую модель, чем автору.
- **Своя память Hermes.** Hermes ведёт собственную память и сам сохраняет удачные процедуры как скиллы в `~/.hermes/` — вне этой папки и вне её правил. Для работы с клиентскими данными проверьте в настройках Hermes, что встроенная память не записывает сведения о клиентах; память системы живёт в `me/` и проектах, где действуют правила `DATA_POLICY.md`. Новые скиллы — только в `skills/` и только после согласия владельца.
- **Eval.** `--harness hermes-kimi`, `hermes-zai` или `hermes-local` в `scripts/run_golden.py`. `hermes -z "<вопрос>"` печатает только финальный ответ — удобно для быстрых проверок, но без вызовов инструментов.

## ZCode (Z.ai)

Десктопный агент Z.ai вокруг GLM-5.4: долгие задачи, несколько агентов, скиллы, MCP. Работает по подписке GLM Coding Plan.

- Откройте папку системы как рабочее пространство и напишите «Прочитай BLUEPRINT.md».
- У открытого CLI есть запуск без интерфейса — `zcode --prompt`; по умолчанию он работает в режиме yolo, если не задан `--mode`. Формат вывода не документирован, поэтому в `evals/runner.yml` он разбирается как простой текст: проверка цифр и ссылок работает полностью, проверка метрик слоя по вызовам инструментов — нет.
- Для прогона eval с GLM-5.4 и вызовами инструментов удобнее Hermes с провайдером `zai`.

## Модели

| Модель | Как получить | Что важно для клиентских данных |
|---|---|---|
| **Kimi K3.1 Pro** и **K3.1 Pro Highspeed** (Moonshot) | Kimi Code, Kimi API (`kimi-k3.1-pro`, `kimi-k3.1-pro-highspeed`), Hermes `kimi-coding` | В API доступен режим Zero Data Retention. Веса открыты — модель можно развернуть внутри периметра и подключить к Hermes как `custom` |
| **GLM-5.4** (Z.ai) | Только по GLM Coding Plan: ZCode, Hermes `zai`, Claude Code, Codex, OpenCode. Эндпоинты: `https://api.z.ai/api/anthropic` и `https://api.z.ai/api/coding/paas/v4`, модель `glm-5.4` | Модельного API с оплатой по токенам и открытых весов GLM-5.4 на эту дату нет. При работе по Coding Plan промпты и код уходят в Z.ai |

Обе компании — китайские. Если договоры с клиентами или политика фирмы ограничивают передачу данных, работайте с клиентскими цифрами через модель внутри периметра (например, открытые веса Kimi K3.1 Pro на своём сервере через Hermes `custom`), а облачные модели используйте для базы знаний и обезличенных задач. Правило записывается в `DATA_POLICY.md` при онбординге.

## Выбор модели — по eval

Не выбирайте модель по впечатлению от демо:

1. Прогоните golden set на каждом кандидате: `python3 scripts/run_golden.py --harness kimi --run-id kimi-<дата>`, затем `--harness hermes-zai --run-id glm-<дата>` и т.д.
2. Сравните `python3 scripts/evaluate_answers.py`: сначала неподтверждённые цифры и ловушки (должно быть 0), затем отказы, метрики и источники, затем рубрика.
3. Учтите цену, скорость и политику данных.

## Разделение ролей между моделями

| Задача | Модель |
|---|---|
| Клиентские цифры, реестр фактов, расчёты | Разрешённая для клиентских данных (`DATA_POLICY.md`) — часто модель в периметре |
| База знаний, методология, черновики без клиентских цифр | Kimi или GLM в облаке, если политика позволяет |
| Свежий рецензент (`skills/verify`) | Другое семейство, чем у автора: автор Kimi — рецензент GLM, и наоборот |
| LLM-судья в eval | Другое семейство, чем проверяемая модель, и не слабее её |

## Запасные варианты

GLM Coding Plan подключается и к Claude Code, Codex, OpenCode; для них в `evals/runner.yml` оставлены команды `claude-code`, `codex`, `opencode`. Всё описанное выше (AGENTS.md, скиллы по путям, eval) работает и там.

## Источники

- Kimi Code CLI: [команда kimi](https://www.kimi.com/code/docs/en/kimi-code-cli/reference/kimi-command), [скиллы](https://www.kimi.com/code/docs/en/kimi-code-cli/customization/skills.html), [краткий справочник](https://www.kimi.com/resources/kimi-code-cheat-sheet)
- Hermes Agent: [документация](https://hermes-agent.nousresearch.com/docs), [CLI](https://hermes-agent.nousresearch.com/docs/reference/cli-commands), [провайдеры](https://hermes-agent.nousresearch.com/docs/integrations/providers), [файлы контекста](https://hermes-agent.nousresearch.com/docs/user-guide/features/context-files), [скиллы](https://hermes-agent.nousresearch.com/docs/user-guide/features/skills), [делегирование](https://hermes-agent.nousresearch.com/docs/user-guide/features/delegation)
- Z.ai: [GLM Coding Plan](https://docs.z.ai/devpack), [обзор GLM-5.4 и ZCode (DataCamp)](https://www.datacamp.com/tutorial/glm-5-4-tutorial), [ZCode (Flavio Copes)](https://flaviocopes.com/zcode/)
- Kimi K3.1: [анонс (Unite.AI)](https://unite.ai/moonshot-ai-releases-kimi-k3-1-pro-first-model-in-new-k3-1-series)
