# 02. CLI-парсер, конфигурация, подсказки, журнал ошибок

Домен охватывает общий слой, используемый `exec` и `search`: разбор argv,
JSON-Lines writer, загрузку конфига, текстовые подсказки и журнал ошибок.

## 1. `cli.py` — парсер аргументов и вывод

### 1.1 `parse_argv(argv, spec)` (`cli.py:10`)

- `spec` — словарь `{ "--flag": {"type": str|int|"flag", "multi": bool, "default": ...} }`.
- Инициализация значений: `type=="flag"` → `False`; `multi` → `[]`; иначе `default`.
- `--` переключает в позиционные аргументы (всё после — positional).
- `-h`/`--help` → возвращает `(values, ["__help__"])`.
- Флаг со значением без аргумента → `ValueError("missing value for FLAG")`.
- `type=="int"` и нечисловое значение → `ValueError("bad int for FLAG: VALUE")`.
- Неизвестный флаг, начинающийся с `-` и длиннее 1 символа →
  `ValueError("unknown flag: FLAG")`.
- Возвращает `(values, positional)`.

### 1.2 `emit_jsonl(rows, meta, max_output, keep_defaults=True)` (`cli.py:85`)

- Сериализует строки `rows` в JSON (`ensure_ascii=False`), пока суммарная длина
  не превысит `max_output`; при превышении — `meta["truncated"]=True`.
- Последняя строка — `{"_meta": meta}` (терминатор батча, публикуется всегда).
- `keep_defaults=True` — `meta.setdefault("hint","")` и `truncated` остаётся
  даже при `false`; `keep_defaults=False` (compact-режим `exec`) не публикует
  пустой `hint` и `truncated: false`.
- Возвращает: `EXIT_ARGS` (2), если `rows` пуст и в meta нет `tree` и `output`;
  иначе `EXIT_FAIL` (1), если `meta["failed"]`, иначе `EXIT_OK` (0).
- Вспомогательная `_jsonl_prefix(rows, max_output)` (`cli.py:70`) — префикс строк,
  укладывающийся в бюджет, и флаг усечения.

### 1.3 `emit_budget_jsonl(rows, meta, max_bytes, keep_defaults=True, stats=None, max_tokens=0)` (`cli.py:171`)

Жёсткий байтовый cap + **точный токен-бюджет** (`max_output_tokens` в `exec`,
план 19 T5): `max_tokens` считается по реальному счёту токенов (tiktoken), а не
`bytes // 4`; `0` — выключен.

- Сериализует `ensure_ascii=True`, компактные разделители.
- Если всё помещается — выводит все строки + `_meta`.
- Иначе: резервирует место под `_meta`, добавляет целые head/tail строки
  (атомарность строки сохраняется), при нехватке места — компактную строку
  `{id,status,exit}` и head/tail-превью текстового канала с маркером
  `… [omitted ~N tokens]`.
- `_meta` при усечении содержит `truncated`, `total`, `omitted`.
- `keep_defaults=False` не публикует `truncated: false` и пустой `hint`.
- Возвращает `EXIT_FAIL`, если `meta["failed"]`, иначе `EXIT_OK`.

### 1.4 `fail(msg, hint="", code=EXIT_ARGS, tool="")` (`cli.py:122`)

- Печатает в stdout JSON `{"error": msg, "hint": hint}` и в stderr строки
  `error: msg` и (если есть) `hint: hint`.
- Если задан `tool` — пишет запись в `errlog` (best-effort, ошибка журнала не
  ломает вывод).
- Возвращает `code` (по умолчанию `EXIT_ARGS`).

### 1.5 `truncate(text, limit)` и `tail_lines(text, n, line_trunc)`

- `truncate` (`cli.py:145`): если `len(text) <= limit` — без изменений; иначе
  `text[:limit-len(CUT_MARKER)] + CUT_MARKER`. `CUT_MARKER = "...[cut]"`.
  Ограничение по числу символов (не байт).
- `tail_lines` (`cli.py:155`): последние `n` строк, каждая обрезана до
  `line_trunc` **токенов** (план 19; `0` — не резать); сохраняет завершающий
  перевод строки, если он был.

