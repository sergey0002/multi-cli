# 11. Форматы данных и контракты

Сводка структур, которыми обмениваются модули. Поля соответствуют коду,
формирующему их; для каждого блока указан источник.

## 1. Row команды (`exec._run_cmd_locked`, `exec.py:417-600`)

```json
{
  "id": "lint2",
  "cmd": "php -l lib/Bar.php",
  "cmd_executed": "php -l lib/Bar.php",
  "status": "error",
  "exit": 255,
  "ms": 8,
  "stdout": {"path": "/abs/.../lint2.stdout", "bytes": 0, "lines": 0, "sha256": "..."},
  "stderr": {"path": "/abs/.../lint2.stderr", "bytes": 187, "lines": 3, "sha256": "...", "tail": "..."},
  "timeout": false,
  "processing": {
    "plugin": "generic",
    "applied": ["ansi_strip"],
    "defaults_used": false,
    "ratio": 1.0,
    "state": "applied"
  },
  "errors": {"count": 1, "file": "/abs/.../lint2.errors"},
  "view": {"path": "...", "bytes": 42, "lines": 2, "sha256": "...",
           "based_on": "<stdout sha256>", "plugin": "generic",
           "format": "lines", "applied": ["ansi_strip"]},
  "hint": "captured stderr: ...",
  "groups": {"path": "...", "bytes": 120, "lines": 4, "sha256": "..."}
}
```

Поля:

- `status` ∈ `ok|error|timeout|skipped`; `exit` — код процесса (124 при таймауте,
  `null` при `skipped`);
- `stdout`/`stderr` — `{path, bytes, lines, sha256}`; `tail` при ошибке/успехе по
  конфигу; `path` может быть `null` при dedup;
- `cmd_executed` — фактически исполненная команда (после rewrite);
- `processing`: `plugin` (может быть `a->b` при chain), `applied[]` (список
  стадий/решений), `defaults_used`, `ratio` (view/raw), `state`
  (`applied`, `passthrough_inline`, `skipped_not_smaller`, `skipped_protected`,
  `skipped_duplicate`, `skipped_mtime`, `skipped_nul_stdout`,
  `skipped_requirement`, `skipped_no_answer`, `empty_error`,
  `binary_metadata`, `raw_bypass`, `failed_fail_open`, `original_only`),
  `verdict`/`counts` (ответ билдера, 6.20; в т.ч. в dedup-строке),
  `caption` (метаданные плагина, 6.35; только в полном row);
- `skipped_by` (список блокирующих id либо `--stop-on-error`) и
  `skipped_reason` (`requirement` | `stop_on_error`) — при `status=skipped`
  (позиция не запускалась: `--require`/`--stop-on-error`);
- `expect_failed` — `[{kind: text|regex, expr}]` при провале
  `--expect`/`--expect-re`; `status` становится `error`, `exit` не меняется;
- `output_incomplete` + `output_incomplete_reason` — неполный захват при таймауте;
- `filter_expr`/`attrs` — при `--filter`/`--since/--until/--attr`;
- `applied[]` — стадии и решения: `ansi_strip`, `noise_filter`, `json_compact`,
  `min_input_length`, `lockfile_summary`, `treegroup`/`treegroup_capped`/
  `treegroup_disabled:<reason>`, `unwrap:<wrapper>` (развёрнутые `cd`/`env`/
  `VAR=value`/`timeout`/`nohup`/`exec`/`nice`/`shell`), `on_empty[:policy]`,
  `filter`, `preview`, `safe_list`, `stderr_diagnostics`, `errors_inline_cap`,
  `critical_recovery`, `errors_section[_skipped]`, `ratio_gate`,
  `answer_kept_digest`, `answer_byte_gate`/`plugin_byte_gate`,
  `refuse:<reason>`, `attr:KEY`, `protected`, `lossless`, `nul_stdout_passthrough`,
  `preserve_status_format`, `filter_fallback`, `fail_open`;
