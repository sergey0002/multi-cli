# Форматы данных плагинов

Единые контракты для всех этапов плана. Всё — JSON Lines, детерминизм, ноль внешних зависимостей.

## 1. Строка результата (row) — расширение multi-exec

```json
{
  "id": "st",
  "cmd": "git status",
  "cmd_executed": "git --no-pager status --porcelain=v1 -b",
  "status": "ok",
  "exit": 0,
  "ms": 4,

  "stdout": { "path": ".../st.stdout", "bytes": 412, "lines": 9, "sha256": "…" },
  "stderr": { "path": ".../st.stderr", "bytes": 0, "lines": 0, "sha256": "…" },

  "view": {
    "path": ".../st.view",
    "bytes": 210,
    "lines": 9,
    "sha256": "<sha256 байтов view>",
    "based_on": "<sha256 stdout>",
    "plugin": "git/status",
    "format": "lines"
  },

  "processing": {
    "plugin": "git/status",
    "applied": ["no_pager", "ansi_strip", "porcelain_default"],
    "defaults_used": true,
    "ratio": 0.51,
    "state": "applied"
  },

  "errors": { "count": 3, "file": ".../install.errors" },

  "hint": "9 changes (M:4 A:2 ??3). Full stdout: stdout.path. Stage: git add <path>…"
}
```

Правила полей:

| Поле | Правило |
|------|---------|
| `cmd` | **всегда оригинал**, как ввёл агент/пользователь |
| `cmd_executed` | **всегда присутствует**; = `cmd` если перезаписи не было, иначе факт (предсказуемо для потребителя) |
| `stdout/stderr` | **неприкосновенный оригинал** (spill), как сейчас — контракт не меняется |
| `read` (для `--read`) | **тоже получает `view`** (окно + omitted-метки) — поле `view` едино для cmd и read |
| `view` | опционален: новые view содержат `sha256` байтов view и `based_on` = sha256 источника; старые row могут не иметь `sha256` |
| `errors` | опционален, **всегда для error-плагинов** (install/build/test/lint): `{count, file}` — sidecar `<id>.errors` (critical-строки, **не режется никогда**); в view — первые `max_inline=10`, далее «…ещё M → file» + hint-каскад на `multi-search` |
| `filter` | опционален: применённый строгий фильтр строк `{expr, matched, total}` — `expr` вида `\|error\|E404` (OR по словам, **последовательный проход один раз**, в view только совпавшие строки в порядке оригинала: «shown 12 of 5400»). Источник: CLI `--filter` или `view.filter` манифеста |
| `processing.state` | `applied` \| `skipped_not_smaller` \| `skipped_protected` \| `failed_fail_open` |
| `processing.ratio` | bytes(view) / bytes(оригинал) |
| `hint` | конкат базового hint + hint плагина (формат Anthropic: actionable, следующий шаг) |
| отсутствие `view` | не ошибка: плагин отработал в режиме metadata-only или skipped — агент читает `stdout.path` |

В обычном текстовом read view известные маркеры агентов заменяются без удаления окружающей строки, включая lossless и preview. Строгий filter повторно применяется после замены; matched учитывает только итоговые совпадения. Новый range-ref не использует старый view с известным маркером или body с маркером при отсутствии view. Read spill сохраняет окончания LF/CRLF/CR, обработанный view нормализует их в LF; signatures синтетический. Raw, expand, имена файлов и аварийный fail-open не являются защитой от маркеров или секретов; фильтрованный fallback может удалить строку целиком.

При штатной обработке spill с SHA-256 проверяется перед созданием view; `source_error` отмечает недоступный или изменённый источник, preview/full его не показывают. Raw-путь и expand не проходят эту проверку, статус команды остаётся прежним. `sha256` позволяет обнаруживать расхождения с метаданными, но не аутентифицирует их. Оба режима benchmark требуют hash и размер raw/view; при `filter_error` или `source_error` они не засчитывают raw как достоверный view. Старые row автоматически не мигрируются.

## 2. View-файл

- Путь: тот же spill-каталог, суффикс `.view` (`<id>.view`).
- Формат (`view.format`): `lines` (по умолчанию) | `table` | `json` (компактный) | `tree` | `group`.
- **`tree`/`group` — общий презентационный формат для ЛЮБЫХ плагинов** (не только поиск): всегда **папка/секция → сколько найдено → первые X самых релевантных → ссылка** («… +N files»), рекурсивно по дереву. Применяется к: результатам поиска, **авто-группировке логов установки** (npm install → `progress: 4800 · warnings: 12 · errors: 3`), логам запросов (dedup ×N), любым списочным выводам (snip `group_by`/`aggregate`).
- Первая строка — служебный маркер (как у Codex/trimhook):
  ```
  [view by git/status | based_on sha256:abc… | original: ../st.stdout | state: applied]
  ```
