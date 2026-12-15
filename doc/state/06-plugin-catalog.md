# 06. Каталог плагинов (64 класса)

Все плагины — Python-классы в `multi_cli/plugins/<domain>/<name>/plugin.py`
(конституция 6.1, план 21 D1). Метаданные — атрибуты класса, обработка —
`transform(doc)`; общая логика — наследование (`git/_base.py`), синонимы
(`pip3 install`, `npm i`, `npx jest`) — отдельные классы с тем же `transform`.
Поведение движка — [05-plugin-engine.md](05-plugin-engine.md). Реестр
проверяется golden-тестом (308 кейсов в 64 файлах, `tests/golden/manifests/*.json`; источник истины — `scripts/gen_plugin_golden.py --check/--update`) и
`tests/ratchet_known_plugins.json`.

Каждый плагин объявляет `caption` (ASCII, ≤80) и `answers` — вопрос из
закрытого списка 6.18 (кроме исключений D4: `read/*`, `gh/api`, `search/*`, `git/grep`, `git/ls-files` —
content delivery). Ответ строит движок (`multi_cli/plugins/_answers.py`) по
`raw_text`/`stderr_text`; он публикуется как `view.format: answer`, только если
не проигрывает digest'у по содержанию (6.20/6.23), иначе остаётся digest.
`on_empty` задан явно у всех плагинов (6.34); `handles_failure`/`streams` — по
матрице плана 22 §4.

Достаточность (6.20) проверяется скриптом `scripts/audit_sufficiency.py`
(отчёт [audit/2026-12-10-answer-sufficiency.md](../audit/2026-12-10-answer-sufficiency.md)):
по репрезентативному выводу каждого плагина решающие факты (verdict, счётчики,
пути, ошибки, ключевые строки) извлекаются из `row` + `view`, без чтения
`stdout.path` и без повтора команды. Ответ обязан объяснять провал (строки
ошибок в `items`), а при pipeline без exit-кода — брать вердикт из строк
`FAIL`/`FAILED`; `verdict` всегда попадает в `processing.verdict`, даже если
компактнее оказался digest. Ссылка `where` не публикуется, когда ответ уже
содержит весь источник (6.37). Для `test/pytest`/`test/pytest-module` счётчики
берутся только из одного финального terminal summary; при нескольких summary
или отсутствии отчёта без failure-заголовков ответ отклоняется
(`skipped_no_answer`, 6.24). Команда с пайпом получает справочный
`pipeline:` hint движка.

Колонки: **prefix** — `argv_prefix`; **поведение** — ключевые атрибуты класса
(`always_view`, `preview`, `defaults`, `env`, `on_empty`, `truncate`,
`handles_failure`) и методы `OutputDoc` внутри `transform` (`keep_lines`,
`remove_lines`, `strip_lines`, `group_by_lines`, `head_tail`, `replace_lines`,
`cut_from_marker`). Имена методов совпадают с прежними операциями one-to-one.

## 1. git (13 + базовый класс)

Общий предок `GitPlugin` (`git/_base.py`): убирает пустые строки и обрезает
строки до `truncate` (по умолчанию 300); классы-наследники меняют атрибуты.

