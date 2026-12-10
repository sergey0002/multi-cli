# Ассортимент v0 (план 21 E3)

Сгенерировано: `python scripts/plugin_assortment.py` (2026-12-09).
Реестр: `research/plugin-assortment.json` (50 встроенных классов + 10 Tier A +
16 Tier B кандидатов). База — бенчмарк, ratchet-инвентаризация и
`research/06-plugin-candidates.md`; **истории Kilo нет**, поэтому рейтинг
помечен уверенностью и подлежит пересборке на checkpoint E5.

Атрибуты — минимальный набор, покрывающий 95% массы приоритета:
`always_view`, `truncate`, `handles_failure`, `on_empty`, `defaults` — то есть
все кандидаты v0 реализуются существующими механизмами движка, новых
механизмов не требуется.


Рейтинг детерминирован: `priority = 100 * (0.45*impact + 0.30*volume + 0.15*spread - 0.05*risk - 0.05*size)`.
Атрибуты: жадный set-cover до 95% массы приоритета.

## 1. Кандидаты

| # | Плагин | Статус | Приоритет | Уверенность | impact | volume | spread | risk | size | Атрибуты |
|---|---|---|---:|---|---:|---:|---:|---:|---:|---|
| 1 | `git/diff` | builtin | 73.4 | high | 0.958 | 1.0 | 0.25 | 0.5 | 0.2 | truncate |
| 2 | `git/push` | builtin | 70.9 | high | 0.903 | 1.0 | 0.25 | 0.5 | 0.2 | truncate |
| 3 | `test/vitest` | tier-a | 68.5 | medium | 0.8 | 1.0 | 0.5 | 0.5 | 0.5 | handles_failure, on_empty |
| 4 | `test/npm-test` | tier-a | 61.1 | medium | 0.72 | 1.0 | 0.25 | 0.5 | 0.5 | handles_failure |
| 5 | `git/ls-files` | tier-a | 58.0 | medium | 0.65 | 1.0 | 0.25 | 0.5 | 0.5 | truncate |
| 6 | `lint/shellcheck` | tier-a | 58.0 | medium | 0.65 | 1.0 | 0.25 | 0.5 | 0.5 | always_view |
| 7 | `sys/diff` | tier-a | 58.0 | medium | 0.65 | 1.0 | 0.25 | 0.5 | 0.5 | truncate |
| 8 | `git/reflog` | tier-a | 57.2 | medium | 0.55 | 1.0 | 0.5 | 0.5 | 0.5 | defaults, env |
| 9 | `pkg/pip-install` | builtin | 56.0 | high | 0.973 | 0.4 | 0.25 | 0.5 | 0.2 | always_view |
| 10 | `pkg/pip3-install` | builtin | 56.0 | high | 0.973 | 0.4 | 0.25 | 0.5 | 0.2 | always_view |
| 11 | `build/npm-i` | builtin | 54.8 | high | 0.996 | 0.2 | 0.5 | 0.5 | 0.2 | always_view, defaults |
| 12 | `build/npm-install` | builtin | 54.8 | high | 0.996 | 0.2 | 0.5 | 0.5 | 0.2 | always_view, defaults |
| 13 | `git/log` | builtin | 54.1 | high | 0.364 | 1.0 | 0.75 | 0.5 | 0.2 | defaults, env, truncate |
| 14 | `generic/shell-error` | tier-a | 53.5 | medium | 0.55 | 1.0 | 0.25 | 0.5 | 0.5 | handles_failure |
| 15 | `build/make` | tier-a | 51.2 | medium | 0.5 | 1.0 | 0.25 | 0.5 | 0.5 | handles_failure |
| 16 | `build/docker-build` | builtin | 50.2 | high | 0.976 | 0.2 | 0.25 | 0.5 | 0.2 | always_view |
| 17 | `build/npm-run` | builtin | 49.9 | high | 0.97 | 0.2 | 0.25 | 0.5 | 0.2 | always_view |
| 18 | `git/grep` | tier-a | 49.7 | medium | 0.55 | 1.0 | 0.0 | 0.5 | 0.5 | — |
| 19 | `test/go-test` | builtin | 49.7 | high | 0.832 | 0.4 | 0.25 | 0.5 | 0.2 | always_view |
| 20 | `script/python` | tier-a | 49.0 | medium | 0.45 | 1.0 | 0.25 | 0.5 | 0.5 | on_empty |
| 21 | `test/jest` | builtin | 46.6 | high | 0.763 | 0.4 | 0.25 | 0.5 | 0.2 | always_view |
| 22 | `test/jest-npx` | builtin | 46.0 | high | 0.751 | 0.4 | 0.25 | 0.5 | 0.2 | always_view |
| 23 | `lint/golangci-lint` | tier-b | 44.5 | medium | 0.55 | 0.7 | 0.25 | 0.5 | 0.5 | always_view |
| 24 | `test/phpunit` | tier-b | 44.5 | medium | 0.55 | 0.7 | 0.25 | 0.5 | 0.5 | handles_failure |
| 25 | `test/cargo-test` | builtin | 44.0 | high | 0.705 | 0.4 | 0.25 | 0.5 | 0.2 | always_view |
| 26 | `lint/ruff` | builtin | 41.1 | high | 0.641 | 0.4 | 0.25 | 0.5 | 0.2 | always_view |
| 27 | `build/gradle` | tier-b | 40.0 | medium | 0.45 | 0.7 | 0.25 | 0.5 | 0.5 | handles_failure |
| 28 | `lint/phpstan` | tier-b | 40.0 | medium | 0.45 | 0.7 | 0.25 | 0.5 | 0.5 | always_view |
| 29 | `lint/pylint` | tier-b | 40.0 | medium | 0.45 | 0.7 | 0.25 | 0.5 | 0.5 | always_view |
| 30 | `lint/rubocop` | tier-b | 40.0 | medium | 0.45 | 0.7 | 0.25 | 0.5 | 0.5 | always_view |
| 31 | `pkg/uv` | tier-b | 40.0 | medium | 0.45 | 0.7 | 0.25 | 0.5 | 0.5 | on_empty |
| 32 | `search/grep` | builtin | 38.1 | high | 0.708 | 0.2 | 0.25 | 0.5 | 0.2 | always_view |
| 33 | `test/dotnet-test` | tier-b | 36.2 | medium | 0.45 | 0.7 | 0.0 | 0.5 | 0.5 | — |
| 34 | `test/unittest` | tier-b | 36.2 | medium | 0.45 | 0.7 | 0.0 | 0.5 | 0.5 | — |
| 35 | `gh/issue` | tier-b | 35.5 | medium | 0.35 | 0.7 | 0.25 | 0.5 | 0.5 | attributes |
| 36 | `lint/black` | tier-b | 35.5 | medium | 0.35 | 0.7 | 0.25 | 0.5 | 0.5 | on_empty |
| 37 | `build/go-build` | tier-b | 34.0 | medium | 0.4 | 0.7 | 0.0 | 0.5 | 0.5 | — |
| 38 | `git/add` | builtin | 34.0 | low | 0.0 | 1.0 | 0.5 | 0.5 | 0.2 | on_empty, truncate |
| 39 | `git/status` | builtin | 34.0 | high | 0.0 | 1.0 | 0.5 | 0.5 | 0.2 | always_view, defaults |
| 40 | `search/fd` | tier-b | 34.0 | medium | 0.4 | 0.7 | 0.0 | 0.5 | 0.5 | — |
| 41 | `docker/compose` | tier-b | 31.7 | medium | 0.35 | 0.7 | 0.0 | 0.5 | 0.5 | — |
| 42 | `git/branch` | builtin | 31.5 | high | 0.111 | 1.0 | 0.0 | 0.5 | 0.2 | — |
| 43 | `git/blame` | builtin | 30.2 | high | 0.0 | 1.0 | 0.25 | 0.5 | 0.2 | truncate |
| 44 | `git/commit` | builtin | 30.2 | high | 0.0 | 1.0 | 0.25 | 0.5 | 0.2 | truncate |
| 45 | `git/show` | builtin | 30.2 | high | 0.0 | 1.0 | 0.25 | 0.5 | 0.2 | truncate |
| 46 | `git/stash` | builtin | 30.2 | high | 0.0 | 1.0 | 0.25 | 0.5 | 0.2 | truncate |
| 47 | `data/jq` | tier-b | 29.5 | medium | 0.3 | 0.7 | 0.0 | 0.5 | 0.5 | — |
| 48 | `git/worktree` | tier-b | 29.5 | medium | 0.3 | 0.7 | 0.0 | 0.5 | 0.5 | — |
| 49 | `test/pytest` | builtin | 28.9 | high | 0.371 | 0.4 | 0.25 | 0.5 | 0.2 | always_view |
| 50 | `test/pytest-module` | builtin | 28.9 | high | 0.371 | 0.4 | 0.25 | 0.5 | 0.2 | always_view |
| 51 | `gh/pr` | builtin | 27.4 | high | 0.336 | 0.4 | 0.25 | 0.5 | 0.2 | always_view |
| 52 | `read/cat` | builtin | 26.8 | high | 0.406 | 0.4 | 0.0 | 0.5 | 0.2 | — |
| 53 | `git/remote` | builtin | 26.5 | high | 0.0 | 1.0 | 0.0 | 0.5 | 0.2 | — |
| 54 | `read/head` | builtin | 26.3 | high | 0.395 | 0.4 | 0.0 | 0.5 | 0.2 | — |
| 55 | `pkg/npm-ls` | builtin | 24.8 | high | 0.278 | 0.4 | 0.25 | 0.5 | 0.2 | always_view |
| 56 | `read/nl` | builtin | 24.1 | high | 0.346 | 0.4 | 0.0 | 0.5 | 0.2 | — |
| 57 | `read/sed` | builtin | 24.0 | high | 0.345 | 0.4 | 0.0 | 0.5 | 0.2 | — |
| 58 | `read/tail` | builtin | 24.0 | high | 0.345 | 0.4 | 0.0 | 0.5 | 0.2 | — |
| 59 | `lint/prettier` | builtin | 23.4 | high | 0.247 | 0.4 | 0.25 | 0.5 | 0.2 | always_view |
| 60 | `build/curl` | builtin | 22.2 | high | 0.355 | 0.2 | 0.25 | 0.5 | 0.2 | defaults |
| 61 | `gh/api` | builtin | 19.5 | high | 0.244 | 0.4 | 0.0 | 0.5 | 0.2 | — |
| 62 | `search/tree` | builtin | 18.1 | high | 0.346 | 0.2 | 0.0 | 0.5 | 0.2 | — |
| 63 | `search/find` | builtin | 17.9 | high | 0.343 | 0.2 | 0.0 | 0.5 | 0.2 | — |
| 64 | `search/ls` | builtin | 17.8 | high | 0.341 | 0.2 | 0.0 | 0.5 | 0.2 | — |
| 65 | `docker/kubectl` | builtin | 12.2 | high | 0.0 | 0.4 | 0.25 | 0.5 | 0.2 | always_view |
| 66 | `docker/logs` | builtin | 12.2 | high | 0.0 | 0.4 | 0.25 | 0.5 | 0.2 | always_view |
| 67 | `docker/ps` | builtin | 12.2 | high | 0.0 | 0.4 | 0.25 | 0.5 | 0.2 | always_view |
| 68 | `gh/run` | builtin | 12.2 | high | 0.0 | 0.4 | 0.25 | 0.5 | 0.2 | always_view |
| 69 | `lint/clippy` | builtin | 12.2 | high | 0.0 | 0.4 | 0.25 | 0.5 | 0.2 | always_view |
| 70 | `lint/eslint` | builtin | 12.2 | high | 0.0 | 0.4 | 0.25 | 0.5 | 0.2 | always_view |
| 71 | `lint/mypy` | builtin | 12.2 | high | 0.0 | 0.4 | 0.25 | 0.5 | 0.2 | always_view |
| 72 | `lint/tsc` | builtin | 12.2 | high | 0.0 | 0.4 | 0.25 | 0.5 | 0.2 | always_view |
| 73 | `gh/run-view` | builtin | 8.5 | high | 0.0 | 0.4 | 0.0 | 0.5 | 0.2 | — |
| 74 | `build/cargo-build` | builtin | 6.2 | high | 0.0 | 0.2 | 0.25 | 0.5 | 0.2 | always_view |
| 75 | `search/rg` | builtin | 6.2 | high | 0.0 | 0.2 | 0.25 | 0.5 | 0.2 | always_view |
| 76 | `build/cargo` | builtin | 2.5 | high | 0.0 | 0.2 | 0.0 | 0.5 | 0.2 | — |