- Никогда не содержит секреты/трейсы из safe-list (этот контент уходит в оригинал как есть).

## 3. Манифест плагина (YAML, младший уровень — конфиг; код — Python)

```
multi_cli/plugins/git/status.yml
```

```yaml
# --- диспетчеризация ---
match: '^git\s+status\b'          # regex по cmd (после strip wrapper-префиксов)
specificity: 100                   # чем выше, тем приоритетнее (child > parent > generic)
parent: git                        # необязательно: наследует env/hints родителя

# --- безопасная перезапись (opt-in через config.rewrite) ---
defaults:
  args: ["--porcelain=v1", "-b"]   # добавляются ТОЛЬКО если пользователь не передал
                                   # конфликтующие флаги (-s/-porcelain/--short и т.п.)
  env: { GIT_PAGER: cat, NO_COLOR: "1" }
inject:                            # ← snip: декларативная перезапись (вместо/вместе defaults)
  args: ["--json"]                 # добавляемые аргументы
  skip_if_present: ["-j", "--json"]  # формализованный conflict-детект (не отменять волю пользователя)
rewrite_report: true               # всегда писать cmd_executed + applied

# --- view ---
view:
  format: lines
  head: 40                         # head+tail при длинном выводе
  tail: 20
  max_rows: 100
  line_ops:                        # ← rtk filters + snip actions (research/05 §2, 07)
    strip_lines_matching: ["^\\s*$"]   # regex-шум на удаление
    truncate_line_at: 300              # усечение сверхдлинных строк
    dedup: true                       # ← ОДИНАКОВЫЕ строки → «line ×N» (логи запросов и т.п.:
                                      #   view = уникальные строки + счётчик каждой;
                                      #   только ТОЧНОЕ совпадение — без нормализации
                                      #   адресов/id, их баг headroom схлопывал разное в одно)
    # доступный DSL (snip, 20 actions): keep_lines, remove_lines, group_by,
    # dedup, aggregate {name: regex}, regex_extract, replace, compact_path,
    # format_template, match_output, head, tail, truncate_bytes
  errors:
    max_inline: 10                   # в view первые 10 ошибок; дальше «…ещё M» + путь к <id>.errors
  filter: ""                         # дефолтный строгий фильтр команды "|a|b" (CLI --filter перекрывает)
  on_empty: "git status: working tree clean"   # только при полном успешном выполнении; проверяйте смысл сообщения
  # state_machine:                    # ← snip: state-machine парсер ДЕКЛАРАТИВНО, без Python
  #   fail_block: {until: "^=+ short test summary", keep: "^FAILED ", next: summary}
  #   summary:    {keep: "\\d+ (failed|passed)"}

# --- подсказки ---
hints:
  success: "…как читать porcelain: XY = индекс/worktree…"
  error: "…"

# --- страховки ---
protected: false                    # true = view никогда (safe-list)
min_ratio: 0.9                     # view не >= 90% оригинала → skipped_not_smaller

# --- надёжность (research/05 §1: token-saver) ---
handles_failure: false             # true только у тестов/линтеров; false + failed → generic-safe view
redacts_secrets: false             # true → результат НЕ откатывается ratio-gate/fail-open (секрет в откате!)
wants_exit_code: false             # true, если success/fail решается только по exit
chain: []                          # имена плагинов-продолжателей (git → diffstat)

# --- атрибуты команды (плагин объявляет СВОИ поля) ---
attributes:                        # engine пробрасывает значения из CLI в плагин
  filter: { type: string }         # общий: "|error|timeout" (строгий OR-фильтр строк)
  since:  { type: string }         # общий: дата редактирования (mtime) / дата события
  # примеры своих: sort (search), abbrev (git log), level (docker logs)

# --- golden-тесты внутри манифеста (rtk [[tests]]) ---
tests:
  - name: "branch header + one change"
    input: "## main...origin/main\n M multi_cli/exec.py"
    expected: "On branch main\nM multi_cli/exec.py"
```

