# 02. CLI-парсер, конфигурация, подсказки, журнал ошибок

Домен охватывает общий слой, используемый `exec` и `search`: разбор argv,
JSON-Lines writer, загрузку конфига, текстовые подсказки и журнал ошибок.

## 1. `cli.py` — парсер аргументов и вывод

### 1.1 `parse_argv(argv, spec)` (`cli.py:9`)

- `spec` — словарь `{ "--flag": {"type": str|int|"flag", "multi": bool, "default": ...} }`.
- Инициализация значений: `type=="flag"` → `False`; `multi` → `[]`; иначе `default`.
- `--` переключает в позиционные аргументы (всё после — positional).
- `-h`/`--help` → возвращает `(values, ["__help__"])`.
- Флаг со значением без аргумента → `ValueError("missing value for FLAG")`.
- `type=="int"` и нечисловое значение → `ValueError("bad int for FLAG: VALUE")`.
- Неизвестный флаг, начинающийся с `-` и длиннее 1 символа →
  `ValueError("unknown flag: FLAG")`.
- Возвращает `(values, positional)`.

### 1.2 `emit_jsonl(rows, meta, max_output)` (`cli.py:84`)

- Сериализует строки `rows` в JSON (`ensure_ascii=False`), пока суммарная длина
  не превысит `max_output`; при превышении — `meta["truncated"]=True`.
- Последняя строка — `{"_meta": meta}`; `meta.setdefault("hint","")`.
- Возвращает: `EXIT_ARGS` (2), если `rows` пуст и в meta нет `tree` и `output`;
  иначе `EXIT_FAIL` (1), если `meta["failed"]`, иначе `EXIT_OK` (0).
- Вспомогательная `_jsonl_prefix(rows, max_output)` (`cli.py:69`) — префикс строк,
  укладывающийся в бюджет, и флаг усечения.

### 1.3 `emit_budget_jsonl(rows, meta, max_bytes)` (`cli.py:151`)

Жёсткий байтовый cap для токен-бюджета (`max_output_tokens` в `exec`):

- Сериализует `ensure_ascii=True`, компактные разделители.
- Если всё помещается — выводит все строки + `_meta`.
- Иначе: резервирует место под `_meta`, добавляет целые head/tail строки
  (атомарность строки сохраняется), при нехватке места — компактную строку
  `{id,status,exit}` и head/tail-превью текстового канала с маркером
  `… [omitted ~N tokens]`.
- `_meta` при усечении содержит `truncated`, `total`, `omitted`.
- Возвращает `EXIT_FAIL`, если `meta["failed"]`, иначе `EXIT_OK`.

### 1.4 `fail(msg, hint="", code=EXIT_ARGS, tool="")` (`cli.py:106`)

- Печатает в stdout JSON `{"error": msg, "hint": hint}` и в stderr строки
  `error: msg` и (если есть) `hint: hint`.
- Если задан `tool` — пишет запись в `errlog` (best-effort, ошибка журнала не
  ломает вывод).
- Возвращает `code` (по умолчанию `EXIT_ARGS`).

### 1.5 `truncate(text, limit)` и `tail_lines(text, n, line_trunc)`

- `truncate` (`cli.py:129`): если `len(text) <= limit` — без изменений; иначе
  `text[:limit-len(CUT_MARKER)] + CUT_MARKER`. `CUT_MARKER = "...[cut]"`.
  Ограничение по числу символов (не байт).
- `tail_lines` (`cli.py:139`): последние `n` строк, каждая обрезана `truncate` до
  `line_trunc`; сохраняет завершающий перевод строки, если он был.

## 2. `config.py` — конфигурация

### 2.1 Приоритет источников (`config.py:3-7`, `_candidate_paths`)

1. `MULTI_CLI_CONFIG` — путь к файлу.
2. `./multi-cli.json` в текущем каталоге.
3. `$XDG_CONFIG_HOME/multi-cli/config.json` или `~/.config/multi-cli/config.json`.
4. Встроенные `DEFAULT_CONFIG`.

Берётся первый существующий и валидный (dict) файл; он `dict.update` поверх
дефолтов (не рекурсивно). Затем строковые значения, которые можно привести к
`int`, приводятся к `int` (`config.py:77-82`).

### 2.2 `DEFAULT_CONFIG` (`config.py:13`)

| Ключ | Значение | Назначение |
|------|----------|-----------|
| `tail_lines_error` | 5 | строк stderr в `tail` при ошибке |
| `tail_lines_ok` | 0 | строк stdout в `tail` при успехе (0 — не показывать) |
| `keep_days` | 1 | сколько дней хранить spill |
| `truncate_line` | 300 | обрезка строки в tail |
| `timeout` | 60 | таймаут на команду, сек |
| `max_output` | 500000 | бюджет inline JSON (байты) |
| `max_files_per_dir` | 10 | файлов на каталог в дереве поиска |
| `parallel_workers` | 8 | потоков в `--mode parallel` |
| `ratio_gate` | 0.9 | не публиковать view, если экономия <10% |
| `preview_min_lines` | 200 | порог строк для preview |
| `preview_head` | 100 | строк head в preview |
| `preview_tail` | 50 | строк tail в preview |
| `stderr_floor` | 0.2 | ≥20% cap объединённого превью под stderr |
| `recover_critical_lines` | 20 | cap recovery критических строк |
| `min_input_length` | 0 | 0 — выключено |
| `lossless` | False | отключить lossy-стадии |
| `ansi` | True | удалять ANSI-коды |
| `json_compact` | True | компактизация JSON |
| `noise_lines` | 3 regex | строки-шум (`npm WARN`, `added N packages`, пустая) |
| `plugins` | `{}` | per-plugin overrides |
| `economics` | `{"tiers": {}}` | ставки $ для `--gain` |
| `errors` | `{"max_inline": 10}` | сколько ошибок inline в sidecar-секции |
| `dedup` | `{"enabled": True, "range_refs": True, "ttl_hours": 0.5}` | дедуп |
| `max_output_tokens` | 0 | 0 — выключено; иначе cap = tokens*4 байт |
| `treegroup` | `{max_levels:4,max_nodes:20,max_lines:3,max_pattern_len:512}` | параметры механизма `treegroup` (`multi_cli/plugins/_treegroup.py`); уровни задаются манифестом (`treegroup.levels`) или `--attr treegroup.N` |
| `row` | `{compact: True, drop: [...], keep: []}` | проекция row/_meta на выходе (`multi_cli/rowview.py`): служебные поля скрываются; `compact: False` — полный row |

