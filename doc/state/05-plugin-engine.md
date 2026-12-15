# 05. Движок плагинов: dispatch, pre, post, страховки

Домен: `multi_cli/plugins/` — ядро сжатия вывода. Публичный API — `plugins/__init__.py`.
Жизненный цикл строки команды (`_engine.py:1-10`):

```
pre_rewrite (до subprocess) → subprocess → spill → process (post):
generic → плагин/фильтр → preview → safe-list → recovery/sidecar → ratio-gate → view → hint → metrics
```

## Ответ плагина и pass-through (6.17–6.26, 4.20)

- Плагин объявляет `answers = <slug>`; после `transform` движок вызывает
  `_answers.build(slug, doc, name)`, который строит `verdict`/`counts`/`items`/
  `where` по исходному тексту (не по digest). Неизвестный slug или
  неоднозначный формат — отказ: `state = skipped_no_answer` + `hint` (6.24).
- Ответ публикуется как `view.format: answer`, если он не больше источника и
  не проигрывает digest'у по содержанию (иначе digest полнее: группировка,
  длинные пути/URL). `answer_kept_digest` — служебный маркер.
- Одиночная короткая команда без digest публикуется inline (4.20):
  `passthrough.*` в конфиге, `processing.state = passthrough_inline`, spill
  сохраняется; `_meta.hint` упоминает путь, только если осталась строка без
  текста/view (6.37).

## 1. Публичный API (`plugins/__init__.py`)

- `Plugin` — базовый класс плагина (метаданные-атрибуты + `transform(doc)`)
- `register_plugin(cls)`, `reset_plugins()`, `load_plugins(force)`
- `tokenize(cmd)`, `normalize_tokens(tokens)`
- `pre_rewrite(cmd, cfg)`, `process(row, cfg)`

Документ плагина — `OutputDoc` (`_doc.py`): текст, команда, атрибуты, потоки,
`original`, `provenance`, `chain`, `depth` (§2.10.1). Плагин не читает файлы и
не знает путей spill — только `command` + результат (конституция 6.10).

## 2. Диспетчеризация (`_dispatch.py`)

