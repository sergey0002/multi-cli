# 01. Архитектура, установка, точки входа

## 1. Пакет и версия

- Имя пакета: `multi-cli`, версия `3.0.0` (`pyproject.toml`, `multi_cli/__init__.py:5`).
- Python: `requires-python = ">=3.10"`.
- Внешних зависимостей нет: плагины — Python-классы, подсказки — `hints.json`.
- Автор: `CopyTrust` (`pyproject.toml`).

## 2. Консольные точки входа (`pyproject.toml [project.scripts]`)

| Скрипт | Цель | Модуль |
|--------|------|--------|
| `multi-exec` | `multi_cli.exec:main_entry` | `multi_cli/exec.py` |
| `multi-search` | `multi_cli.search:main_entry` | `multi_cli/search.py` |
| `multi-bench` | `multi_cli.bench:main_entry` | `multi_cli/bench.py` |
| `multi-metrics` | `multi_cli.metrics:main_entry` | `multi_cli/metrics.py` |

`main_entry()` каждой точки — `sys.exit(main(sys.argv[1:]))`. Дополнительно модули
запускаются как `python3 -m multi_cli.exec` и т.п. (блок `if __name__ == "__main__"`).

## 3. Обёртки-скрипты в репозитории

Тонкие bash-обёртки для запуска из папки проекта без установки:

- `multi-exec.sh` — `export PYTHONPATH="$SCRIPT_DIR"` и `exec python3 -m multi_cli.exec "$@"`.
- `multi-search.sh` — то же для `python3 -m multi_cli.search`.
- `multi-metrics.sh` — то же для `python3 -m multi_cli.metrics`.

Все используют `set -euo pipefail`.

## 4. Структура пакета

```
multi_cli/
├── __init__.py          # __version__, EXIT_OK/EXIT_FAIL/EXIT_ARGS, CUT_MARKER
├── cli.py               # parse_argv, emit_jsonl, emit_budget_jsonl, fail, truncate, tail_lines
├── config.py            # DEFAULT_CONFIG, load_config, load_settings, deep_merge
├── exec.py              # multi-exec
├── search.py            # multi-search
├── rerank.py            # BM25-реранкер
├── symbols.py           # оглавление символов (regex)
├── hints.py             # загрузка подсказок
├── hints.json           # тексты подсказок
├── errlog.py            # журнал ошибок обёртки
├── store.py             # spill-хранилище, локи, снапшоты, cleanup
├── hooks.py             # opt-in хуки Pre/PostToolUse
├── session.py           # идентификация агента и сессии по окружению
├── metrics.py           # multi-metrics: отчёт по метрикам
├── rowview.py           # проекция row/_meta на emit-слое (signal-only)
├── tokens.py / tokens/  # точный подсчёт токенов (cl100k_base; ранги в пакете)
├── tools/               # переиспользуемые механизмы: table, text, rank, scan, group
└── plugins/
    ├── __init__.py      # публичный API
    ├── _engine.py       # process() и pre_rewrite()
    ├── _dispatch.py     # токенизация, нормализация, разворачивание обёрток
    ├── _pyplugin.py     # Plugin, реестр, матч, apply, children (§2.10.1)
    ├── _loader.py       # загрузка builtin/drop-in Python-плагинов
    ├── _doc.py          # OutputDoc — строковые операции и ответ плагина
    ├── _answers.py      # построение verdict/counts/items/where по слагу
    ├── _pre.py          # rewrite до subprocess (inject/defaults/env/deny)
    ├── _generic.py      # ansi_strip, noise_filter, json_compact, preview, stderr_floor
    ├── _critical.py     # критические строки, recovery, fact-recall
    ├── _git.py          # сводка lockfile-блоков git diff
    ├── _dedup.py        # дедуп и range-refs
    ├── _metrics.py      # запись, чтение и сводка метрик
    ├── _script_base.py  # общий digest для script/* и php
    ├── _treegroup.py    # иерархическая группировка вывода
    └── <domain>/<name>/plugin.py  # git, search, read, test, lint, build, pkg, gh, docker, script, php, sys
```

Логика плагинов — Python-классы в `<domain>/<name>/plugin.py`: метаданные
задаются атрибутами класса, обработка — методом `transform(doc)`. Пакетные
данные описаны в `pyproject.toml` `[tool.setuptools.package-data]`:
`hints.json`, `tokens/*.tiktoken`; YAML-файлов в пакете нет.

## 5. Поток выполнения `multi-exec` (укрупнённо)

