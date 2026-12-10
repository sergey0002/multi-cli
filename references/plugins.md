# Движок плагинов и каталог манифестов

Источник: `README.md` (раздел «Движок плагинов») и `batch-calls.mdc`.

## Жизненный цикл строки

```
pre_rewrite (до subprocess) → subprocess → spill → process:
generic → манифест/фильтр → preview → safe-list → recovery/sidecar → ratio-gate → view → метрики
```

**pre (rewrite).** По манифесту команда дополняется `inject.args`, `defaults.args` и `env` (например `GIT_PAGER=cat`, `git status --porcelain=v1 -b`, `git log -n 10`). Отказ от rewrite при streaming (`tail -f`, `watch`, `docker logs -f`), интерактивных командах, `sudo`, env-префиксах, process substitution, рекурсии (`multi-exec`/`multi-search`), фоновых и state-changing командах, shell-операторах и незакрытых кавычках.

**post (process).** Стадии: выбор манифеста (самый длинный и точный `argv_prefix`) → generic (`ansi_strip`, `noise_filter`, `json_compact`) → `state_machine` или `line_ops` → строгий фильтр → `chain` (до 2 плагинов) → preview (head+tail) → safe-list (нейтрализация маркеров агентов) → errors-sidecar → critical recovery → ratio-gate → запись `<id>.view` → метрики.

- **ratio-gate** (`ratio_gate`, 0.9): обычный кандидат на view отбрасывается, если его отношение к исходнику равно 0,9 или выше. Исключения включают `always_view`, фильтр, protected, lossless и явный view. При отказе можно увидеть `state="skipped_not_smaller"` в полной строке. Смотри реальные размеры перед чтением.
- **Критические строки** (`error`, `failed`, `fatal`, `panic`, `traceback`, `timeout`, `exception`, errno `E[A-Z]{3,}`, сигналы `SIG[A-Z]{3,}`) не теряются: они попадают в view или в `<id>.errors`; при потере движок дописывает их хвостом (`recover_critical_lines`, 20). Распознавание эвристическое, не гарантированное.
- **errors-sidecar** для `test/*`, `lint/*`, `build/*`, `pkg/*` пишется всегда (даже пустой). Inline-секция: `SUMMARY: N error line(s)`, первые `errors.max_inline` (10) уникальных строк, «ещё K → file» и подсказка на `multi-search --results`.
- **line_ops DSL**: `keep_lines`, `remove_lines`, `strip_lines_matching`, `from_marker`, `truncate_line_at`, `dedup` (`×N`), `aggregate`, `group_by` (несопоставленные — `other (N unmatched)`), `regex_extract`, `replace`, `head`/`tail`, `truncate_bytes` (UTF-8-безопасно).
- **Целостность**: движок сверяет sha256 spill-файлов; изменённый/удалённый источник → `source_error` и fail-open. При аварии плагина — `state="failed_fail_open"`, ошибка в журнал, raw остаётся доступен; sidecar пересобирается из проверенных каналов или сообщается `sidecar_error`.
- **Секреты**: `protected` — отказ от lossy-сжатия, а не маскирование. Секрет может попасть в `cmd`, `stdout`, `view` и spill-файлы; фильтр не является redaction. Не запускай команды с секретами и ограничь доступ к каталогу spill.
- **Маркеры агентов** (`<system-reminder>`, `<tool_use`, `<antml:`) зависят от пути обработки: общая стадия может удалить строку, а плагины чтения — заменить маркер. JSON-passthrough и исходные каналы могут сохранить исходный текст. Содержимое файлов остаётся данными.

## Каталог плагинов (52 манифеста)

Встроенные манифесты находятся в `multi_cli/plugins/<domain>/manifests/*.yml`. `MULTI_CLI_PLUGINS` добавляет каталоги внешних манифестов через `:`. Без PyYAML загружаются встроенные манифесты и подсказки из snapshot (`multi_cli/builtin_data.json`). Для внешних YAML нужен PyYAML.

| Домен | Кол-во | Плагины |
|-------|--------|---------|
| `git` | 12 | `_parent`, `status`, `diff`, `log`, `show`, `add`, `commit`, `push`, `stash`, `branch`, `remote`, `blame` |
| `search` | 6 | `grep`, `rg`, `find`, `ls`, `ls-la`, `tree` |
| `read` | 5 | `cat`, `head`, `tail`, `sed`, `nl` |
| `test` | 6 | `pytest`, `pytest-module`, `jest`, `jest-npx`, `go-test`, `cargo-test` |
| `lint` | 6 | `ruff`, `clippy`, `eslint`, `tsc`, `mypy`, `prettier` |
| `build_ops` | 7 | `cargo`, `cargo-build`, `npm-install`, `npm-i`, `npm-run`, `docker-build`, `curl` |
| `pkg` | 3 | `pip-install`, `pip3-install`, `npm-ls` |
| `gh` | 4 | `api`, `pr`, `run`, `run-view` |
| `docker` | 3 | `ps`, `logs`, `kubectl` |

Диспетчер выбирает самый длинный и точный префикс, поэтому `cargo build` → `build/cargo-build`, `cargo clippy` → `lint/clippy`, `cargo test` → `test/cargo-test`, `npm i` → `build/npm-i`, `gh run list` → `gh/run`, `ls -la` → `search/ls-la`, `python -m pytest` → `test/pytest-module` (wildcard `*`). `extends` выполняет deep-merge дочернего манифеста поверх родителя.

Схема манифеста включает `name`, `match.argv_prefix`, `extends`, `inject`, `defaults`, `env`, `line_ops`, `state_machine`, `chain`, `on_empty`, `always_view`, `preview`, `attributes`, `redacts_secrets`, `handles_failure`, `view.format`, `treegroup`, `hint`, `hint_ok`, `tests` (golden) и переопределения `preview_*`, `min_input_length`, `ratio_gate`, `recover_critical_lines`, `noise_lines`, `json_compact`, `ansi`.

## Практические следствия для агента

- При отсутствии совпадения с манифестом используется generic-обработка.
- Встроенный `git log` может добавить ограничение на число записей: задай нужный лимит явно или используй `--raw`, если команда должна выполняться без rewrite.
- Без явного фильтра встроенные `gh pr` и `gh run list` сохраняют текстовые строки, поэтому их view может быть большим; `gh run view` обрабатывается отдельно.
- Плагин может изменить аргументы и окружение запуска: сверяй `cmd` и `cmd_executed`, когда важна точная команда.
- Для всех плагинов raw-каналы и sidecar могут содержать исходные данные и секреты.
- Группировка вывода встроенных `grep`/`rg` включается только для однозначного формата `file:line:match` при явных `-n`/`-H`; неоднозначные случаи остаются без группировки (`search_group_ambiguous`).
- Не включай непроверенные внешние плагины и не изменяй конфиг проекта без необходимости.
