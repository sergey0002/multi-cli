# Движок плагинов и каталог (64 класса)

Источник: `README.md` (раздел «Движок плагинов»), `doc/state/05-plugin-engine.md`,
`doc/state/06-plugin-catalog.md`.

## Жизненный цикл строки

```
pre_rewrite (до subprocess) → subprocess → spill → process:
матч по нормализованным токенам → generic → плагин/фильтр → preview
→ safe-list → recovery/sidecar → ratio-gate → view → hint → метрики
```

**pre (rewrite).** По атрибутам класса команда дополняется `inject.args`,
`defaults.args` и `env` (например `GIT_PAGER=cat`, `git status --porcelain=v1 -b`,
`git log -n 10`). Отказ от rewrite при streaming (`tail -f`, `watch`,
`docker logs -f`), интерактивных командах, `sudo`, env-префиксах, process
substitution, рекурсии (`multi-exec`/`multi-search`), фоновых и state-changing
командах, shell-операторах и незакрытых кавычках. Команда исполняется ровно в
том виде, в котором пришла: разворачивание обёрток нужно только для матчинга и
разбора вывода, `exit`/`status` не редактируются.

**post (process).** Стадии: матч плагина (самый длинный и точный `argv_prefix`,
с учётом обёрток) → generic (`ansi_strip`, `noise_filter`, `json_compact`) →
`transform(doc)` класса и/или построение ответа → строгий фильтр → `children` →
preview (head+tail) → safe-list (нейтрализация маркеров агентов) → errors-sidecar
→ critical recovery → ratio-gate → запись `<id>.view` → подсказка → метрики.

- **Обёртки.** `unwrap_wrappers` разворачивает `cd … &&`, `env`, `VAR=value`,
  `timeout`, `nohup`, `exec`, `nice`, `bash -c`; в `processing.applied` попадает
  `unwrap:<wrapper>`. Поэтому `cd /repo && git status` матчится как `git/status`,
  а `P=/path; ls "$P"` — как `search/ls`.
- **ratio-gate** (`ratio_gate`, 0.9): обычный кандидат на view отбрасывается,
  если его отношение к исходнику ≥ 0,9. Исключения — `always_view`, фильтр,
  protected, lossless, явный view и answer-view (`answers`, 6.23: вместо
  ratio-gate действует байтовый gate `view.bytes <= source.bytes`, а более
  компактный digest выигрывает у ответа); при отказе `state="skipped_not_smaller"`.
- **Критические строки** (`error`, `failed`, `fatal`, `panic`, `traceback`,
  `timeout`, `exception`, errno `E[A-Z]{3,}`, сигналы `SIG[A-Z]{3,}`) не
  теряются: они попадают в view или в `<id>.errors`; при потере движок дописывает
  их хвостом (`recover_critical_lines`, 20). Распознавание эвристическое.
- **errors-sidecar** для `test/*`, `lint/*`, `build/*`, `pkg/*` пишется всегда
  (даже пустой), а также на путях явного отказа (`skipped_plugin_input`) и
  fail-open (включая read). Inline-секция: `SUMMARY: N error line(s)`, первые
  `errors.max_inline` (10) уникальных строк, «ещё K → file» и подсказка на
  `multi-search --results`. Для `search/*`/treegroup вместо секции — подсказка
  `critical match lines: <path>`; read/NUL/min-input сохраняют sidecar без
  секции в view.
- **Подсказки.** `hint`/`hint_ok` — атрибуты класса плагина; публикуются на всех
  путях обработки. При усечении view движок добавляет в `hint` ссылку
  `полный вывод: <stdout.path>`, чтобы модель не осталась без оригинала.
- **Целостность:** движок сверяет sha256 spill-файлов; изменённый/удалённый
  источник → `source_error` и fail-open. При аварии плагина —
  `state="failed_fail_open"`, ошибка в журнал, raw остаётся доступен; sidecar
  пересобирается из проверенных каналов или сообщается `sidecar_error`.
- **Секреты:** `protected` — отказ от lossy-сжатия, а не маскирование. Секрет
  может попасть в `cmd`, `stdout`, `view` и spill-файлы; фильтр не является
  redaction. Не запускай команды с секретами и ограничь доступ к каталогу spill.
- **Маркеры агентов** (`<system-reminder>`, `<tool_use`, `<antml:`) зависят от
  пути обработки: обычный построчный view удаляет строку целиком, а JSON
  passthrough/preserve-rows/read-окна/pass-through заменяют маркер на
  `[unsafe marker removed]` (структура сохраняется). Исходные каналы остаются
  байт-в-байт.