- `errors` — `{count, file}` (sidecar с критическими строками);
- `view` — см. §2; `groups` — индекс узлов treegroup (см. §2.1);
  `source_error`, `filter_error`, `sidecar_error`, `content_hash` —
  диагностические/интеграционные поля.

### 1.0 Compact-проекция вывода «signal-only» (`rowview.py`, `row.schema=3`)

Описанный выше row — **внутренний** формат (полный). В stdout `multi-exec` и в
сводку post-хука по умолчанию уходит проекция (`row.compact=true`): публикуется
только то, что отличается от нуля/дефолта и меняет действие модели.

Скрыто: `stdout/stderr/read/binary/view.sha256`, `view.based_on/plugin/format/applied`,
`content_hash`, `_explicit_view`, `processing.{plugin,applied,ratio,defaults_used,caption}`,
`processing.state` при `applied`/`skipped_not_smaller`, эхо запроса (`filter_expr`,
`attrs`, `filter.expr`, `file`, `offset`, `limit`, `symbols.offset/limit`),
`_meta.plugins`, `_meta.schema`, `ms` быстрых команд (< `row.ms_threshold_ms`),
пустые каналы (`bytes: 0` без `dup_of`/`tail`),
int-счётчики `lines`, `bytes` рядом с `text`, `timeout: false`, `exit: 0` при
`status: ok`, совпадающий `cmd_executed`, `errors` при `count == 0`, `hint` строки
при `status: ok` (кроме дублей), пустой `processing`, пустые `*_text`/`preview`,
нулевые `_meta.failed/timeout/raw_tokens`, `truncated: false`, `_meta.hint` при
успехе.

Остаётся: `id`, `cmd`, `status`, ненулевой `exit`, `timeout: true`, `ms`
медленных команд (`≥ row.ms_threshold_ms`), несовпадающий `cmd_executed`, каналы `{path|text}` (+`dup_of`, range-`lines`, `tail`),
не-дефолтный `processing.state`, `errors` при `count > 0`, `filter.{matched,total}`,
`total_lines`/`eof`/`symbols`, `groups`, диагностические поля (`source_error`,
`filter_error`, `sidecar_error`, `output_incomplete`, `skipped_by`, `skipped_reason`,
`expect_failed`), `_meta.total` и ненулевые счётчики.

Пути — относительные от CWD (вне CWD — абсолютные), префикс CWD вырезается из
`hint`. Каналы ≤ `row.inline_max_tokens` (50 токенов) публикуются как `{"text"}` (spill
пишется; guard: NUL, не-UTF-8, секреты, `skipped_protected`, `source_error`;
не применяется при `--detail != meta`); `view` инлайнится, если отличается от
инлайненного канала, иначе опускается; у дубля остаётся только `dup_of`
(+range-`lines`).

Метрики (`_meta.plugins`, `--gain`, `raw_tokens`) считаются по полным rows до
проекции; `--gain` дополняется `baseline_tokens`/`emitted_tokens`/`net_saved`
(в батче `emitted_tokens` включает `_meta`). Полный формат — `--row full`, env
`MULTI_CLI_ROW=full` или `row.compact=false`; пути и структурные правила —
`row.drop`/`row.keep`/`row.*` (см. [02-cli-config.md](02-cli-config.md) §2.2.1).
Замер: `python3 scripts/audit_context.py [--full]`.

### 1.1 Row чтения (`exec._run_read_locked`)

Дополнительно: `file`, `offset`, `limit`, `total_lines`, `read` (как канал),
`eof`, `content_hash` (при полном файле), `skipped:"mtime"`; для бинаря —
`binary` и `content_hash` без текста; для символов — `symbols:meta`.

### 1.2 Row дубля (`exec.py:496-530`, `734-761`)

- stdout-дубль: `stdout = {"dup_of": "<id>", "sha256", "bytes", "path": null}`,
  `processing.state="skipped_duplicate"` (+ `verdict`/`counts` источника, если
  ответ был построен, — решение доступно из row без чтения view),
  `hint` «same output as id=...».