## 2. Атрибуты (порядок реализации)

| Атрибут | Покрытая масса | Кандидаты |
|---|---:|---|
| `always_view` | 1087.1 | `build/cargo-build`, `build/docker-build`, `build/npm-i`, `build/npm-install`, `build/npm-run`, `docker/kubectl`, `docker/logs`, `docker/ps`, `gh/pr`, `gh/run`, `git/status`, `lint/clippy`, `lint/eslint`, `lint/golangci-lint`, `lint/mypy`, `lint/phpstan`, `lint/prettier`, `lint/pylint`, `lint/rubocop`, `lint/ruff`, `lint/shellcheck`, `lint/tsc`, `pkg/npm-ls`, `pkg/pip-install`, `pkg/pip3-install`, `search/grep`, `search/rg`, `test/cargo-test`, `test/go-test`, `test/jest`, `test/jest-npx`, `test/pytest`, `test/pytest-module` |
| `truncate` | 469.2 | `git/add`, `git/blame`, `git/commit`, `git/diff`, `git/log`, `git/ls-files`, `git/push`, `git/show`, `git/stash`, `sys/diff` |
| `handles_failure` | 318.8 | `build/gradle`, `build/make`, `generic/shell-error`, `test/npm-test`, `test/phpunit`, `test/vitest` |
| `on_empty` | 124.5 | `lint/black`, `pkg/uv`, `script/python` |
| `defaults` | 79.4 | `build/curl`, `git/reflog` |

## 3. Доверие

- `high` — есть ratchet-замер экономии на фикстуре;
- `medium` — Tier A/B с оценкой из `research/06-plugin-candidates.md`;
- `low` — только совпадение по семейству (Kilo-истории нет).

