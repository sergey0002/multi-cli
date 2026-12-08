# 05. Движок плагинов: dispatch, pre, post, страховки

Домен: `multi_cli/plugins/` — ядро сжатия вывода. Публичный API — `plugins/__init__.py`.
Жизненный цикл строки команды (`_engine.py:1-10`):

```
pre_rewrite (до subprocess) → subprocess → spill → process (post):
generic → манифест/фильтр → preview → safe-list → recovery/sidecar → ratio-gate → view → metrics
```

## 1. Публичный API (`plugins/__init__.py`)

- `load_manifests(force)`, `find_manifest(name, force)`, `reset_cache()`
- `match_manifest(cmd, manifests)`, `tokenize(cmd)`, `normalize_tokens(tokens)`
- `pre_rewrite(cmd, cfg)`, `process(row, cfg)`

## 2. Диспетчеризация (`_dispatch.py`)

- `tokenize(cmd)` — quote-aware: кавычки и `\` защищают пробелы/`|`; незакрытая
  кавычка просто не закрывается (deny-логика ловит это отдельно).
- `normalize_tokens(tokens)` — у первого токена убирается путь: `/usr/bin/git` →
  `git` (только для матчинга).
- `match_manifest(cmd, manifests)` — совпадение по `match.argv_prefix`; `*` в
  префиксе = любой токен. `specificity = len(prefix)`, точность = число точных
  совпадений; ключ сортировки `score*100 + exact`; при равенстве — меньшее `name`
  (детерминизм). Возвращает `(manifest|None, specificity)`.
- `match_by_name(name, manifests)` — поиск по имени (для `chain`/`extends`).

## 3. Манифесты (`_manifest.py`)

- Источники (`_candidate_dirs`): `MULTI_CLI_PLUGINS` (каталоги через `:`) →
  встроенные `plugins/*/manifests/*.yml` (отсортированы).
- `_load_file`: PyYAML `safe_load`; без PyYAML — `builtin_snapshot.load` (SHA-256
  сверка со `builtin_data.json`). Обязательные поля: `name` (str),
  `match` (dict), `match.argv_prefix` (list). Добавляется `_source`.
- `_resolve_extends`: `extends: <name>` — deep-merge ребёнка поверх родителя
  (унаследованы `defaults/line_ops/inject/env/...`). Неизвестный родитель —
  манифест остаётся как есть.
- `load_manifests`: кеш `_CACHE`; сортировка по `name`; затем `_resolve_extends`.
- `find_manifest`, `reset_cache` — доступ/сброс кеша.

## 4. Фаза pre — rewrite (`_pre.py`)

`rewrite(cmd, manifest)` → `(cmd_executed, applied[])`. Сначала `deny_reason(cmd)`;
при отказе команда не меняется, `applied=["skipped_rewrite:<reason>"]`.

### 4.1 Причины отказа (`DENY_PATTERNS`, `deny_reason`)

- streaming: `tail|less|watch -f`, `--watch`, `journalctl -f`, `docker logs -f`,
  `docker compose up` без `-d`;
- interactive: `vim/nvim/nano/emacs/ssh/python -i`;
- `sudo`; env-префикс (`VAR=...`); `procsub` (`<(`); `multiline` (перевод строки);
- recursion: `multi-exec`/`multi-search`; `Background`: `nohup`, `&` в конце,
  `disown`; `LongRunning`: `watch`; `StateChange`: `cd/export/source/.` в начале;
- shell-операторы `| & ; < > ( ) \` $` → `shell_operator`/`shell_expansion`;
- незакрытая кавычка/escape → `shell_syntax`.

### 4.2 Изменения команды

- `inject.args` (+`skip_if_present`) — добавить аргументы, если не задан
  `skip_if_present`; при наличии литерала `--` пропускается (`skipped_args:...`).
- `defaults.args` (+`skip_if_present`) — добавить дефолты, только если основной
  флаг отсутствует и не задан альтернативный формат. Особые случаи:
  `git status` — не добавлять при `-s/-b/-z`; `git log` — не добавлять при
  `-nN`/`-N`, а дефолт вставляется **перед** операндами (иначе implicit pathspec).
- `env` — префикс `KEY=VALUE ...` (например `GIT_PAGER=cat`).
- Итог: `applied` содержит `inject:...`, `defaults:...`, `env:...`, `rewrite`.
- `is_state_change(cmd)` — `cd/export/source` в начале.

## 5. Фаза post — `process(row, cfg)` (`_engine.py:284`)

- Идемпотентность: ключ `_mc_processed` (`PROCESSED_KEY`); повторный вызов — no-op.
- Нет `stdout` и `read` — возврат как есть.
- Нет `stdout` (это read-row) → `_process_read`; исключение → `_fail_open`.
- Иначе читает проверенный stdout/stderr-спил (`_verified_spill_text` — сверяет
  `sha256`, если он есть; изменение/удаление → `source_error` + fail-open) и
  вызывает `_process_inner`; любое исключение → `_fail_open`.

### 5.1 `_process_inner` (`_engine.py:386`)

Порядок стадий:

1. `_dispatch.match_manifest` по `cmd`/`cmd_executed`; `proc["plugin"]`.
2. `_settings(cfg, plugin)` — deep-merge `DEFAULT_CONFIG` ← `cfg` ←
   `cfg["plugins"][plugin]`; поверх — per-plugin ключи из манифеста
   (`preview_min_lines, preview_head, preview_tail, min_input_length, ratio_gate,
   recover_critical_lines, noise_lines, json_compact, ansi`).
3. Спец-случаи сохранения списка: `git/status` с явным форматом
   (`_explicit_git_status_format`), `gh/run`, `gh/pr` без фильтра —
   `preserve_list_rows` (строки не перестраиваются).
4. NUL в stdout без фильтра → `nul_stdout_passthrough`: точный spill, view не
   строится, hint на `--expand --bytes`.
5. `attrs` → `attr:KEY` в `applied` для объявленных в манифесте `attributes`.
6. **generic**: `ansi_strip` → (если не JSON/lossless/protected/strict-filter)
   `noise_filter` → `json_compact`.
7. `json_passthrough` = полный JSON и нет фильтра; `unsafe_source` = маркеры
   агентов в источнике.
8. **protected**: секрет (`_has_secret`) без `redacts_secrets` → только
   generic-safe view, lossy-шаги пропускаются (`state="skipped_protected"`).
9. `git/diff` — `_git.summarize_lockfiles` (только распознанные lockfile-блоки).
10. `min_input_length`: короткий вывод не трогаем (`applied=min_input_length`,
    ratio 1.0, view нет) — с записью errors-sidecar.
10a. **treegroup** (`_treegroup.resolve/build`): если заданы уровни (манифест
    `treegroup.levels` или `--attr treegroup.N`), строится иерархическое дерево
    со счётчиками; `view.format="tree"`, `row.groups`; при капе —
    `treegroup_capped`; при отказе — `treegroup_disabled:<reason>`. Гварды:
    фильтр/protected/lossless/JSON/preserve-list/lockfile/NUL/raw/read/empty.
11. Манифест: `state_machine` (первое сработавшее правило **заменяет** базовые
    `line_ops`), иначе `line_ops`; `on_empty` — только для успешной команды
    (`ok`, exit 0, без timeout/output_incomplete). Спец-защита:
    grep/rg `group_by` только для однозначного формата (`_unambiguous_search_groups`);
    `read/cat` не обрезает однострочный JSON.
12. `filter` — `_filter_lines` (строгий OR).
13. `chain` — до 2 плагинов из манифеста (`visited`-set), применяются их
    `line_ops`.
14. `preview` — `_generic.preview` (если не запрещён `preview:false`, нет фильтра/
    protected/JSON/lossless, и текст ещё не с маркером).
15. **safe-list** (`_safe_list` / `_safe_list_keep_rows`): удаляются/нейтрализуются
    маркеры агентов `SAFE_PATTERNS = ("<system-reminder>", "<tool_use", "<antml:")`.
16. **stderr-диагностика**: для `build/cargo-build`, `lint/clippy` (и generic с
    пустым stdout при небольшом stderr) при ошибке — stderr-диагностика
    добавляется в view (с вырезанием только progress-префиксов компилятора).
17. **errors-sidecar** (`_errors_sidecar`): критические строки → `<id>.errors`;
    row `errors:{count,file}`; inline-секция `SUMMARY` + первые `errors.max_inline`
    (10) + «ещё K → file» + hint на `multi-search --results`.
    Для `search/*` включён `preserve_matches`: sidecar хранит **все**
    критические строки оригинала (даже при успехе), а в view вместо секции
    SUMMARY добавляется hint на файл — совпадения не выдаются за ошибки.
    `force_all_critical` делает то же для treegroup-строк.
18. `errors_inline_cap` — при превышении cap критических строк (для failed-команд)
    строки-критические удаляются из view.
19. **critical recovery** (`_critical.recovery_append`): если плагин не
    `handles_failure`, не фильтр/JSON/protected, — недостающие критические строки
    оригинала дописываются хвостом с маркером (`recover_critical_lines`, 20).
20. Повторный safe-list (recovery/summary могли вернуть исходные строки).
21. Пустой текст без фильтра/маркеров → `skipped_not_smaller` (view нет).
22. **ratio-gate**: если не redacts/protected/filter/cap/safe-list-hit/lossless/
    explicit-view и `ratio >= ratio_gate` (0.9) — `skipped_not_smaller`
    (view нет, используется оригинал).
23. `view` пишется в `<id>.view` с метаданными (`_write_view`); формат — из
    манифеста (`view.format`, по умолчанию `lines`; при фильтре/невалидном JSON —
    `lines`).
24. `_finish`: `processing.ratio`, `state`, запись метрики (`_metrics.append_metric`).

### 5.2 `_process_read` (`_engine.py:202`)

- Читает `read`-спил (сверяя `sha256`), строит заголовок
  `[view by read | lines A-B of TOTAL · omitted X above / Y below]`.
- `lossless` — без lossy; иначе при `> preview_min_lines` — `preview`.
- При фильтре — только совпавшие строки (без заголовка), `row.filter`.
- Safe-list нейтрализует маркеры, затем при фильтре пересчитывает `matched`.
- При наличии строк ниже — hint со следующим окном `--read FILE +N LIM`.
- `_finish` с ratio = view/read.

## 6. `_fail_open` (`_engine.py:337`)

- Логирует в `errlog` (`kind="fail_open"`), `state="failed_fail_open"`,
  `applied += ["fail_open"]`, снимает `view`/`_errors_section`.
- Пересобирает errors-sidecar из проверенных каналов; при невозможности —
  `sidecar_error` (raw остаётся доступен).
- При активном фильтре — пытается построить фильтрованный view-fallback из
  проверенного источника (`filter_fallback`); при неудаче — `filter_error`
  (raw нефильтрован). Это гарантия «фильтр fail-closed, движок fail-open».

## 7. Generic-стадии (`_generic.py`)

- `ansi_strip` — regex ANSI CSI/OSC.
- `noise_filter(text, patterns)` — удаление строк по regex-списку; некорректный
  regex пропускается; завершающий LF сохраняется.
- `json_compact` — если полный JSON, удаляются только whitespace вне строк
  (числа/ключи/escape не меняются).
- `is_json` — полный JSON-значение (включая скаляры), отклоняет нестандартные
  константы (`NaN/Infinity`).
- `preview(text, cfg, path)` — head+tail при `> preview_min_lines`; маркер
  `… [N lines omitted · H+T shown]. Full output: PATH`.
- `stderr_floor(stdout, stderr, floor, cap)` — делит cap, гарантируя stderr долю
  `≥ floor`.
- `preview_lines(text, n)` — head+tail до `n` строк с маркером.

## 8. Line-ops DSL (`_lineops.py`)

`apply_line_ops(text, ops)` применяет операции в фиксированном порядке:

`keep_lines`, `remove_lines`, `strip_lines_matching` (regex-фильтры), `from_marker`,
`truncate_line_at`, `dedup` (×N), `aggregate` (`{name:regex}` → `name: count`),
`group_by` (группы + счётчик; несопоставленные — `other (N unmatched)`),
`regex_extract` (первая группа или весь match), `replace` (`{from,to}`),
`head`+`tail` (окно с маркером), `truncate_bytes` (UTF-8-безопасно + `…[bytes cut]`).

Терминальный LF отделяется до операций; для `group/aggregate/head-tail` он не
восстанавливается; для прочих — возвращается, если исходный текст его имел.

## 9. State machine (`_state.py`)

`run_state_machine(text, rules)` → `(text, fired)`: первое правило, чей `when`
(regex, `re.M`) сработал, применяет свои `ops` (через `apply_line_ops`).
Срабатывание означает «вывод уже разобран» и заменяет базовые `line_ops`.

## 10. Критические строки (`_critical.py`)

- `CRITICAL_RE` — whole-word `error|failed|fatal|panic|traceback|timeout|exception|
  fail|err` и `panicked at`, errno `E[A-Z]{3,}`, сигналы `SIG[A-Z]{3,}`.
- `SUCCESS_DIAGNOSTIC_RE` — явные диагностические префиксы для успешных команд
  (чтобы заголовок «error handling» не считался ошибкой).
- `find_critical`, `find_success_diagnostics`, `is_critical`.
- `recovery_append(view, orig, cap)` — дописать отсутствующие критические строки
  с маркером `[multi-cli] N error line(s) recovered (M more omitted)`.
- `missing_critical(view, orig)` и `missing_critical_with_sidecar(...)` — проверка
  fact-recall; sidecar кодирует повторы как `line ×N` и сверяется точно.

## 11. Git lockfile-сводка (`_git.py`)

`summarize_lockfiles(text)` заменяет **только** полностью распознанные блоки
lockfile (`package-lock.json`, `yarn.lock`, `pnpm-lock.yaml`, `poetry.lock`,
`Pipfile.lock`, `Cargo.lock`, `composer.lock`, `Gemfile.lock`) на строку
`[lockfile changed: path · N lines · +A/-B]`. Блок не суммируется, если:
пути в заголовке с escape, есть rename/copy/mode/binary-метаданные, маркеры
`---`/`+++` не совпадают с путём, ханки неполные/несогласованные. Остальные блоки
диффа сохраняются дословно.

## Как проверить по коду

```bash
PYTHONPATH=$PWD python3 - <<'PY'
from multi_cli.plugins import load_manifests, match_manifest, pre_rewrite, process
ms=load_manifests(); print(len(ms),'manifests')
m,_=match_manifest('git status', ms); print('git status ->', m['name'])
print(pre_rewrite('git status', {}))
print(pre_rewrite('npm install', {}))
PY
grep -n "def process\|def pre_rewrite\|def _process_inner\|def _fail_open\|def _errors_sidecar\|def _settings" multi_cli/plugins/_engine.py
grep -n "def deny_reason\|def rewrite" multi_cli/plugins/_pre.py
grep -n "def apply_line_ops" multi_cli/plugins/_lineops.py
```