Правила манифестов:
- **PyYAML опционален** (паттерн `hints.py`): `try: import yaml` → без него YAML-оверлей игнорируется, работают **встроенные Python-манифесты** (builtin = dict в коде, тот же schema). Ноль обязательных зависимостей сохраняется.
- Родитель (`git/_parent.yml`) задаёт наследуемые `env` (PAGER/NO_COLOR) и общие хинты; дети уточняют `defaults.args`.
- **`min_ratio`:** манифест > `plugins.min_ratio` из конфига (манифест может ужесточить, не ослабить safe-guard).
- **Anchor-first:** view всегда начинается с оригинальной команды (tokenslim Anchor Guard) — якорь не фильтруется никогда.
- **`tests:`** в манифесте гоняются ratchet-харнессом (как `[[tests]]` в rtk) — плагин приезжает со своими golden-кейсами; структура файловых фикстур: `tests/samples/<plugin>/*.log` (tokenslim: ≥1 sample на parser, без хардкода моков в коде).
- **Конфликт флагов:** если пользователь явно передал альтернативный флаг — дефолт НЕ применяется (принцип «не отменять волю пользователя»), факт фиксируется в `applied`/`defaults_used: false`; формально — `inject.skip_if_present` / `defaults.args` (snip).
- **State-machine — в YAML** (snip `state_machine`: regex-переходы `until/keep/next`): pytest/ раннеры описываются декларативно; Python-модуль (`status.py`) — только если YAML не хватает (гибрид Snip + Token-Saver).
- **Никаких моделей/эмбеддингов в манифестах и движке** — только regex/строки/счётчики (граница продукта, см. [00 «Вне scope»](00-overview.md)).

## 4. Расширение конфига `multi-cli.json`

```json
{
  "plugins": {
    "enabled": true,
    "dir": null,
    "rewrite": false,
    "fail_open": true,
    "min_ratio": 0.9
  },
  "preview":   { "head": 10, "tail": 10, "min_lines": 40, "stderr_floor": 0.2 },
  "dedup":     { "enabled": true, "range_refs": true, "ttl_hours": 0.5 },
  "metrics":   { "enabled": true },
  "lossless":  false,
  "economics": { "tiers": { "default": 3.0 } },
  "safe_list": { "patterns": ["BEGIN (RSA|OPENSSH|EC) PRIVATE KEY", "Traceback (most recent call last)", "CREATE MIGRATION", "sha256:[a-f0-9]{64}",
                               "<(system-reminder|tool_use|tool_result)[\\s>]", "<\\/?antml:"] }
}
```

Приоритет: `MULTI_CLI_PLUGINS` env → `plugins.dir` → `./multi_cli/plugins` (встроенные) → дефолты.

**Замечания аудита кода:**
- `rewrite: false` **по умолчанию** (opt-in по решению квиза) — безопасный пост-обработка view включена всегда.
- `config.load_config()` делает **shallow** `dict.update` — вложенные ключи (`plugins`, `preview`…) движок должен сам дополнять дефолтами (deep-merge в `_engine.load_settings`), не полагаясь на config.py.
- Все runtime-файлы (`_metrics.jsonl`, `_index.jsonl`, `*.view`) — внутри `cli-results/`, уже в `.gitignore`, чистятся `store.cleanup(keep_days)`.

**Семантика новых ключей (второй проход, research/02 «Кодовый разбор»):**
- ~~`preview.min_saving`~~ — **удалено (решение обсуждения):** порогов размера нет, всё решает уровень плагинов (`line_ops`/`state_machine`/`max_rows` в манифесте). Для неизвестных команд — просто показ (head+tail), никаких «экономий ради маркера».
- `preview.stderr_floor` (trimhook): в `row` каналы stdout/stderr **раздельны** и stderr по умолчанию почти не режется (там ошибки); floor действует при **объединённом** превью (`--detail preview`, одна строка): stderr получает ≥20% капа — короткая ошибка не вытесняется логом установки.
- `dedup.range_refs` + `ttl_hours` (sqz): референс диапазона `§ref:HASH:L40-80§` живёт, пока оригинал в контексте (0 = индекс-референсы бессрочно в spill).
- `lossless` (sqz `SQZ_LOSSLESS`): только ANSI/маркер, никакой lossy-обрезки; повторы всё равно превращаются в референсы.
- `economics.tiers` (snip): необязательный $-пересчёт в `--gain` (прайс за 1M токенов, задаётся пользователем; моделей не требуется).
- `safe_list` дополнен маркерами воркфлоу агентов (headroom tag_protector): `<system-reminder>`, `<tool_use>`, `<antml:...>` — не рвутся никогда.

