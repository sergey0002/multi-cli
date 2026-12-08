# 06. Каталог плагинов (51 манифест)

Все плагины объявлены YAML-манифестами в `multi_cli/plugins/<domain>/manifests/*.yml`.
Логики в `__init__.py` доменов нет — поведение задаётся манифестом и движком
([05-plugin-engine.md](05-plugin-engine.md)). Итого **51** манифест
(проверяется тестом `test_ratchet.py::test_manifest_golden_tests` и
`tests/ratchet_known_plugins.json`).

Колонки: **prefix** — `match.argv_prefix`; **поведение** — ключевые поля
(`always_view`, `preview`, `defaults`, `line_ops`, `state_machine`, `env`,
`on_empty`). Все манифесты, кроме `_parent`, содержат golden-`tests`, которые
исполняются движком.

## 1. git (12)

| Плагин | prefix | Поведение |
|--------|--------|-----------|
| `git/_parent` | `__never_match__` | базовый родитель: `strip_lines_matching:["^$"]`, `truncate_line_at:300`; подключается через `extends` |
| `git/status` | `git status` | `always_view`, `preview:false`; defaults `--porcelain=v1 -b` (skip при `--short/--long/--branch/--porcelain/-sb/-s/-b`); `truncate_line_at:0`, `group_by:"^(..)"`; движок сохраняет явный формат |
| `git/diff` | `git diff` | `remove_lines` `^index [0-9a-f]{6,}\.`, `truncate_line_at:300`; lockfile-блоки суммируются (`_git.summarize_lockfiles`) |
| `git/log` | `git log` | `env GIT_PAGER=cat`; defaults `-n 10` (skip при `-n/--max-count`, вставляется перед операндами); `replace` убирает `<email>`, нормализует `Date:` |
| `git/show` | `git show` | `strip_lines_matching`, `remove_lines` index, `head:80`, `tail:20` |
| `git/add` | `git add` | `on_empty:"git add completed (no stdout)"`; `truncate_line_at:300` |
| `git/commit` | `git commit` | `strip_lines_matching`, `truncate_line_at:300` |
| `git/push` | `git push` | `keep_lines` (`-> |rejected|error|fatal|Everything|Updates|up-to-date|[new`), `truncate_line_at:300` |
| `git/stash` | `git stash` | `strip_lines_matching`, `truncate_line_at:300` |
| `git/branch` | `git branch` | `strip_lines_matching`, `truncate_line_at:0`, `replace` убирает ведущие пробелы |
| `git/remote` | `git remote` | `strip_lines_matching`, `truncate_line_at:0` (URL — факты) |
| `git/blame` | `git blame` | `truncate_line_at:200` |

## 2. search (5)

| Плагин | prefix | Поведение |
|--------|--------|-----------|
| `search/grep` | `grep` | `always_view`; `preview_min_lines:120`, `head:100`, `tail:30`; `group_by:"^([^:]+):"`, `truncate_line_at:300`; группировка только для однозначного формата (`_unambiguous_search_groups`) |
| `search/rg` | `rg` | как grep |
| `search/find` | `find` | `preview_min_lines:150`, `head:120`, `tail:30`, `truncate_line_at:240` |
| `search/ls` | `ls` | `preview_min_lines:150`, `head:120`, `tail:30`, `truncate_line_at:240` |
| `search/tree` | `tree` | `preview_min_lines:150`, `head:120`, `tail:30`, `truncate_line_at:240` |

## 3. read (5)

| Плагин | prefix | Поведение |
|--------|--------|-----------|
| `read/cat` | `cat` | `preview_min_lines:100`, `head:100`, `tail:20`, `truncate_line_at:300`; однострочный JSON не обрезается |
| `read/head` | `head` | `preview_min_lines:100`, `head:100`, `tail:0`, `truncate_line_at:300` |
| `read/tail` | `tail` | `truncate_line_at:300` |
| `read/sed` | `sed` | `truncate_line_at:300` |
| `read/nl` | `nl` | `preview_min_lines:150`, `head:120`, `tail:30`, `truncate_line_at:300` |

## 4. test (6)

| Плагин | prefix | Поведение |
|--------|--------|-----------|
| `test/pytest` | `pytest` | `always_view`; `state_machine` по `^=+ FAILURES =+` и `^_{5,} .+ _{5,}$` → `from_marker`; `remove_lines` (`^[.FSEXpP]+$`, пустые, заголовки) |
| `test/pytest-module` | `* -m pytest` | `extends test/pytest` |
| `test/jest` | `jest` | `always_view`; `state_machine` по `^FAIL `; `remove_lines` (`PASS `, пустые) |
| `test/jest-npx` | `npx jest` | `extends test/jest` |
| `test/go-test` | `go test` | `always_view`; `state_machine` по `^--- FAIL:`; `keep_lines` (`ok|FAIL|---|?`) |
| `test/cargo-test` | `cargo test` | `always_view`; `state_machine` по `^failures:`; `remove_lines` (Compiling/Finished/Running/пустые) |

## 5. lint (6)