## 2. `config.py` — конфигурация

### 2.1 Приоритет источников (`config.py:3-7`, `_candidate_paths`)

1. `MULTI_CLI_CONFIG` — путь к файлу.
2. `./multi-cli.json` в текущем каталоге.
3. `$XDG_CONFIG_HOME/multi-cli/config.json` или `~/.config/multi-cli/config.json`.
4. Встроенные `DEFAULT_CONFIG`.

Берётся первый существующий и валидный (dict) файл; он `dict.update` поверх
дефолтов (не рекурсивно). Затем строковые значения, которые можно привести к
`int`, приводятся к `int` (`config.py:179-190`); для устаревших `truncate_line` /
`min_input_length` нечисловая строка превращается в `null` (ключ не задан).

Приоритет токеновых ключей (план 19, `config.token_limit`): `truncate_line_tokens`
> `truncate_line` (символы, пересчёт `//4`); `min_input_tokens` > `min_input_length`.
При использовании устаревшего ключа выводится однократный warning в stderr.

### 2.2 `DEFAULT_CONFIG` (`config.py:13`)

| Ключ | Значение | Назначение |
|------|----------|-----------|
| `tail_lines_error` | 5 | строк stderr в `tail` при ошибке |
| `tail_lines_ok` | 0 | строк stdout в `tail` при успехе (0 — не показывать) |
| `tail_lines_threshold` | 3 | хвост при успехе — только если строк больше порога |
| `keep_days` | 1 | сколько дней хранить spill |
| `truncate_line_tokens` | null (→75) | обрезка строки в tail, **токены** (план 19); приоритет над `truncate_line` |
| `truncate_line` | null | **устарел** (план 19): обрезка в символах; пересчитывается в токены (`//4`) |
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
| `min_input_tokens` | null (→0) | минимум входных **токенов** для обработки (план 19); приоритет над `min_input_length` |
| `min_input_length` | null | **устарел** (план 19): минимум в символах; пересчитывается в токены (`//4`) |
| `lossless` | False | отключить lossy-стадии |
| `ansi` | True | удалять ANSI-коды |
| `json_compact` | True | компактизация JSON |
| `noise_lines` | 3 regex | строки-шум (`npm WARN`, `added N packages`, пустая) |
| `plugins` | `{}` | per-plugin overrides |
| `economics` | `{"tiers": {}}` | ставки $ для `--gain` |
| `errors` | `{"max_inline": 10}` | сколько ошибок inline в sidecar-секции |
| `answer` | `{"max_items": 20, "max_lines": 40, "where_max_bytes": 800}` | лимиты `answer`-view (6.19) и порог, с которого `where` публикует пути (6.37) |
| `mcp` | `{"max_tokens": 4000, "max_bytes": 16000}` | MCP-фасад `multi-cli-mcp`: бюджет `exec_batch`/`expand` и окно `expand` (4.21) |
| `dedup` | `{"enabled": True, "range_refs": True, "ttl_hours": 0.5}` | дедуп |
| `metrics` | `{"enabled": True, "keep_days": 30}` | запись метрик в `<root>/_metrics/` и их удержание (не зависит от `keep_days` spill) |
| `max_output_tokens` | 0 | 0 — выключено; иначе cap = tokens*4 байт |
| `treegroup` | `{max_levels:4,max_nodes:20,max_lines:3,max_pattern_len:512}` | параметры механизма `treegroup` (`multi_cli/plugins/_treegroup.py`); уровни задаются атрибутом класса плагина (`treegroup`) или `--attr treegroup.N` |
| `row` | `{compact: True, drop: [...], keep: []}` | проекция row/_meta на выходе (`multi_cli/rowview.py`): служебные поля скрываются; `compact: False` — полный row |
| `raw` | `{plugins: False}` | `--raw` всегда обходит rewrite и дедуп; `raw.plugins=true` возвращает пост-обработку (view, critical/success-строки, errors-sidecar) |
| `info_messages` | False | всегда показывать информационные сообщения (хинты обёртки при успехе + success-диагностика в sidecar) |
| `passthrough` | `{enabled: true, max_bytes: 1500, single_position_only: true, keep_spill: true, ansi: true, safe_list: true}` | 4.20: одиночная короткая команда без digest публикуется inline (`stdout.text`), spill сохраняется; `max_bytes` — порог, `ansi`/`safe_list` — очистка текста, `keep_spill=false` отключает pass-through (иначе `--expand` потерял бы данные) |