Поставляемый `multi-cli.json` содержит подмножество (8 ключей), остальные берутся
из дефолтов. Всего `DEFAULT_CONFIG` — 26 ключей.

### 2.2.1 `row` — проекция вывода (`rowview.py`)

- `compact` (дефолт `True`) — скрывать служебные поля; `False` — публиковать row
  без изменений (как раньше).
- `drop` — список точечных путей; `*` — любой ключ, суффикс `@value` — «только
  при этом значении». Дефолтный набор: `stdout/stderr/read/binary/view.sha256`,
  `view.based_on`, `view.plugin`, `view.format`, `view.applied`, `content_hash`,
  `_explicit_view`, `processing.ratio`, `processing.defaults_used`,
  `processing.state@skipped_not_smaller`, `_meta.plugins.*.tokens_est`,
  `_meta.plugins.*.tokens_saved`.
- `keep` — пути, которые нужно вернуть despite `drop`.
- Переопределение на вызов: флаг `--row compact|full` (`_row` в cfg) и env
  `MULTI_CLI_ROW`; приоритет — флаг, затем env, затем конфиг.
- Проекция применяется только на emit-слое (`exec.main`, `hooks.post`): внутренний
  row, spill, `<id>.ref`, дедуп, `--expand`, `bench`/`bench_ab` и integrity-сверки
  продолжают работать с полными данными. Входной row не мутируется.
- Некорректный `row` (не объект, `compact` не bool, `drop`/`keep` не массив
  непустых строк) → rc 2 до запуска позиций.

### 2.3 `load_config(force)` и `load_settings(force)`

- `load_config` (`config.py:60`) кеширует результат в `_CONFIG_CACHE`;
  `force=True` перечитывает.
- `deep_merge(base, over)` (`config.py:94`) рекурсивно сливает dict-в-dict.
- `load_settings` (`config.py:105`) дополнительно «разворачивает» секцию
  `plugins`: для каждого `cfg["plugins"][name]` создаёт отдельный ключ `name` с
  deep-merge дефолтов и overrides. Движок (`_engine._settings`) повторяет deep-merge
  на уровне плагина.
- `reset_cache()` (`config.py:88`) сбрасывает кеш (используется в тестах).

## 3. `hints.py` — подсказки для агентов

- Источники (`_candidate_paths`, `hints.py:21`): `MULTI_CLI_HINTS` → `./hints.yml`
  → встроенный `multi_cli/hints.yml`. Кешируется (`load_hints`).
- Без PyYAML — `builtin_snapshot.load` (SHA-проверка).
- `format_args(section)` — строка из `hints[section].args` вида `k — v; ...`.
- `hint(section, key, **kw)` — шаблон из секции с подстановкой `{args}` и kw.
- `error_hint(section, key, **kw)` — шаблон из `hints[section].errors[key]`.
- `info_hint(key, **kw)` — шаблон из секции `info`.
- При отсутствии шаблона возвращается `""`; ошибки форматирования не падают
  (возвращается исходный шаблон).

Секции `hints.yml`: `exec` (args, hint_*, errors), `search` (args, hint_*, errors),
`info` (`view_file`).

## 4. `errlog.py` — журнал ошибок обёртки

- Путь (`_log_path`, `errlog.py:15`): `MULTI_CLI_ERROR_LOG` → иначе
  `<MULTI_CLI_RESULTS|./cli-results>/errors.log`.
- `log(tool, kind, message, **fields)` пишет JSON-Lines через
  `store.append_private` (0600, без следования symlink, ограниченный flock).
- Запись: `{ts (UTC ISO), tool, kind, message, ...fields}`.
- Ошибки записи молча игнорируются (`except OSError: pass`).
- Журнал переживает `cleanup` датированных каталогов (лежит в корне `cli-results/`).

## Как проверить по коду

```bash
PYTHONPATH=$PWD python3 - <<'PY'
from multi_cli import cli, config, hints, errlog
print(cli.parse_argv(['--x','1','pos'], {'--x':{'type':'int','default':0}}))
print(config.DEFAULT_CONFIG.keys())
print(len(config.DEFAULT_CONFIG), 'default keys')
print(hints.hint('exec','hint_success', ok=1, total=1)[:20])
PY
grep -n "def parse_argv\|def emit_jsonl\|def emit_budget_jsonl\|def fail\|def truncate\|def tail_lines" multi_cli/cli.py
grep -n "DEFAULT_CONFIG\|def load_config\|def load_settings\|def deep_merge" multi_cli/config.py
```