- `tokenize(cmd)` — quote-aware: кавычки и `\` защищают пробелы/`|`; незакрытая
  кавычка просто не закрывается (deny-логика ловит это отдельно).
- `normalize_tokens(tokens)` — у первого токена убирается путь: `/usr/bin/git` →
  `git` (только для матчинга). `VAR=value` — не путь, а присваивание: его
  `normalize_tokens` не трогает, иначе `unwrap_wrappers` не увидит префикс.
- `unwrap_wrappers(tokens)` — разворачивает обёртки `cd … &&`, `env`,
  `VAR=value`, `timeout`, `nohup`, `exec`, `nice`, `bash -c` (и режет по `&&`,
  `||`, `;`, `|`); возвращает `(argv, applied)` с записями `unwrap:<wrapper>`.
  Разворачивание — только для матчинга и разбора вывода: команда исполняется
  ровно в том виде, в котором пришла (6.2/6.6).
- Матч плагина — `_pyplugin.match(argv)`: совпадение по `argv_prefix`; `*` в
  префиксе = любой токен. Учитывается длина префикса и число точных совпадений;
  при равенстве — меньшее `name` (детерминизм). `exclude_argv` исключает команду.
- В движке матчатся **нормализованные и развёрнутые** токены:
  `_pyplugin.match(unwrap_wrappers(normalize_tokens(tokenize(cmd)))[0])`.

## 3. Загрузчик плагинов (`_loader.py`, `_pyplugin.py`)

- Форма плагина — папка `<domain>/<name>/plugin.py` с классом-наследником
  `Plugin` (конституция 6.1). YAML-манифестов нет.
- Источники (`_loader.load_plugins`): `MULTI_CLI_PLUGINS` (каталоги через `:`) →
  `<cwd>/.multi-cli/plugins` → `~/.config/multi-cli/plugins` → встроенные
  `multi_cli/plugins/<domain>/<name>/plugin.py`; приоритет env > проект >
  пользователь > builtin (6.36).
- Одинаковый `name` в более приоритетном источнике перекрывает младший:
  в отчёте загрузчика `shadowed: [<name>]`.
- Аварийный выключатель `MULTI_CLI_NO_PROJECT_PLUGINS=1` (rollback, не
  trust-флаг): отключает env/project/user drop-in, остаются только builtin.
- `_import_file` импортирует `plugin.py` и возвращает классы-наследники `Plugin`;
- `validate_plugin` проверяет типы метаданных и обязательный `argv_prefix`;
  неверный класс попадает в `report["errors"]` и не ломает остальные.
- `_ensure_loaded` вызывается лениво и больше не повторяет загрузку; `reset()`
  очищает реестр (тесты).

## 4. Фаза pre — rewrite (`_pre.py`)

`rewrite(cmd, plugin)` → `(cmd_executed, applied[])`, где `plugin` — словарь
`{name, inject, defaults, env}`, собранный движком из атрибутов класса.
Сначала `deny_reason(cmd)`;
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

Отказ rewrite не отменяет post-обработку: обёрнутая команда (`cd … && …`,
`VAR=value cmd`, `timeout … cmd`) всё равно матчится плагином через
`unwrap_wrappers` (§2).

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

## 5. Фаза post — `process(row, cfg)` (`_engine.py:304`)

- Идемпотентность: ключ `_mc_processed` (`PROCESSED_KEY`); повторный вызов — no-op.
- Нет `stdout` и `read` — возврат как есть.
- Нет `stdout` (это read-row) → `_process_read`; исключение → `_fail_open`.
- Иначе читает проверенный stdout/stderr-спил (`_verified_spill_text` — сверяет
  `sha256`, если он есть; изменение/удаление → `source_error` + fail-open) и
  вызывает `_process_inner`; любое исключение → `_fail_open`.

### 5.1 `_process_inner` (`_engine.py:513`)

Порядок стадий:

1. `_pyplugin.match(...)` по нормализованным токенам `cmd`/`cmd_executed`;
   `proc["plugin"]`.
2. `_settings(cfg, plugin)` — deep-merge `DEFAULT_CONFIG` ← `cfg` ←
   `cfg["plugins"][plugin]`; поверх — per-plugin ключи-атрибуты класса
   (`preview_min_lines, preview_head, preview_tail, min_input_length, ratio_gate,
   recover_critical_lines, noise_lines, json_compact, ansi`).
3. Спец-случаи сохранения списка: `git/status` с явным форматом
   (`_explicit_git_status_format`), `gh/run`, `gh/pr` без фильтра —
   `preserve_list_rows` (строки не перестраиваются).
4. NUL в stdout без фильтра → `nul_stdout_passthrough`: точный spill, view не
   строится, hint на `--expand --bytes`.
5. `attrs` → `attr:KEY` в `applied` для ключей, объявленных в `attributes` класса.
6. **generic**: `ansi_strip` → (если не JSON/lossless/protected/strict-filter)
   `noise_filter` → `json_compact`.
7. `json_passthrough` = полный JSON и нет фильтра; `unsafe_source` = маркеры
   агентов в источнике.
8. **protected**: секрет (`_has_secret`) без `redacts_secrets` → только
   generic-safe view, lossy-шаги пропускаются (`state="skipped_protected"`).
9. `git/diff` — `_git.summarize_lockfiles` (только распознанные lockfile-блоки).
10. `min_input_length`: короткий вывод не трогаем (`applied=min_input_length`,
    ratio 1.0, view нет) — с записью errors-sidecar.
10a. **treegroup** (`_treegroup.resolve/build`): если заданы уровни (атрибут
    класса `treegroup.levels` или `--attr treegroup.N`), строится иерархическое дерево
    со счётчиками; `view.format="tree"`, `row.groups`; при капе —
    `treegroup_capped`; при отказе — `treegroup_disabled:<reason>`. Гварды:
    фильтр/protected/lossless/JSON/preserve-list/lockfile/NUL/raw/read/empty.
11. **Python-плагин** (`_pyplugin.apply`): `transform(doc)` класса; исключение
    плагина — fail-open (`plugin_error:<Type>`, текст не меняется). `on_empty`
    — политика 6.34 и только для успешной команды (`ok`, exit 0, без
    timeout/output_incomplete). Спец-защита движка:
    grep/rg группировка только для однозначного формата
    (`_unambiguous_search_groups`); `read/cat` не обрезает однострочный JSON.
12. `filter` — `_filter_lines` (строгий OR).
13. `children` — вложенные плагины по `when` (§2.10.1): первый подходящий,
    `default` при отсутствии совпадений, глубина ≤ 8, цикл — ошибка;
    ребёнок наследует `text/raw_text/attrs/budget/chain`, но не `original`.
14. `preview` — `_generic.preview` (если не запрещён `preview:false`, нет фильтра/
    protected/JSON/lossless, и текст ещё не с маркером).
15. **safe-list** (`_safe_list` / `_safe_list_keep_rows`): маркеры агентов
    `SAFE_PATTERNS = ("<system-reminder>", "<tool_use", "<antml:")` удаляются
    построчно в обычном view (`_safe_list`) и заменяются на
    `[unsafe marker removed]` в JSON passthrough/preserve-rows/read/pass-through
    (`_safe_list_keep_rows`).
16. **stderr-диагностика**: для `build/cargo-build`, `lint/clippy` (и generic с
    пустым stdout при небольшом stderr) при ошибке — stderr-диагностика
    добавляется в view (с вырезанием только progress-префиксов компилятора).
17. **errors-sidecar** (`_errors_sidecar`): критические строки → `<id>.errors`;
    row `errors:{count,file}`; inline-секция `SUMMARY` + первые `errors.max_inline`
    (10) + «ещё K → file» + hint на `multi-search --results`. Sidecar пишется и
    на `skipped_plugin_input`, и при fail-open (включая read).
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
    атрибута класса `view_format` (по умолчанию `lines`; при фильтре/невалидном
    JSON — `lines`). При усечении (`… [N lines omitted]` / `omitted:`)
    `_write_view` ставит служебный `_view_truncated` (в проекции скрыт).
    `original` публикуется отдельным полем `row["original"]` (6.28) по политике
    класса `original = never|always|on_error|only`; порог `min_raw_tokens`
    считается через `tokens.count`. `original`-only и `on_empty: original`
    дают `state=original_only` без `view`. `caption` класса попадает в
    `processing.caption` полного row (скрыт compact-проекцией).
24. **Подсказка** (`_attach_plugin_hint`): `hint`/`hint_ok` класса плагина
    публикуются на всех путях обработки. Если view усечён и в hint ещё нет
    ссылки на вывод, `_append_truncated_path` добавляет `полный вывод:
    <stdout.path>` — модель не остаётся без оригинала (6.31/6.37). Для
    сматченного плагина с shell-пайпом (`|`/`|&`) движок добавляет справочный
    hint `pipeline: shell exit is last stage; separate --cmd keeps each exit
    and verdict`.
25. `_finish`: `processing.ratio`, `state`, запись метрики (`_metrics.append_metric`).

### 5.2 `_process_read` (`_engine.py:222`)

- Читает `read`-спил (сверяя `sha256`), строит заголовок
  `[view by read | lines A-B of TOTAL · omitted X above / Y below]`.
- `lossless` — без lossy; иначе при `> preview_min_lines` — `preview`.
- При фильтре — только совпавшие строки (без заголовка), `row.filter`.
- Safe-list нейтрализует маркеры, затем при фильтре пересчитывает `matched`.
- При наличии строк ниже — hint со следующим окном `--read FILE +N LIM`.
- `_finish` с ratio = view/read.

## 6. `_fail_open` (`_engine.py:463`)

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

## 8. Строковые операции `OutputDoc` (`_doc.py`)

Вместо YAML-DSL — методы документа (то же поведение, детерминированно):

`keep_lines`, `remove_lines`, `strip_lines` (regex-фильтры), `from_marker`,
`cut_from_marker`, `truncate_lines`, `dedup_lines` (×N), `aggregate_lines`
(`name=regex` → `name: count`), `group_by_lines` (группы + счётчик;
несопоставленные — `other (N unmatched)`), `extract_lines` (первая группа или
весь match), `replace_lines` (`(from, to)`), `head_tail` (окно с маркером),
`truncate_bytes` (UTF-8-безопасно + `…[bytes cut]`).

Терминальный LF отделяется до операций; для `group_by_lines`/`aggregate_lines`/
`head_tail` он не возвращается, для прочих — сохраняется.

## 9. Условная обработка в `transform`

Вместо `state_machine` — обычный Python: `doc.has(pattern)` выбирает ветку,
например `if doc.has(r"^=+ FAILURES =+"): return doc.cut_from_marker(...)`.
Порядок и условие — в коде плагина, поэтому поведение очевидно и тестируемо.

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
PYTHONPATH=$PWD python3 - <<'EOF'
from multi_cli.plugins import _dispatch, _pyplugin, pre_rewrite, process
_pyplugin._ensure_loaded(); print(len(_pyplugin.PLUGINS), 'plugins')
argv = tuple(_dispatch.normalize_tokens(_dispatch.tokenize('git status')))
print('git status ->', _pyplugin.match(argv).name)
print(pre_rewrite('git status', {}))
print(pre_rewrite('npm install', {}))
EOF
grep -n "def process\|def pre_rewrite\|def _process_inner\|def _fail_open\|def _errors_sidecar\|def _settings" multi_cli/plugins/_engine.py
grep -n "def deny_reason\|def rewrite" multi_cli/plugins/_pre.py
grep -n "class Plugin\|def match\|def apply\|def _apply_children" multi_cli/plugins/_pyplugin.py
```