Поставляемый `multi-cli.json` содержит подмножество (8 ключей), остальные берутся
из дефолтов. Всего `DEFAULT_CONFIG` — 35 ключей; полнота документации
проверяется скриптом `python scripts/verify_docs.py`. Ключи `truncate_line` и
`min_input_length` — устаревшие (план 19): они работают, но приоритет у
`*_tokens`, при их использовании выводится warning.

### 2.2.1 `row` — проекция вывода «signal-only» (`rowview.py`)

Правило: поле публикуется, только если значение отличается от нуля/дефолта и
меняет действие модели. Эхо запроса агента не публикуется.

- `compact` (дефолт `True`) — проекция включена; `False` — полный row.
- `schema` (дефолт `3`) — версия контракта; публикуется только в полном режиме.
- `drop` — точечные пути; `*` — любой ключ (в т.ч. элемент списка), суффикс
  `@value` — «только при этом значении». Дефолтный набор:
  `stdout/stderr/read/binary/view.sha256`, `view.based_on`, `view.plugin`,
  `view.format`, `view.applied`, `content_hash`, `_explicit_view`,
  `processing.{plugin,applied,ratio,defaults_used,caption}`,
  `processing.state@applied`, `processing.state@skipped_not_smaller`,
  `filter_expr`, `attrs`, `filter.expr`, `file`, `offset`, `limit`,
  `symbols.offset`, `symbols.limit`, `_meta.plugins`, `_meta.schema`.
- `keep` — пути, которые нужно вернуть despite `drop`. **Работает только для
  путевых дропов**; структурные правила отключаются своими флагами.
- Структурные правила (bool-ключи):
  `omit_empty_channels` (канал с `bytes: 0` без `dup_of`/`tail`),
  `timeout_only_when_true`, `exit_only_when_nonzero` (только при `status: ok`),
  `cmd_executed_when_differs`, `ms_threshold_ms` (дефолт 500; `ms` строки и
  `_meta.ms` публикуются только при `≥` порога, `0` — всегда),
  `relative_paths` (пути относительно
  CWD; вне CWD — абсолютные; префикс CWD вырезается из `hint`),
  `keep_line_counts` (int-счётчики `lines`; range-списки дублей сохраняются),
  `dup_channels_minimal` (у дубля только `dup_of` + range-`lines`),
  `errors_only_when_found` (`errors` только при `count > 0`),
  `row_hint_only_on_failure` (дефолт `false` — `hint` строки публикуется и при
  `status=ok`; при `true` остаётся только при `status != ok`, у дублей сохраняется),
  `bytes_with_text` (`bytes` рядом с inline-`text`),
  `success_hint` (дефолт `true` — `_meta.hint` публикуется и при успехе; при
  `false` — только при провалах),
  `meta_only_nonzero` (`_meta.failed/timeout` только при >0),
  `truncated_only_when_true`, `raw_tokens_only_when_nonzero`.
  Дополнительно всегда: пустой `processing` и пустые `*_text`/`preview` не
  публикуются.
- `inline_max_tokens` (дефолт 50, `0` — выключено; план 19) — каналы
  `stdout/stderr/read`, укладывающиеся в **токеновый** бюджет, публикуются как
  `{"text": ...}`; spill пишется. Устаревший `inline_max_bytes` (дефолт 200)
  продолжает работать: пересчитывается в токены (`//4`) с warning, приоритет у
  `inline_max_tokens`. Guard: NUL, не-UTF-8, секреты (`_engine._has_secret`),
  `skipped_protected`, `source_error`, `dup_of`, отсутствующий файл.
  `inline_only_when_detail_meta` (дефолт `True`) отключает inline при
  `--detail != meta`, чтобы не дублировать `*_text`/`preview`.
  `view` инлайнится, если отличается от уже инлайненного канала, иначе
  опускается.
