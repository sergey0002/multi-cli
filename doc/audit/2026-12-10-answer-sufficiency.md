# Достаточность ответов плагинов

Сгенерировано: `python3 scripts/audit_sufficiency.py`. Проверка 6.20: агент получает решающие факты из row+view и не читает `stdout.path` вслепую и не повторяет команду.

Плагинов: **64**; адверсариальных проверок: **4**; пробелов: **0**.

## Методика

1. Для каждого плагина — репрезентативный вывод команды (успех, пусто, провал, большой вывод).
2. Строка прогоняется через `plugins.process()`; проверяется, что все решающие факты (verdict, счётчики, пути, ошибки, ключевые строки) извлекаются из `row` + `view`.
3. Если view нет, вывод обязан быть коротким — pass-through 4.20 публикует его inline (`stdout.text`).
4. Отдельно — адверсариальные случаи: pipeline скрыл exit code, ошибка только в stderr, очень длинный путь в статусе.
5. 6.37: ссылка `where` не публикуется, если ответ уже содержит все строки источника.

## Матрица достаточности

| Плагин | Состояние | Форма | verdict | view, Б | источник, Б | Решающие факты |
|---|---|---|---|---:|---:|---|
| `test/pytest` | applied | lines | failed | 35 | 35 | ок (адверсариальный) |
| `test/jest` | applied | lines | failed | 19 | 19 | ок (адверсариальный) |
| `build/cargo-build` | applied | lines | failed | 52 | 52 | ок (адверсариальный) |
| `git/status` | applied | lines | ok | 324 | 318 | ок (адверсариальный) |
| `git/status` | applied | lines | ok | 77 | 57 | ок |
| `git/diff` | applied | lines | ok | 54 | 54 | ок |
| `git/log` | applied | lines | ok | 47 | 57 | ок |
| `git/show` | applied | lines | ok | 60 | 62 | ок |
| `git/add` | applied | lines | ok | 29 | 0 | ок |
| `git/commit` | applied | lines | ok | 97 | 97 | ок |
| `git/push` | applied | lines | ok | 16 | 40 | ок |
| `git/stash` | applied | lines | ok | 32 | 32 | ок |
| `git/branch` | applied | lines | ok | 11 | 13 | ок |
| `git/remote` | applied | lines | ok | 41 | 41 | ок |
| `git/blame` | applied | lines | ok | 42 | 42 | ок |
| `test/pytest` | applied | lines | failed | 66 | 66 | ок |
| `test/pytest-module` | applied | lines | failed | 44 | 44 | ок |
| `test/jest` | applied | lines | failed | 49 | 64 | ок |
| `test/jest-npx` | applied | lines | failed | 34 | 34 | ок |
| `test/go-test` | applied | lines | failed | 54 | 54 | ок |
| `test/cargo-test` | applied | lines | failed | 53 | 53 | ок |
| `lint/ruff` | applied | lines | failed | 52 | 44 | ок |
| `lint/eslint` | applied | lines | failed | 56 | 44 | ок |
| `lint/tsc` | applied | lines | failed | 50 | 38 | ок |
| `lint/mypy` | applied | lines | failed | 57 | 45 | ок |
| `lint/prettier` | applied | lines | failed | 16 | 16 | ок |
| `lint/clippy` | applied | lines | failed | 108 | 58 | ок |
| `build/cargo` | applied | lines | ok | 0 | 45 | ок |
| `build/cargo-build` | applied | lines | failed | 105 | 104 | ок |
| `build/curl` | applied | lines | — | 11 | 17 | ок |
| `build/docker-build` | applied | lines | ok | 39 | 39 | ок |
| `build/npm-i` | applied | lines | ok | 23 | 23 | ок |
| `build/npm-install` | applied | lines | ok | 23 | 23 | ок |
| `build/npm-run` | applied | lines | ok | 28 | 28 | ок |
| `pkg/pip-install` | applied | lines | ok | 29 | 29 | ок |
| `pkg/pip3-install` | applied | lines | ok | 29 | 29 | ок |
| `pkg/npm-ls` | applied | lines | ok | 20 | 30 | ок |
| `docker/kubectl` | applied | lines | ok | 27 | 27 | ок |
| `docker/logs` | applied | lines | ok | 48 | 48 | ок |
| `docker/ps` | applied | lines | ok | 28 | 28 | ок |
| `gh/pr` | applied | lines | ok | 34 | 34 | ок |
| `gh/run` | applied | lines | ok | 24 | 24 | ок |
| `gh/run-view` | applied | lines | failed | 26 | 26 | ок |
| `gh/api` | applied | lines | — | 11 | 13 | ок |
| `read/cat` | passthrough_inline | — | — | 0 | 18 | ок |
| `read/head` | passthrough_inline | — | — | 0 | 18 | ок |
| `read/tail` | passthrough_inline | — | — | 0 | 18 | ок |
| `read/sed` | passthrough_inline | — | — | 0 | 18 | ок |
| `read/nl` | passthrough_inline | — | — | 0 | 16 | ок |
| `search/grep` | applied | lines | — | 18 | 18 | ок |
| `search/rg` | applied | lines | — | 18 | 18 | ок |
| `search/find` | passthrough_inline | — | — | 0 | 9 | ок |
| `search/ls` | passthrough_inline | — | — | 0 | 5 | ок |
| `search/ls-la` | applied | lines | ok | 77 | 163 | ок |
| `search/tree` | passthrough_inline | — | — | 0 | 19 | ок |
| `script/python-file` | passthrough_inline | — | ok | 0 | 12 | ок |
| `script/bash-file` | passthrough_inline | — | ok | 0 | 8 | ок |
| `script/pwsh-file` | passthrough_inline | — | ok | 0 | 5 | ок |
| `php` | passthrough_inline | — | ok | 0 | 10 | ок |
| `test/unittest` | applied | answer | failed | 135 | 106 | ок |
| `git/grep` | passthrough_inline | — | — | 0 | 15 | ок |
| `docker/exec` | passthrough_inline | — | ok | 0 | 12 | ок |
| `sys/wc` | applied | lines | ok | 9 | 9 | ок |
| `test/node-test` | applied | lines | failed | 55 | 55 | ок |
| `sys/ps` | passthrough_inline | — | ok | 0 | 26 | ок |
| `docker/compose` | applied | answer | ok | 99 | 106 | ок |
| `sys/diff` | passthrough_inline | — | failed | 0 | 16 | ок |
| `git/ls-files` | passthrough_inline | — | — | 0 | 9 | ок |

## Пробелы

| Плагин | Состояние | Форма | Потерянные факты |
|---|---|---|---|
| — | — | — | пробелов нет |