- read range-ref: `read = {"dup_of","sha256","lines":[from,to],"path":null,"bytes"}`,
  `hint` «already read as id=... lines A-B».
- ref-снапшот сохраняется в `<id>.ref` (`{version:2,id,channel,sha256,view_sha256}`).

## 2. View-файл (`_engine._write_view`, `_engine.py:153`; `_process_read`, `exec.py`)

`view` в row:

```json
{"path": "...", "bytes": 42, "lines": 2, "sha256": "...",
 "based_on": "<sha256 источника>", "plugin": "git/status",
 "format": "lines|json", "applied": ["..."]}
```

- `based_on` — hash источника (stdout/read), по которому построен view;
- `format` — `lines` (по умолчанию) или `json` (атрибут класса `view_format`), с откатом в `lines`
  при фильтре/невалидном JSON;
- содержимое view пишется в `<id>.view`.

### 2.1 `groups` (treegroup)
`<id>.groups` — JSONL, по узлу на строку:
`{i, depth, label, path, count, tail, range:[start,end], source:{channel,
sha256}}`; `range` — байтовые смещения в исходном spill. Раскрытие:
`multi-exec --expand ID --group N` (проверяет hash и границы).

## 3. `_meta` батча `multi-exec` (`exec.py:1583-1615`)

```json
{"total": 3, "failed": 1, "timeout": 0, "ms": 120,
 "hint": "partial ...", "plugins": {"git/status": {"count": 1, "tokens_est": 10, "tokens_saved": 7}},
 "truncated": false}
```

- `--raw` → `raw_bypass:true`, `raw_tokens`;
- `skipped` — число позиций со `status=skipped` (публикуется только при >0);
  `skipped` входит в `failed` (не-`ok` → rc 1);
- `--gain` → `gain:{raw_tokens,view_tokens,saved,pct,[usd],baseline_tokens,emitted_tokens,net_saved}`;
- при compact-проекции `plugins` и `schema` скрыты, `failed/timeout/ms/raw_tokens`
  — только при ненулевых значениях, `truncated` — только при `true`, `hint` —
  только при провалах; полный режим публикует `schema` (версия контракта);
- метрики: `cli-results/_metrics/YYYY-MM-DD.jsonl` (append-only, 0600, без
  содержимого вывода; удержание `metrics.keep_days`, отдельно от spill).
  Схема v2, общие поля всех записей: `kind`, `v`, `ts`, `batch_id`, `session`,
  `session_key`, `agent`, `agent_pid`, `machine_prefix`.
  - `kind=row` — позиция exec (cmd/read/dedup-ref/--raw): `source`, `plugin`,
    `state`, `status`, `exit`, `ms`, `bytes{stdout,stderr,read,binary,view,errors_lines}`,
    `dup_of`, `view_based_on`, legacy `tokens_est`/`tokens_saved`;
  - `kind=expand|symbols` — `id`, `channel`, `view`, `bytes_emitted` (фактически
    записанные байты);
  - `kind=emit` — `id`, `tokens_baseline`, `tokens_emitted`, `net_saved`;
  - `kind=batch` — `rows`, `rows_by_source`, `rows_by_state`, `bytes_baseline`,
    `bytes_emitted_rows`, `bytes_emitted` (фактическая публикация),
    `meta_bytes`, `output_truncated`, `tokens_*`, `net_saved`;
  - `kind=search` — `mode`, `root`, `patterns`, `files`, `matches_total`,
    `matches_shown`, `truncated`, `filter`, `baseline_kind`
    (`reconstructed_grep`), `bytes_baseline`, `bytes_emitted`,
    `matches_file_bytes`, `overflow_file_bytes`, `rc`;
  - `kind=hook` — `event` (pre|post), `plugin`, `state`, `status`, `exit`,
    `view`, `deny_reason`, `bytes_baseline`, `bytes_emitted`;
  - `kind=bench` — `mode` (tasks|ab), `tasks`, `runs`, `trials`, `passed`,
    `tool_calls`, `tokens_raw`, `tokens_used`, `bytes_baseline`, `bytes_emitted`.
  Записи пишутся после публикации вывода; `tokens_cached` в отчёте — это
  spill-дедуп (`dup_of`), а не кэш промптов модели. Легаси-путь
  `<day>/_metrics.jsonl` читается, но больше не пишется;