- Переопределение на вызов: флаг `--row compact|full` (`_row` в cfg) и env
  `MULTI_CLI_ROW`; приоритет — флаг, затем env, затем конфиг.
- Проекция применяется только на emit-слое (`exec.main`, `hooks.post`) и строго
  **после** стадий `--detail` и расчёта метрик: внутренний row, spill, `<id>.ref`,
  дедуп, `--expand`, `bench`/`bench_ab` и integrity-сверки работают с полными
  данными. Входной row не мутируется. Ключи `row`, `_row`, `_detail` исключены из
  контекста дедупа (`exec._DEDUP_CFG_EXCLUDE`).
- Некорректный `row` (не объект, не-bool флаги, `drop`/`keep` не массив непустых
  строк, `inline_max_tokens`/`inline_max_bytes`/`ms_threshold_ms` не неотрицательный
  int, `schema` не int) → rc 2 до запуска позиций.
- Emit-метрики (`_metrics.append_emit_metrics(rows, published, meta_bytes, cfg,
  emitted_bytes, output_truncated)`) пишут в `<root>/_metrics/YYYY-MM-DD.jsonl`
  записи `kind=emit` (по строке) и `kind=batch`: `tokens_baseline` (сырые каналы),
  `tokens_emitted` (опубликованный JSON, в батче — включая `_meta`; при
  `emitted_bytes` — фактически записанные байты), `net_saved` (может быть
  отрицательным), `output_truncated`. Вызываются **после** публикации вывода.
  `tokens_saved` в row-записи остаётся метрикой «view против raw».
- Полный набор записей (row/expand/symbols/search/hook/bench) и чтение —
  [07-storage-dedup-metrics.md](07-storage-dedup-metrics.md);
  отчёт — `multi-metrics`.
- Замер: `python3 scripts/audit_context.py [--full]`.

### 2.3 `load_config(force)` и `load_settings(force)`

- `load_config` (`config.py:164`) кеширует результат в `_CONFIG_CACHE`;
  `force=True` перечитывает.
- `deep_merge(base, over)` (`config.py:204`) рекурсивно сливает dict-в-dict.
- `load_settings` (`config.py:215`) дополнительно «разворачивает» секцию
  `plugins`: для каждого `cfg["plugins"][name]` создаёт отдельный ключ `name` с
  deep-merge дефолтов и overrides. Движок (`_engine._settings`) повторяет deep-merge
  на уровне плагина.
- `reset_cache()` (`config.py:198`) сбрасывает кеш (используется в тестах).

## 3. `hints.py` — подсказки для агентов

- Источники (`_candidate_paths`): `MULTI_CLI_HINTS` → `./hints.json`
  → встроенный `multi_cli/hints.json`. Кешируется (`load_hints`).
- `format_args(section)` — строка из `hints[section].args` вида `k — v; ...`.
- `hint(section, key, **kw)` — шаблон из секции с подстановкой `{args}` и kw.
- `error_hint(section, key, **kw)` — шаблон из `hints[section].errors[key]`.
- `info_hint(key, **kw)` — шаблон из секции `info`.
- При отсутствии шаблона возвращается `""`; ошибки форматирования не падают
  (возвращается исходный шаблон).

Секции `hints.json`: `exec` (args, hint_*, errors), `search` (args, hint_*, errors),
`info` (`view_file`).

## 4. `errlog.py` — журнал ошибок обёртки

- Путь (`_log_path`, `errlog.py:15`): `MULTI_CLI_ERROR_LOG` → иначе
  `<MULTI_CLI_RESULTS|./cli-results>/YYYY-MM-DD/errors.log`.
- `log(tool, kind, message, **fields)` пишет JSON-Lines через
  `store.append_private` (0600, без следования symlink, ограниченный flock).
- Запись: `{ts (UTC ISO), tool, kind, message, ...fields}`.
- Ошибки записи молча игнорируются (`except OSError: pass`).
- Журнал лежит в датированном каталоге и удаляется вместе с ним по `keep_days`
  (`cleanup`); явный `MULTI_CLI_ERROR_LOG` не ротируется.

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

### Подключи DEFAULT_CONFIG (проверяется verify_docs.py)