## Каталог плагинов (64 класса)

Встроенные плагины — Python-классы в
`multi_cli/plugins/<domain>/<name>/plugin.py`; YAML-манифестов и PyYAML нет.
`MULTI_CLI_PLUGINS` добавляет каталоги внешних Python-плагинов через `:`
(приоритет env > проект `.multi-cli/plugins` > пользователь > builtin);
`MULTI_CLI_NO_PROJECT_PLUGINS=1` — аварийное отключение всех drop-in.

| Домен | Кол-во | Плагины |
|-------|--------|---------|
| `git` | 13 | `status`, `diff`, `log`, `show`, `add`, `commit`, `push`, `stash`, `branch`, `remote`, `blame`, `grep`, `ls-files` |
| `search` | 6 | `grep`, `rg`, `find`, `ls`, `ls-la`, `tree` |
| `read` | 5 | `cat`, `head`, `tail`, `sed`, `nl` |
| `test` | 8 | `pytest`, `pytest-module`, `jest`, `jest-npx`, `go-test`, `cargo-test`, `unittest`, `node-test` |
| `lint` | 6 | `ruff`, `clippy`, `eslint`, `tsc`, `mypy`, `prettier` |
| `build` | 7 | `cargo`, `cargo-build`, `npm-install`, `npm-i`, `npm-run`, `docker-build`, `curl` |
| `pkg` | 3 | `pip-install`, `pip3-install`, `npm-ls` |
| `gh` | 4 | `api`, `pr`, `run`, `run-view` |
| `docker` | 5 | `ps`, `logs`, `kubectl`, `exec`, `compose` |
| `script` | 3 | `python-file`, `bash-file`, `pwsh-file` |
| `php` | 1 | `php` |
| `sys` | 3 | `wc`, `ps`, `diff` |

Диспетчер выбирает самый длинный и точный префикс, поэтому `cargo build` →
`build/cargo-build`, `cargo clippy` → `lint/clippy`, `cargo test` →
`test/cargo-test`, `npm i` → `build/npm-i`, `gh run list` → `gh/run`, `ls -la` →
`search/ls-la`, `python -m pytest` → `test/pytest-module` (wildcard `*`).
Наследование классов заменяет `extends`: `build/npm-i` — отдельный класс с теми
же атрибутами и `transform`, что и `build/npm-install`, но своим `name` и
`argv_prefix`; общие операции git-плагинов — в `git/_base.py`.

## Контракт ответа

Плагин объявляет `answers = <slug>` (закрытый список 6.18; `none` — законное
исключение для content-delivery: `read/*`, `gh/api`, `search/*`, `git/grep`,
`git/ls-files`; `locations` — deprecated). Движок строит канонический ответ
`verdict`/`counts`/`items`/`where` по исходному тексту; `verdict` всегда
попадает в `processing.verdict` (вместе с `processing.counts`, если это dict),
даже если компактнее оказался digest (`answer_kept_digest`), и переносится в
dedup-строки. Порог `where` и лимиты ответа — `answer.*` в конфиге. Неизвестный
slug, неоднозначный формат, несколько или отсутствующий финальный summary —
`skipped_no_answer` + hint с дешёвой альтернативой (6.24). `refuse` и
`skipped_plugin_input` тоже дают такой hint. `caption` плагина публикуется в
`processing.caption` полного row и скрыт в compact. `original`-only и
`on_empty: original` дают `state=original_only` без view.

## Практические следствия для агента

- При отсутствии совпадения с плагином используется generic-обработка.
- Встроенный `git log` может добавить ограничение на число записей: задай нужный
  лимит явно или используй `--raw`, если команда должна выполняться без rewrite.
- Без явного фильтра встроенные `gh pr` и `gh run list` сохраняют текстовые
  строки, поэтому их view может быть большим; `gh run view` обрабатывается
  отдельно.
- Плагин может изменить аргументы и окружение запуска: сверяй `cmd` и
  `cmd_executed`, когда важна точная команда.
- Для всех плагинов raw-каналы и sidecar могут содержать исходные данные и
  секреты.
- Группировка вывода встроенных `grep`/`rg` включается только для однозначного
  формата `file:line:match` при явных `-n`/`-H`; неоднозначные случаи остаются
  без группировки (`search_group_ambiguous`).
- Не включай непроверенные внешние плагины и не изменяй конфиг проекта без
  необходимости.