## 5. Метрики (`_meta` батча)

```json
{
  "_meta": {
    "total": 4, "failed": 0, "ms": 41,
    "plugins": {
      "git/status": { "calls": 2, "tokens_saved_est": 840 },
      "generic/ansi": { "calls": 3, "tokens_saved_est": 1210 }
    },
    "tokens_saved_est_total": 2050,
    "tokens_raw_est_total": 5400,
    "hint": "…"
  }
}
```

- Токены: `bytes / 4` (эвристика rtk), ключ `*_est` — честность.
- Сумма по батчу; при `--expand`/повторных вызовах не завышать (dedup считает 0 saved).

## 6. Дедуп-контракт (этап 06)

```json
"stdout": { "dup_of": "id_prev", "sha256": "…", "bytes": 412, "path": null }
```
При совпадении sha256 с прошлым spill за день: путь не дублируется, `dup_of` ссылается; hint: «same output as id=…, no need to re-read».

**Range-референсы (`dedup.range_refs`, sqz):** если вывод — **диапазон строк уже прочитанного файла** (например `sed -n '40,80p'` или повтор `--read +40 40`) → вместо тела `{dup_of, lines: [40, 80]}` — «строки 40–80 файла X уже были, см. id=…». **TTL (`dedup.ttl_hours=0.5`):** референс считается действительным 30 минут — окно, пока оригинал наверняка ещё в контексте агента (sqz: TTL сбрасывается на compaction); запись старше TTL игнорируется, тело читается из spill заново (файлы хранятся по `keep_days` — TTL влияет только на выдачу референсов).

## 7. Режимы `--detail` (протокол concise/detailed, Anthropic)

```
--detail meta     # дефолт: как сейчас (метаданные + hint)
--detail preview  # + view inline в JSON (строки view, если < лимита)
--detail full     # + содержимое stdout inline (без spill-пути) — только явно!
```

## 8. `--expand ID` / `--show`

`multi-exec --expand st` → печатает содержимое spill `stdout.path` целиком (без обрезки), exit 0; `--expand st --view` → view-файл. Вывод — точные байты сохранённого канала; `--bytes` явный синоним, `--text` включает UTF-8 replacement и не является побайтным. Для `--view` точность относится к сохранённому view, не исходному stdout. Внешнее изменение spill и повторное использование ID не исключены.

## 9. Строгий режим лимитов поиска (`--strict-limits`)

При `skipped > 0` (flat) или превышении `max_total` (tree): инлайн **не** содержит усечённый список; вместо него:
```json
{"_meta": {"total": 847, "shown": 0, "truncated": true,
 "hint": "847 matches > max_total=200. Narrow: --include, --pattern with 2+ terms, or rerun --root <subdir> (SWE-agent style). Full: matches_file.path"}}
```
`matches_file` пишется всегда — полный результат не теряется.

## 10. Коды возврата (сохраняются)

`0` — все ok · `1` — хотя бы одна упала (JSON полный) · `2` — ошибка аргументов/батча.
`--help` → **0** (исправление Н13; usage-ошибки остаются 2).

## 11. Общие атрибуты команд: `--filter` и `--since`

```bash
multi-exec  --cmd "id=1 :: npm ci" --filter "|npm ERR!|error"     # view: только эти строки
multi-search "ETIMEDOUT" --filter "|timeout|refused" --since 2026-12-01
```

- **`--filter "|слово|слово"`** — строгий OR-фильтр: **один последовательный проход** по строкам, в view попадают **только** совпавшие, в порядке оригинала; счётчик `shown N of M` (никакого ранжирования — это не поиск, а «дай ровно строки по условию»). Результат фиксируется в row: `filter: {expr, matched, total}`. Для command stdout встроенных плагинов фильтр выполняется до lossy noise/line-ops/state-machine/chain; внешние манифесты с `redacts_secrets` сохраняют прежний конвейер, и сам флаг не гарантирует redaction; ANSI может быть удалён, окончания нормализуются, safe-list может удалить строки с известными маркерами, а matched учитывает оставшиеся. Raw и stderr остаются доступными отдельно.
- **`--since` / `--until`** — фильтр **по дате редактирования** (mtime файлов для search/read/ls; дата события для логов; дата коммитов для git-log — семантику задаёт плагин).
- Оба атрибута **объявляются манифестом** (`attributes:`) и пробрасываются движком в плагин; плагин может добавить свои (`sort`, `abbrev`, `level`…) — общий CLI-флаг для них: `--attr key=value` (P2).