| Плагин | prefix | Поведение |
|--------|--------|-----------|
| `lint/ruff` | `ruff` | `always_view`; `group_by:"^([^:]+):"`, `truncate_line_at:300` |
| `lint/clippy` | `cargo clippy` | `extends lint/ruff` |
| `lint/eslint` | `eslint` | `always_view`; `group_by` по файлу (`^\S+\.[cm]?[jt]sx?`), `truncate_line_at:300` |
| `lint/tsc` | `tsc` | `always_view`; `group_by:"^([^:(]+)\("`, `truncate_line_at:300` |
| `lint/mypy` | `mypy` | `always_view`; `group_by:"^([^:]+):"`, `truncate_line_at:300` |
| `lint/prettier` | `prettier` | `always_view`; `remove_lines` (`Checking formatting`, пустые) |

## 6. build_ops (7)

| Плагин | prefix | Поведение |
|--------|--------|-----------|
| `build/cargo` | `cargo` | `remove_lines` (Compiling/Finished/пустые) |
| `build/cargo-build` | `cargo build` | `always_view`; `state_machine` по `^error(\[|:|s)` → `from_marker:^error`; `remove_lines` progress |
| `build/npm-install` | `npm install` | `always_view`; `noise_lines:[]`; defaults `--no-audit --no-fund --loglevel=error`; `remove_lines` (`^npm WARN`, пустые) |
| `build/npm-i` | `npm i` | `extends build/npm-install` |
| `build/npm-run` | `npm run` | `always_view`; `remove_lines` (`^npm WARN`, пустые) |
| `build/docker-build` | `docker build` | `always_view`; `keep_lines` (`^Successfully`, `ERROR/error`, `#…DONE`) |
| `build/curl` | `curl` | defaults `-sS` (skip при `-s/-sS/--silent/--verbose/-v`) |

## 7. pkg (3)

| Плагин | prefix | Поведение |
|--------|--------|-----------|
| `pkg/pip-install` | `pip install` | `always_view`; `remove_lines` (пустые, `Requirement already satisfied`) |
| `pkg/pip3-install` | `pip3 install` | `extends pkg/pip-install` |
| `pkg/npm-ls` | `npm ls` | `always_view`; `remove_lines` пустые; `replace` убирает символы дерева (`├└─`, `│`) |

## 8. gh (4)

| Плагин | prefix | Поведение |
|--------|--------|-----------|
| `gh/api` | `gh api` | только hint; JSON компактизируется generic-стадией |
| `gh/pr` | `gh pr` | `always_view`; `keep_lines` (номера/статусы/заголовки), `truncate_line_at:240`; движок сохраняет строки целиком |
| `gh/run` | `gh run list` | `always_view`, `preview:false`, `noise_lines:[]` (все запуски сохраняются, по решению пользователя) |
| `gh/run-view` | `gh run view` | только hint (это не список) |

## 9. docker (3)

| Плагин | prefix | Поведение |
|--------|--------|-----------|
| `docker/ps` | `docker ps` | `always_view`; `remove_lines` пустые; `truncate_line_at:240` |
| `docker/logs` | `docker logs` | `always_view`; `truncate_line_at:300`; `remove_lines` пустые |
| `docker/kubectl` | `kubectl` | `always_view`; `remove_lines` пустые; `truncate_line_at:240` |

## 10. Разрешение неоднозначных префиксов

Диспетчер выбирает самый длинный и точный префикс (`_dispatch.match_manifest`,
`specificity*100+exact`), поэтому:

- `cargo build` → `build/cargo-build` (2 токена), а не `build/cargo` (1);
- `cargo clippy` → `lint/clippy`; `cargo test` → `test/cargo-test`;
- `npm i` → `build/npm-i` (extends npm-install); `npm install` → `build/npm-install`;
- `gh run list` → `gh/run`, `gh run view` → `gh/run-view`;
- `python -m pytest`/`python3 -m pytest` → `test/pytest-module` (wildcard `*`).

`extends` выполняет deep-merge родителя: например `build/npm-i` наследует все поля
`build/npm-install`, меняя только `name` и `match`.

## 11. Каналы и особенности

- `always_view` — view публикуется даже если он не меньше оригинала (ratio-gate
  пропускается через `_explicit_view`).
- `preview:false` — превью не применяется (сохраняются все строки; пути/запуски —
  факты).
- `noise_lines:[]` — переопределяет глобальный список шума.
- `on_empty` — подставляется только при успешной команде без вывода.
- Ошибки/тесты: для `test/*, lint/*, build/*, pkg/*` движок всегда пишет
  errors-sidecar (даже пустой).

## Как проверить по коду

```bash
PYTHONPATH=$PWD python3 - <<'PY'
from multi_cli.plugins import load_manifests, match_manifest
ms=load_manifests()
print(len(ms))
for cmd in ["git status","cargo build","cargo clippy","cargo test","npm i",
            "gh run list","gh run view","python3 -m pytest"]:
    m,_=match_manifest(cmd, ms); print(cmd,'->',m['name'] if m else None)
PY
# все манифесты и их префиксы:
for f in $(git ls-files 'multi_cli/plugins/*/manifests/*.yml'); do echo "== $f"; grep -n '^name:\|argv_prefix' "$f"; done
```