| Плагин | prefix | Поведение |
|--------|--------|-----------|
| `git/status` | `git status` | `always_view`, `preview:false`; defaults `--porcelain=v1 -b` (skip при `--short/--long/--branch/--porcelain/-sb/-s/-b`); `truncate_lines(`0`, `group_by:"^(..)"`; движок сохраняет явный формат |
| `git/diff` | `git diff` | `remove_lines` `^index [0-9a-f]{6,}\.`, `truncate_lines(`300`; lockfile-блоки суммируются (`_git.summarize_lockfiles`); `--check` → `verdict: failed` + items `<path>:<line> trailing whitespace`; `--stat`/`--numstat` → counts `files/insertions/deletions` |
| `git/log` | `git log` | `env GIT_PAGER=cat`; defaults `-n 10` (skip при `-n/--max-count`, вставляется перед операндами); `replace` убирает `<email>`, нормализует `Date:`; `-L A,B:FILE` → item `range=…` в ответе `history` |
| `git/show` | `git show` | `strip_lines`, `remove_lines` index, `head:80`, `tail:20`; `REV:PATH` — content delivery (`content_delivery=True`), ответ `history` не строится |
| `git/add` | `git add` | `on_empty: {policy: message}` — «git add completed (no stdout)»; `truncate_lines(300)` |
| `git/commit` | `git commit` | `strip_lines`, `truncate_lines(`300` |
| `git/push` | `git push` | `keep_lines` (`-> |rejected|error|fatal|Everything|Updates|up-to-date|[new`), `truncate_lines(`300` |
| `git/stash` | `git stash` | `strip_lines`, `truncate_lines(`300` |
| `git/branch` | `git branch` | `strip_lines`, `truncate_lines(`0`, `replace` убирает ведущие пробелы |
| `git/remote` | `git remote` | `strip_lines`, `truncate_lines(`0` (URL — факты) |
| `git/blame` | `git blame` | `truncate_lines(`200` |
| `git/grep` | `git grep` | `answers: none` (D4, list delivery); `group_by:"^([^:]+):"` (`path (N)`), `truncate_lines(`300`; ошибка (exit 2) → digest из stderr |
| `git/ls-files` | `git ls-files` | `answers: none` (D4); путь на строку, cap 300 + маркер `… [N paths omitted]` |

## 2. search (6)

| Плагин | prefix | Поведение |
|--------|--------|-----------|
| `search/grep` | `grep` | `always_view`; `preview_min_lines:120`, `head:100`, `tail:30`; `group_by:"^([^:]+):"`, `truncate_lines(`300`; группировка только для однозначного формата (`_unambiguous_search_groups`); cap 130 строк (100+30) с маркером `lines omitted`; ошибка regex (exit 2) → digest из stderr; контекст `-A/-B/-C` сохраняется вместе с `--` |
| `search/rg` | `rg` | как grep (включая cap 130 и stderr при exit 2) |
| `search/find` | `find` | counts `total/files/dirs` (файлы/каталоги — по `-type`), cap 150 строк (100+50) с маркером `lines omitted`; `permission denied` → `verdict: partial` + строки stderr |
| `search/ls` | `ls` | `preview_min_lines:150`, `head:120`, `tail:30`, `truncate_lines(`240`; при `-l`/`-la` — парсер `ls-la` (dirs/files/links/hidden/bytes) |
| `search/ls-la` | `ls -la` | `answers: inventory`, `streams: both`, `handles_failure: true`; разбор длинного листинга → `entries/dirs/files/links/hidden/bytes/blocks` + компактные имена (каталог `/`, файл с размером, `link -> target`), cap 200 записей с маркером `entries omitted`, ошибки stderr → `verdict: failed` |
| `search/tree` | `tree` | `preview_min_lines:150`, `head:120`, `tail:30`, `truncate_lines(`240` |

## 3. read (5)

| Плагин | prefix | Поведение |
|--------|--------|-----------|
| `read/cat` | `cat` | `preview_min_lines:100`, `head:100`, `tail:20`, `truncate_lines(`300`; однострочный JSON и binary (NUL) не обрезаются по строкам; exit ≠ 0 — digest не строится (stderr + hint `--read`) |
| `read/head` | `head` | `preview_min_lines:100`, `head:100`, `tail:0`, `truncate_lines(`300`; binary и exit ≠ 0 не обрезаются |
| `read/tail` | `tail` | `truncate_lines(`300`; `tail -f`/`--follow` → `refuse` (поток, digest-окно невозможно); binary не обрезается |
| `read/sed` | `sed` | маркеры окна `window: A-B`, `lines: N`, `eof: yes|no`, `next: A+K`; cap 300 строк (250+50) с `omitted: N` и ссылкой на полный вывод; chained `---;` → блоки `window 1`, `window 2` |
| `read/nl` | `nl` | `preview_min_lines:150`, `head:120`, `tail:30`, `truncate_lines(`300` |

## 4. test (8)

| Плагин | prefix | Поведение |
|--------|--------|-----------|
| `test/pytest` | `pytest` | `always_view`; ветка `has(^=+ FAILURES =+)` / `has(^_{5,} .+ _{5,}$)` → `cut_from_marker`; `remove_lines` (`^[.FSEXpP]+$`, пустые, заголовки) |
| `test/pytest-module` | `* -m pytest` | тот же digest, другой префикс (отдельный класс) |
| `test/jest` | `jest` | `always_view`; ветка `has(^FAIL )` → `cut_from_marker`; `remove_lines` (`PASS `, пустые) |
| `test/jest-npx` | `npx jest` | тот же digest, другой префикс (отдельный класс) |
| `test/go-test` | `go test` | `always_view`; ветка `has(^--- FAIL:)` → `cut_from_marker`; `keep_lines` (`ok|FAIL|---|?`) |
| `test/cargo-test` | `cargo test` | `always_view`; ветка `has(^failures:)` → `cut_from_marker`; `remove_lines` (Compiling/Finished/Running/пустые) |
| `test/unittest` | `* -m unittest` | `answers: verdict_failures`, `handles_failure`; `has(^(FAIL|ERROR):)` → `cut_from_marker`; ответ: `passed/failed/skipped/errors` из `Ran N`/`FAILED (...)`, items — `FAIL:`/`ERROR:` + traceback head |
| `test/node-test` | `node --test` | `answers: verdict_failures`, `handles_failure`; TAP/spec/dot: `has(^not ok )` → `cut_from_marker`, dot-прогресс убирается; ответ: `# pass/# fail/# skipped` + items `not ok`/diagnostic |

## 5. lint (6)

| Плагин | prefix | Поведение |
|--------|--------|-----------|
| `lint/ruff` | `ruff` | `always_view`; `group_by:"^([^:]+):"`, `truncate_lines(`300` |
| `lint/clippy` | `cargo clippy` | тот же digest, другой префикс (отдельный класс) |
| `lint/eslint` | `eslint` | `always_view`; `group_by` по файлу (`^\S+\.[cm]?[jt]sx?`), `truncate_lines(`300` |
| `lint/tsc` | `tsc` | `always_view`; `group_by:"^([^:(]+)\("`, `truncate_lines(`300` |
| `lint/mypy` | `mypy` | `always_view`; `group_by:"^([^:]+):"`, `truncate_lines(`300` |
| `lint/prettier` | `prettier` | `always_view`; `remove_lines` (`Checking formatting`, пустые) |

## 6. build_ops (7)

| Плагин | prefix | Поведение |
|--------|--------|-----------|
| `build/cargo` | `cargo` | `remove_lines` (Compiling/Finished/пустые) |
| `build/cargo-build` | `cargo build` | `always_view`; ветка `has(^error(\[|:|s))` → `cut_from_marker`; `remove_lines` progress |
| `build/npm-install` | `npm install` | `always_view`; `noise_lines:[]`; defaults `--no-audit --no-fund --loglevel=error`; `remove_lines` (`^npm WARN`, пустые) |
| `build/npm-i` | `npm i` | тот же digest, другой префикс (отдельный класс) |
| `build/npm-run` | `npm run` | `always_view`; `remove_lines` (`^npm WARN`, пустые) |
| `build/docker-build` | `docker build` | `always_view`; `keep_lines` (`^Successfully`, `ERROR/error`, `#…DONE`) |
| `build/curl` | `curl` | defaults `-sS` (skip при `-s/-sS/--silent/--verbose/-v`) |

## 7. pkg (3)

| Плагин | prefix | Поведение |
|--------|--------|-----------|
| `pkg/pip-install` | `pip install` | `always_view`; `remove_lines` (пустые, `Requirement already satisfied`) |
| `pkg/pip3-install` | `pip3 install` | тот же digest, другой префикс (отдельный класс) |
| `pkg/npm-ls` | `npm ls` | `always_view`; `remove_lines` пустые; `replace` убирает символы дерева (`├└─`, `│`) |

## 8. gh (4)

| Плагин | prefix | Поведение |
|--------|--------|-----------|
| `gh/api` | `gh api` | только hint; JSON компактизируется generic-стадией |
| `gh/pr` | `gh pr` | `always_view`; `keep_lines` (номера/статусы/заголовки), `truncate_lines(`240`; движок сохраняет строки целиком |
| `gh/run` | `gh run list` | `always_view`, `preview:false`, `noise_lines:[]` (все запуски сохраняются, по решению пользователя) |
| `gh/run-view` | `gh run view` | `answers: inventory`; status/digest view |

## 9. docker (5)

| Плагин | prefix | Поведение |
|--------|--------|-----------|
| `docker/ps` | `docker ps` | `always_view`; `remove_lines` пустые; `truncate_lines(`240` |
| `docker/logs` | `docker logs` | `always_view`; `truncate_lines(`300`; `remove_lines` пустые |
| `docker/kubectl` | `kubectl` | `always_view`; `remove_lines` пустые; `truncate_lines(`240` |
| `docker/exec` | `docker exec` | `answers: inventory`, `handles_failure`; digest `container=<name> exit=<code> lines=<N> errors=<M>` + stdout tail 80+20 + stderr tail 20; успех с выводом — content delivery (digest остаётся), ошибка/пусто — ответ `failed`/`empty` |
| `docker/compose` | `docker compose` | `answers: inventory`, `handles_failure`; parse `Container <name> <State>`/таблица `ps` → counts `services/started/failed`, items `service=<name> state=<state>`; логи без состояний — content delivery |

## 10. script и php (4)

| Плагин | prefix | Поведение |
|--------|--------|-----------|
| `script/python-file` | `python3 *` | `answers: script_result`, `handles_failure`; digest `lines: N errors: M` + head 100/tail 20 (`_script_base.script_digest`); `-c`/`-m` не матчатся |
| `script/bash-file` | `bash *` | то же для `bash` (`-c` исключён) |
| `script/pwsh-file` | `pwsh *` | то же для `pwsh` (требуется `-File`) |
| `php` | `php` | то же для `php` |

## 11. sys (3)

| Плагин | prefix | Поведение |
|--------|--------|-----------|
| `sys/wc` | `wc` | `answers: inventory`; parse `LINES WORDS BYTES FILE`/`LINES FILE`, counts `files/lines/words/bytes`, items `file=… lines=… words=… bytes=…`; >20 файлов — топ-20 + `omitted` + `where` |
| `sys/ps` | `ps` | `answers: inventory`, `handles_failure: false`; digest — таблица с cap 50 строк и маркером; ответ `processes=N`, items top-20 `pid=… cpu=… mem=… cmd=…` |
| `sys/diff` | `diff` | `answers: inventory`, `handles_failure: false` (exit 1 — норма); digest `hunks=N added=M deleted=K` + diff; различия — content delivery, одинаковы — `verdict: empty`, exit 2 — `verdict: failed` |

## 12. Разрешение неоднозначных префиксов

Диспетчер (`_pyplugin.match`) выбирает самый длинный и точный префикс
(`len(argv_prefix)` + число точных совпадений, при равенстве — меньшее `name`), поэтому:

- `cargo build` → `build/cargo-build` (2 токена), а не `build/cargo` (1);
- `cargo clippy` → `lint/clippy`; `cargo test` → `test/cargo-test`;
- `npm i` → `build/npm-i`; `npm install` → `build/npm-install`;
- `gh run list` → `gh/run`, `gh run view` → `gh/run-view`;
- `python -m pytest`/`python3 -m pytest` → `test/pytest-module` (wildcard `*`).

Наследование классов заменяет `extends`: `build/npm-i` — отдельный класс с теми же
атрибутами и `transform`, что и `build/npm-install`, но своим `name` и
`argv_prefix`; общие операции git-плагинов — в `git/_base.py`.

## 13. Каналы и особенности

- `always_view` — view публикуется даже если он не меньше оригинала (ratio-gate
  пропускается через `_explicit_view`).
- `preview:false` — превью не применяется (сохраняются все строки; пути/запуски —
  факты).
- `noise_lines:[]` — переопределяет глобальный список шума.
- `on_empty` — политика 6.34 (`ok|warn|error|original|message`), применяется
  только при успешной команде без вывода; `error` даёт `verdict: failed` и
  `state=empty_error`, exit не меняется.
- Ошибки/тесты: для `test/*, lint/*, build/*, pkg/*` движок всегда пишет
  errors-sidecar (даже пустой).

## Как проверить по коду

```bash
PYTHONPATH=$PWD python3 - <<'EOF'
from multi_cli.plugins import _dispatch, _pyplugin
_pyplugin._ensure_loaded()
print(len(_pyplugin.PLUGINS))
for cmd in ["git status","cargo build","cargo clippy","cargo test","npm i",
            "gh run list","gh run view","python3 -m pytest"]:
    argv = tuple(_dispatch.normalize_tokens(_dispatch.tokenize(cmd)))
    cls = _pyplugin.match(argv)
    print(cmd, '->', cls.name if cls else None)
EOF
# все плагины и их префиксы:
for f in $(git ls-files 'multi_cli/plugins/*/*/plugin.py'); do echo "== $f"; grep -n 'name = \|argv_prefix' "$f"; done
```