| Ключ | Дефолт |
|---|---|
| `answer.max_items` | `20` |
| `answer.max_lines` | `40` |
| `answer.where_max_bytes` | `800` |
| `dedup.enabled` | `True` |
| `dedup.range_refs` | `True` |
| `dedup.ttl_hours` | `0.5` |
| `economics.tiers` | `{}` |
| `errors.max_inline` | `10` |
| `mcp.max_bytes` | `16000` |
| `mcp.max_tokens` | `4000` |
| `metrics.enabled` | `True` |
| `metrics.keep_days` | `30` |
| `passthrough.ansi` | `True` |
| `passthrough.enabled` | `True` |
| `passthrough.keep_spill` | `True` |
| `passthrough.max_bytes` | `1500` |
| `passthrough.safe_list` | `True` |
| `passthrough.single_position_only` | `True` |
| `raw.plugins` | `False` |
| `row.bytes_with_text` | `False` |
| `row.cmd_executed_when_differs` | `True` |
| `row.compact` | `True` |
| `row.drop` | `['stdout.sha256', 'stderr.sha256', 'read.sha256', 'binary...` |
| `row.dup_channels_minimal` | `True` |
| `row.errors_only_when_found` | `True` |
| `row.exit_only_when_nonzero` | `True` |
| `row.inline_max_tokens` | `50` |
| `row.inline_only_when_detail_meta` | `True` |
| `row.keep` | `[]` |
| `row.keep_line_counts` | `False` |
| `row.meta_only_nonzero` | `True` |
| `row.ms_threshold_ms` | `500` |
| `row.omit_empty_channels` | `True` |
| `row.raw_tokens_only_when_nonzero` | `True` |
| `row.relative_paths` | `True` |
| `row.row_hint_only_on_failure` | `False` |
| `row.schema` | `3` |
| `row.success_hint` | `True` |
| `row.timeout_only_when_true` | `True` |
| `row.truncated_only_when_true` | `True` |
| `treegroup.max_levels` | `4` |
| `treegroup.max_lines` | `3` |
| `treegroup.max_nodes` | `20` |
| `treegroup.max_pattern_len` | `512` |

### Ключи hints.json (проверяется verify_docs.py)

Ключи: `exec.args.--attr`, `exec.args.--bytes`, `exec.args.--cmd`, `exec.args.--detail`, `exec.args.--expand`, `exec.args.--expect`, `exec.args.--expect-re`, `exec.args.--filter`, `exec.args.--gain`, `exec.args.--input`, `exec.args.--mode`, `exec.args.--raw`, `exec.args.--read`, `exec.args.--require`, `exec.args.--since`, `exec.args.--stop-on-error`, `exec.args.--text`, `exec.args.--timeout`, `exec.errors.bad_detail`, `exec.errors.bad_gate`, `exec.errors.bad_input`, `exec.errors.bad_int`, `exec.errors.bad_mode`, `exec.errors.dep_missing`, `exec.errors.duplicate_id`, `exec.errors.empty_batch`, `exec.errors.expand_missing`, `exec.errors.gate_format`, `exec.errors.gate_parallel`, `exec.errors.missing_value`, `exec.errors.parallel_denied`, `exec.errors.unknown_flag`, `exec.hint_all_failed`, `exec.hint_empty`, `exec.hint_partial`, `exec.hint_success`, `exec.hint_timeout`, `info.view_file`, `search.args.--context`, `search.args.--flat`, `search.args.--include`, `search.args.--max-per-file`, `search.args.--max-total`, `search.args.--output`, `search.args.--pattern`, `search.args.--rank`, `search.args.--root`, `search.args.--tokenizer`, `search.args.--top-score`, `search.args.--truncate`, `search.errors.bad_int`, `search.errors.bad_rank`, `search.errors.bad_tokenizer`, `search.errors.missing_pattern`, `search.errors.missing_root`, `search.errors.missing_value`, `search.errors.neither_engine`, `search.errors.repo_root_no_include`, `search.errors.root_not_found`, `search.errors.unknown_flag`, `search.hint_empty`, `search.hint_flat`, `search.hint_tree`, `search.hint_tree_overflow`

