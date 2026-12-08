# rtk — CLI-proxy для сжатия вывода команд

**Слой:** 1 (CLI output). **Репо:** [rtk-ai/rtk](https://github.com/rtk-ai/rtk). **Лицензия:** Apache 2.0. **Язык:** Rust (single binary, zero deps).

## Технологии

- **PreToolUse hook** в агенте (Claude Code и 17 других: Copilot, Cursor, Gemini CLI, Codex, Windsurf, Cline, Roo, OpenCode, Kilo, Antigravity, Kimi): `rtk init -g` переписывает вызов `git status` → `rtk git status` прозрачно для агента.
- **Стратегии компрессии на YAML-конфиге**: strip ANSI, дедупликация повторных строк, коллапс похожих соседних строк, трuncation сверх нужного, группировка.
- **Пер-командные фильтры**: тесты → только падения с assertion; git → компактный статус/уменьшенный diff-контекст/1 строка на коммит; ls/tree/grep → деревья со счётчиками, матчи сгруппированы по файлам; ruff/eslint/clippy → группировка по правилу и файлу; docker/kubectl → только ключевые поля.
- **`rtk bypass`** — пропустить фильтрацию; **`rtk gain`** — статистика сэкономленных токенов (bytes/4); **rtk-proxy** — демон, прогоняющий и provider-API трафик (снятие байт без слома prompt cache + маршрутизация на дешёвые модели).

## Как работает (по заявлению автора)

```
агент вызывает git status
  → hook заменяет на rtk git status
  → rtk выполняет оригинал, сжимает вывод
  → агент читает 3 строки вместо 40
```

Гарантии: never blocks (ошибка фильтра → сырой вывод, exit code проходит неизменным), never worse (не печатает больше оригинала), ничего не скрывается (обрезанное указывает, где полный версия).

## Плюсы

- Прозрачная интеграция: агент ничего не меняет в поведении, ноль дисциплины со стороны промптов.
- Самый широкий охват клиентов (18 инструментов).
- Метрики (`gain`) прямо отвечают на вопрос «сколько сэкономили».
- Fail-open: поломка фильтра не ломает агента.
- Apache 2.0, один бинарник.

## Минусы

- Хук видит только shell-вызовы; встроенные Read/Grep/Glob Claude Code проходят мимо (в CC часть пайплайнов можно включить отдельно).
- Явное **расхождение заявок и независимых замеров**: 60–90% (first-party) vs **−48% средний** на ~126K команд (independent) vs **~3.7% реального spend** ([byteiota](https://byteiota.com/rtk-cli-proxy-llm-token-savings/), [computalis](https://www.computalis.cc/p/token-saving-tools-for-coding-agents)).
- Токены считаются как bytes/4 — грубо.
- Риск «восстановительных циклов»: если фильтр убрал нужное, агент перезапускает команду (исследование [2607.12161](https://arxiv.org/html/2607.12161): сжатое ≠ дешёвое).
- Нет семантики «доказательства» — это фильтры, не ранжирование под задачу.

## Доказательства

| Класс | Цифры |
|-------|-------|
| first-party | cargo test −91.8%, git status −80.8%, grep −49.5%; 2900+ команд; на реальном Rust-проекте −65.7% среднее по 14 командам |
| independent | −48% среднее (126K команд); на «чистом» выводе 0% |
| cost | ~3.7% total session spend |

## Сравнение с multi-cli

| | rtk | multi-cli |
|---|-----|-----------|
| Модель | прозрачный proxy/hook, 1 команда за вызов | явный батч N команд/чтений за 1 вызов |
| Сжатие | контент-фильтры per-command | только tail-эвристика + spill |
| Поиск | фильтры для grep/tree | BM25 + дерево + лимиты |
| Метрики | `gain` | ❌ |
| Интеграция | 18 клиентов | обёртки `.sh` + python -m |

**Что взять:** per-command фильтры (git/тесты/ls), strip ANSI, `gain`-статистику, философию never-worse/fail-open, YAML-конфиг стратегий.

**Источники:** [rtk-ai/rtk](https://github.com/rtk-ai/rtk) · [byteiota: RTK review](https://byteiota.com/rtk-cli-proxy-llm-token-savings/) · [computalis comparison](https://www.computalis.cc/p/token-saving-tools-for-coding-agents) · [balazscsorba top-20](https://balazscsorba.com/blog/token-saving-tools-coding-agents-top-20)

## Кодовый разбор (декабрь 2026, исходники `rtk-ai/rtk`, Rust)

Клон `.rivals-src/rtk` (старый `winterrx/rtk` удалён — репо переехало в org **rtk-ai**; PyPI `RTk` — чужой пакет GPIO). Разобраны `src/{core,filters,cmds,discover,hooks}`.

**Три обещания (дословно из README):** *Never blocks* (фильтр упал → сырой вывод, exit passthrough), *Never worse* (не напечатать больше, чем команда — реализовано как `core/guard.rs::never_worse(raw, filtered) -> &str`), *Nothing hidden* (срезанное говорит, где полное; `rtk bypass <cmd>` — несжатый прогон, но с трекингом в `rtk gain`). **Каждый фильтр допускается к релизу только если срезает ≥20%** — release-gate на уровне CI.

**TOML-фильтры** (`src/filters/*.toml`, 70+): `match_command` (regex), `strip_ansi`, `strip_lines_matching`, `max_lines`, `truncate_lines_at`, `on_empty` + **`[[tests]]` input/expected внутри самого фильтра** — фильтр приезжает со golden-тестами (пример: `terraform-plan.toml` — strip `Refreshing state`, cap 80, `on_empty = "no changes detected"`).

**Cap-классы** (`core/truncate.rs`) — лимит по типу сигнала: `CAP_ERRORS=20`, `CAP_WARNINGS=10`, `CAP_LIST=20`, `CAP_INVENTORY=50`; `reduced(cap, by)` — underflow-safe (property-тест на все значения до `usize::MAX`).

**Каталоги кода:** `src/cmds/` — Rust-фильтры по экосистемам (git, js, python, rust, go, dotnet, jvm, php, ruby, scala, system, cloud); `src/core/{classify,guard,arg_tokenizer,truncate,tee,retriever}`; `example_plugins.rs` — плагинный API: `Method { name, info: MethodInfo{lossy: bool, recovery: Recovery::Recall|…}, apply(block, ctx) }` — **декларация lossiness + recovery-режима** на уровне плагина.

**Discover/hooks:** `discover/{shell_wrapper,lexer,rules,registry}` — обнаружение и перехват команд; правила rewrite несут **два уровня безопасности** `producer_safe/final_safe` + «pipeline stage positions, где можно переписывать» (#3171); `hooks/` — интеграции claude/copilot/gemini/antigravity/vibe + `permissions.rs`, `integrity.rs`, `trust.rs`, `hook_audit_cmd` (аудит за N дней), `decision.rs`.

**Метрики:** `rtk gain` — сбережения по командам/прокси; `bypass` пишется в статистику (обход виден). Pipelines — построчные включатели поверх базового компрессора; proxy — отдельный BUSL-бинарь.

**Что взяли в plan:** cap-классы (01), line-ops+tests в манифесте (formats §3), `--raw`/bypass (01), gate ≥20% на новый плагин (01), never-worse guard как функция (страховки 00).