- бюджет (`max_output_tokens`) → вывод через `emit_budget_jsonl` с
  `truncated/total/omitted` при усечении.

## 4. `_meta` поиска (`search.py`)

Зависит от режима:

- дерево: `{patterns, files, dirs, total, rank, tree, matches_file, hint,
  [overflow_file], [filter], [scores]}`;
- flat: `{patterns, files, shown, total, skipped, rank, matches_file, hint,
  [filter], [filter_truncated], [truncated], [scores]}`;
- count: `{mode:"count", patterns, files, total, shown, rank:"none", truncated,
  hint, [results_file], [filter]}`;
- files-only: `{mode:"files-with-matches", patterns, files, total, shown,
  truncated, rank:"none", hint, [results_file], [filter]}`;
- нет совпадений: `{patterns, files:0, shown:0, total:0, rank, hint}`.

`tree.dirs[<dir>] = {count, files_total, files:{<file>:{count,[best_score]}},
[files_overflow]}`; корень `tree = {total, dirs}` (`_build_tree`, `search.py:634`).

Файлы совпадений (`matches_file`/`overflow_file`/`results_file`) —
`{path, bytes, lines, sha256}`.

## 5. Errors-sidecar (`_engine._errors_sidecar`, `_engine.py:172`)

- Файл `<id>.errors`: по строке на уникальную критическую строку; повторы —
  `<line> ×N`.
- row `errors = {count, file}`; `count` — число уникальных строк.
- Inline-секция view: `SUMMARY: N error line(s)`, первые `errors.max_inline`
  (10) строк, «ещё K → file», и hint на `multi-search --results "error"
  --root <spill> --include "*.errors"`.
- Для `test/*, lint/*, build/*, pkg/*` sidecar пишется всегда (пустой, если нет
  ошибок).
- Для `search/*` (и treegroup-строк через `force_all_critical`) действует
  `preserve_matches`: sidecar хранит **все** critical-строки оригинала, даже при
  успешном прогоне, потому что counts-first view их не публикует. Inline-секция
  `SUMMARY` в view не добавляется (совпадения — не ошибки); вместо неё в `hint`
  пишется `critical match lines: <path>`.
- Sidecar пишется на всех путях обработки, включая явный отказ
  (`skipped_plugin_input`) и fail-open (включая read); read/NUL/min-input
  сохраняют sidecar без дублирования секции в view.

## 6. Контракт плагина (`_pyplugin.Plugin`, `_doc.OutputDoc`)

Плагин — класс в `multi_cli/plugins/<domain>/<name>/plugin.py`. Метаданные —
атрибуты класса; обработка — `transform(doc) -> doc`.