```
main()                                  exec.py:1156
 ├─ parse_argv (cli.parse_argv)         → values, positional
 ├─ валидация флагов/конфига            (detail, bytes/text, symbols, timeout, dates, max_output_tokens)
 ├─ load_settings()                     config.py:215
 ├─ _load_items() + _item_order()       порядок --input/--cmd/--read как в CLI
 ├─ предвалидация всех --read           _parse_read(strict=True)
 ├─ проверка parallel-allowlist         _parallel_safe()
  ├─ store.cleanup(keep_days)            удаление старых дней
  ├─ store.cleanup_metrics(metrics.keep_days)  удержание метрик
  ├─ cfg["_batch_id"] / cfg["_session"]  идентичность прогона для метрик
  ├─ for item: _run_cmd() / _run_read()
  │    _run_cmd → lock id → clear_spills → pre_rewrite
  │             → subprocess(bash -c) → spill stdout/stderr
  │             → [dedup lookup] → plugins.process(row) → [dedup record]
  │             → _metrics.record_row(row)   (все пути: cmd/read/dedup/raw)
  │    _run_read → lock id → read slice → [mtime filter] → spill read
  │             → [signatures | binary | window] → [range-ref] → plugins.process(row)
  │             → _metrics.record_row(row)
  ├─ --detail preview|full               инлайн-превью/полный текст
  ├─ метрики (aggregate/gain)            по полным rows
  ├─ rowview.project_row/project_meta    проекция «signal-only» (--row compact)
  ├─ emit_jsonl / emit_budget_jsonl      JSONL + _meta, exit code
  └─ append_emit_metrics(...)            после публикации: фактические байты
```

`multi-search` (`search.py:_main`) парсит grep-совместимые флаги, выбирает rg или
grep-fallback, собирает совпадения, применяет даты/фильтр/лимиты/ранжирование и
печатает дерево / flat / count / files-only; `main()` пишет одну метрику
`kind=search` из аккумулятора публикации.

`multi-metrics` (`metrics.py`) читает метрики из `<root>/_metrics/*.jsonl`
(и легаси `<day>/_metrics.jsonl`) и печатает сводку; ничего не запускает.

Подробности — в [03-exec.md](03-exec.md), [04-search.md](04-search.md),
[05-plugin-engine.md](05-plugin-engine.md).

## 6. Коды возврата (общие)

Определены в `multi_cli/__init__.py:7-9`:

| Константа | Значение |
|-----------|----------|
| `EXIT_OK` | 0 |
| `EXIT_FAIL` | 1 |
| `EXIT_ARGS` | 2 |

Правила по командам:

- `multi-exec`: `0` — все элементы `ok`; `1` — хотя бы один не `ok`
  (JSON всё равно полный); `2` — ошибка аргументов/батча
  (`exec.py:1637`, `cli.py:118-119`).
- `multi-search`: `0` — есть совпадения (даже если inline-строки скрыты лимитами);
  `1` — совпадений нет; `2` — ошибка аргументов/backend/нет rg и grep
  (`search.py:44`, `search.py:1063`, `search.py:1083`).
- `multi-bench`: `0` — все задачи прошли; `1` — есть провалы; `2` — ошибка ввода
  (`bench.py:123`, `bench.py:143`).
- `multi-metrics`: `0` — записи есть; `1` — записей нет; `2` — ошибка
  аргументов/записи файла.
- Все CLI при `--help`/`-h` печатают USAGE и возвращают `0`.

## 7. Установка

```bash
pip install .                     # ставит пакет и скрипты multi-exec/multi-search/multi-bench/multi-metrics
# либо без установки, из папки проекта:
./multi-exec.sh --help
./multi-search.sh --help
./multi-metrics.sh --help
```

Требуется `bash` (для `--cmd`) и `python3`; внешних зависимостей нет
(плагины — Python-классы, подсказки — `hints.json`). Для `multi-search`
желателен `rg` (иначе используется `grep -rn`). Точный счёт токенов —
опциональный extra `multi-cli[tokens]`.

## Как проверить по коду

```bash
grep -n "__version__\|EXIT_OK\|EXIT_FAIL\|EXIT_ARGS\|CUT_MARKER" multi_cli/__init__.py
grep -n "project.scripts" -A6 pyproject.toml
bash ./multi-exec.sh --help ; echo "rc=$?"
bash ./multi-search.sh --help ; echo "rc=$?"
bash ./multi-metrics.sh --help ; echo "rc=$?"
```

## 8. Реализация и отклонения от исходного WBS

- Плагины — **Python-классы** (`plugins/<domain>/<name>/plugin.py`) поверх
  общего движка (ред. 2.5: YAML-манифесты удалены).
- Движок: `plugins/_engine.py`; токенизация — `_dispatch.py`; базовый класс,
  реестр и матч — `_pyplugin.py`; документ и строковые операции — `_doc.py`;
  pre-rewrite — `_pre.py`; generic — `_generic.py`; critical — `_critical.py`;
  lockfile — `_git.py`; dedup — `_dedup.py`; metrics — `_metrics.py`.
- Пакетные данные (`hints.json`) включены в `package-data`
  (`pyproject.toml`); YAML-файлов нет.
