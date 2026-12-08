# 01. Архитектура, установка, точки входа

## 1. Пакет и версия

- Имя пакета: `multi-cli`, версия `3.0.0` (`pyproject.toml`, `multi_cli/__init__.py:5`).
- Python: `requires-python = ">=3.10"`.
- Единственная внешняя зависимость: `PyYAML>=6.0` (используется для манифестов и
  подсказок; при отсутствии PyYAML работает SHA-проверяемый fallback —
  `multi_cli/builtin_snapshot.py`).
- Автор: `CopyTrust` (`pyproject.toml`).

## 2. Консольные точки входа (`pyproject.toml [project.scripts]`)

| Скрипт | Цель | Модуль |
|--------|------|--------|
| `multi-exec` | `multi_cli.exec:main_entry` | `multi_cli/exec.py:1153` |
| `multi-search` | `multi_cli.search:main_entry` | `multi_cli/search.py:1260` |
| `multi-bench` | `multi_cli.bench:main_entry` | `multi_cli/bench.py` |

`main_entry()` каждой точки — `sys.exit(main(sys.argv[1:]))`. Дополнительно модули
запускаются как `python3 -m multi_cli.exec` и т.п. (блок `if __name__ == "__main__"`).

## 3. Обёртки-скрипты в репозитории

Тонкие bash-обёртки для запуска из папки проекта без установки:

- `multi-exec.sh` — `export PYTHONPATH="$SCRIPT_DIR"` и `exec python3 -m multi_cli.exec "$@"`.
- `multi-search.sh` — то же для `python3 -m multi_cli.search`.

Обе используют `set -euo pipefail`.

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
├── hints.yml            # тексты подсказок
├── errlog.py            # журнал ошибок обёртки
├── store.py             # spill-хранилище, локи, снапшоты, cleanup
├── builtin_snapshot.py  # fallback встроенных YAML без PyYAML
├── builtin_data.json    # SHA-снапшот YAML (генерируется скриптом)
├── hooks.py             # opt-in хуки Pre/PostToolUse
├── rowview.py           # проекция row/_meta на emit-слое (signal-only)
└── plugins/
    ├── __init__.py      # публичный API
    ├── _engine.py       # process() и pre_rewrite()
    ├── _dispatch.py     # токенизация и specificity-диспетчер
    ├── _manifest.py     # загрузка YAML, extends, кеш
    ├── _pre.py          # rewrite до subprocess (inject/defaults/env/deny)
    ├── _generic.py      # ansi_strip, noise_filter, json_compact, preview, stderr_floor
    ├── _lineops.py      # DSL обработки строк
    ├── _state.py        # state_machine
    ├── _critical.py     # критические строки, recovery, fact-recall
    ├── _git.py          # сводка lockfile-блоков git diff
    ├── _dedup.py        # дедуп и range-refs
    ├── _metrics.py      # append_metric, aggregate, gain
    └── <domain>/manifests/*.yml   # git, search, read, test, lint, build_ops, pkg, gh, docker
```

`multi_cli/plugins/<domain>/__init__.py` для `git`, `search`, `read`, `test`,
`lint`, `pkg`, `gh`, `docker` — пустые (0 строк); `build_ops/__init__.py` содержит
только docstring. Логика этих плагинов задаётся исключительно YAML-манифестами в
подкаталоге `manifests/`. Пакетные данные описаны в `pyproject.toml`
`[tool.setuptools.package-data]`: `hints.yml`, `builtin_data.json` и
`manifests/*.yml` для всех девяти доменов.

## 5. Поток выполнения `multi-exec` (укрупнённо)

```
main()                                  exec.py:838
 ├─ parse_argv (cli.parse_argv)         → values, positional
 ├─ валидация флагов/конфига            (detail, bytes/text, symbols, timeout, dates, max_output_tokens)
 ├─ load_settings()                     config.py:105
 ├─ _load_items() + _item_order()       порядок --input/--cmd/--read как в CLI
 ├─ предвалидация всех --read           _parse_read(strict=True)
 ├─ проверка parallel-allowlist         _parallel_safe()
 ├─ store.cleanup(keep_days)            удаление старых дней
 ├─ for item: _run_cmd() / _run_read()
 │    _run_cmd → lock id → clear_spills → pre_rewrite
 │             → subprocess(bash -c) → spill stdout/stderr
 │             → [dedup lookup] → plugins.process(row) → [dedup record]
 │    _run_read → lock id → read slice → [mtime filter] → spill read
 │             → [signatures | binary | window] → [range-ref] → plugins.process(row)
 ├─ --detail preview|full               инлайн-превью/полный текст
 ├─ метрики (aggregate/gain/emit)       по полным rows
 ├─ rowview.project_row/project_meta    проекция «signal-only» (--row compact)
 └─ emit_jsonl / emit_budget_jsonl      JSONL + _meta, exit code
```

`multi-search` (`search.py:_main`) парсит grep-совместимые флаги, выбирает rg или
grep-fallback, собирает совпадения, применяет даты/фильтр/лимиты/ранжирование и
печатает дерево / flat / count / files-only.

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
  (`exec.py:1093`, `cli.py:101-103`).
- `multi-search`: `0` — есть совпадения (даже если inline-строки скрыты лимитами);
  `1` — совпадений нет; `2` — ошибка аргументов/backend/нет rg и grep
  (`search.py:44`, `search.py:1018`, `search.py:1035`).
- `multi-bench`: `0` — все задачи прошли; `1` — есть провалы; `2` — ошибка ввода
  (`bench.py:12`).
- Обе CLI при `--help`/`-h` печатают USAGE и возвращают `0`
  (`exec.py:866`, `search.py:762`).

## 7. Установка

```bash
pip install .                     # ставит пакет и скрипты multi-exec/multi-search/multi-bench
# либо без установки, из папки проекта:
./multi-exec.sh --help
./multi-search.sh --help
```

Требуется `bash` (для `--cmd`), `python3`, `PyYAML` (для внешних YAML), а для
`multi-search` желателен `rg` (иначе используется `grep -rn`).

## Как проверить по коду

```bash
grep -n "__version__\|EXIT_OK\|EXIT_FAIL\|EXIT_ARGS\|CUT_MARKER" multi_cli/__init__.py
grep -n "project.scripts" -A6 pyproject.toml
sed -n '1153,1156p' multi_cli/exec.py; sed -n '1260,1263p' multi_cli/search.py
bash ./multi-exec.sh --help ; echo "rc=$?"
bash ./multi-search.sh --help ; echo "rc=$?"
```

## 8. Реализация и отклонения от исходного WBS

- Плагины реализованы **YAML-манифестами** (`plugins/<domain>/manifests/*.yml`)
  поверх общего движка, а не отдельными Python-файлами на команду; доменные
  `__init__.py` пустые. Это сознательное отклонение от раннего WBS.
- Движок: `plugins/_engine.py`; dispatch — `_dispatch.py`; загрузка/extends —
  `_manifest.py`; pre-rewrite — `_pre.py`; generic — `_generic.py`; line-ops —
  `_lineops.py`; state machine — `_state.py`; critical — `_critical.py`;
  lockfile — `_git.py`; dedup — `_dedup.py`; metrics — `_metrics.py`.
- Пакетные данные (`hints.yml`, `builtin_data.json`, `manifests/*.yml`) включены
  в `package-data` (`pyproject.toml`).