| Атрибут | Значение |
|---------|----------|
| `name` | уникальное имя плагина (str, обязательно) |
| `argv_prefix` | кортеж токенов-префиксов; `*` — любой токен (обязательно) |
| `inject` | `{args:[...], skip_if_present:str\|[str]}` — pre-rewrite |
| `defaults` | `{args:[...], skip_if_present:[str]}` — pre-rewrite |
| `env` | `{KEY: VALUE}` (префикс команды) |
| `on_empty` | политика 6.34: строка-сообщение (легаси) или `{policy, message}` |
| `original` | `never\|always\|on_error\|only` или `{policy, min_raw_tokens}` (6.28); порог — по `tokens.count`; `only` даёт `original_only` без view |
| `caption` | ASCII English ≤ 80 символов; публикуется в полном row (`processing.caption`), скрыт в compact |
| `always_view` | bool — публиковать view даже без выигрыша |
| `preview` | bool — разрешать preview (по умолчанию разрешён) |
| `attributes` | `{key: описание}` — объявленные атрибуты (`--attr`) |
| `redacts_secrets` | bool — плагин сам редактирует секреты (движок не включает protected) |
| `handles_failure` | bool — не применять critical recovery |
| `streams` | `stdout\|stderr\|both` — какой поток анализирует плагин |
| `exclude_argv` | токены, исключающие матч (например `--porcelain`) |
| `view_format` | `lines`\|`json`\|`answer`\|`tree` |
| `children` | кортеж `{name, when, plugin, default}` — вложенные плагины (§2.10.1) |
| `hint`, `hint_ok` | текстовые подсказки (failure / success) |
| `answers` | slug вопроса из 6.18 (`verdict_failures`, `change_set`, `history`, `ref_list`, `push_result`, `commit_result`, `inventory`, `http_result`, `script_result`; `locations` — deprecated/internal-only); ответ строит движок (`_answers.py`) по `raw_text`/`stderr_text`; лимиты — `answer.max_items`/`max_lines`, порог `where` — `answer.where_max_bytes` |
| `on_empty` | `ok\|warn\|error\|original` или `{policy: message, message: ...}` — политика пустого вывода (6.34): `ok` — `skipped_not_smaller` без view; `warn` — пустой view; `original` — `row.original` + `original_only` без view; `error` — `empty_error`/`verdict: failed`; `message` — синтетическая строка |
| `tests` | `[{name, input, expected, exit?, stderr?, cmd?}]` — golden |
| `preview_min_lines/preview_head/preview_tail` | переопределяют preview |
| `min_input_length`, `ratio_gate`, `recover_critical_lines` | переопределяют пороги |
| `noise_lines`, `json_compact`, `ansi` | переопределяют generic-стадии |

### 6.1 Строковые операции `OutputDoc` (`_doc.py`)

`keep_lines`, `remove_lines`, `strip_lines`, `from_marker`, `cut_from_marker`,
`truncate_lines`, `dedup_lines` (`×N`), `aggregate_lines` (`name=regex`),
`group_by_lines` (группы + счётчик), `extract_lines`, `replace_lines`
(`(from, to)`), `head_tail`, `truncate_bytes`.

## 7. Конфиг (`config.DEFAULT_CONFIG`)

См. полную таблицу в [02-cli-config.md](02-cli-config.md#22-default_config-configpy13).
Ключевые группы: вывод (`tail_*`, `truncate_line`, `max_output`,
`max_output_tokens`), таймаут/параллельность (`timeout`, `parallel_workers`),
движок (`ratio_gate`, `preview_*`, `stderr_floor`, `recover_critical_lines`,
`min_input_length`, `lossless`, `ansi`, `json_compact`, `noise_lines`),
`plugins`, `economics.tiers`, `errors.max_inline`,
`answer.{max_items,max_lines,where_max_bytes}`, `dedup.*`.

## 8. Хуки — сводка PostToolUse (`hooks.post`)

```json
{"hook":"multi-cli","id":"hook-...","cmd":"...","status":"ok","exit":0,
 "plugin":"git/status","applied":["..."],"view":"...","errors":{...},"hint":"..."}
```

## 9. Коды возврата

См. [01-architecture.md](01-architecture.md#6-коды-возврата-общие).

## Как проверить по коду

```bash
# реальный row и _meta
bash ./multi-exec.sh --cmd 'id=x :: echo hi' | python3 -c "import sys,json;[print(json.loads(l)) for l in sys.stdin]"
# _meta поиска
bash ./multi-search.sh --root multi_cli --include '*.py' --pattern 'def ' | tail -1
grep -n "row = {" multi_cli/exec.py | head
grep -n "def _write_view\|def _errors_sidecar" multi_cli/plugins/_engine.py
grep -n "class Plugin" -A5 multi_cli/plugins/_pyplugin.py
```