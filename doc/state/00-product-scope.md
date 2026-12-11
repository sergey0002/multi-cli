# 00. Продукт, границы и принятые решения

## Что это
`multi-cli` — детерминированный менеджер CLI для агента: пакетный запуск
команд/чтений (`multi-exec`), пакетный поиск (`multi-search`), сжатие вывода
плагинами, spill-хранение полного вывода, дедуп, метрики и A/B-бенчмарк.

## Принятые решения (реализованы в коде)
- **Полный каталог плагинов:** git, search, read, test, lint, build, pkg, gh,
  docker, script, php, sys, generic. Всего 64 Python-класса — см.
  [06-plugin-catalog.md](06-plugin-catalog.md).
- **Перезапись команд — только консервативные дефолты** из атрибутов класса плагина, с отчётом
  `cmd` vs `cmd_executed` и `processing.applied`; opt-in-флаги учитываются
  (`_pre.rewrite`).
- **Пять страховок:**
  1. fail-open — исключение плагина → оригинал, `state=failed_fail_open`,
     запись в `errlog` ([05-plugin-engine.md](05-plugin-engine.md));
  2. safe-list — маркеры агентов и секреты переводят обработку в `protected`;
  3. never-worse/ratio-gate — view публикуется только при экономии ≥
     `ratio_gate` (0.9), кроме явных исключений;
  4. golden-ratchet — `tests/test_ratchet.py` + сэмплы;
  5. метрики — `_meta.plugins`, `_meta.gain`, файлы
     `cli-results/_metrics/YYYY-MM-DD.jsonl` и отчёт `multi-metrics`
     ([07-storage-dedup-metrics.md](07-storage-dedup-metrics.md)).
- **Справочная информация для агента** — `hints.json` + политика пакетных
  вызовов [12-agent-usage.md](12-agent-usage.md).
- **Полный вывод всегда достижим:** spill-пути, `--expand`, `--raw`,
  `--detail full`.

## Жёсткая граница (вне scope)
Никаких моделей/эмбеддингов/tree-sitter/LSP/прокси/сетевых зависимостей. В коде
допустимы только regex, счётчики, строки, файлы, sha256, stdlib Python + `rg`
(+ опциональный `tiktoken` из extra `multi-cli[tokens]` для точного счёта
токенов). Поиск — regex + BM25 ([08-symbols-rerank.md](08-symbols-rerank.md));
символы — regex-паттерны ([08-symbols-rerank.md](08-symbols-rerank.md)), без AST.

## Критерий успеха
Главный показатель — `cost_per_success` в A/B-бенче, а не процент сжатия.
Методология и отчёты: [../../benchmark/README.md](../../benchmark/README.md).

## Каталог (реализован)
| Домен | Команды |
|-------|---------|
| git | status, diff, log, show, add, commit, push, stash, branch, remote, blame, grep, ls-files |
| search | grep, rg, find, ls, ls-la, tree |
| read | cat, head, tail, sed, nl |
| test | pytest(+module), jest(+npx), go test, cargo test, unittest, node-test |
| lint | ruff, clippy, eslint, tsc, mypy, prettier |
| build | cargo, cargo build, npm install/i/run, docker build, curl |
| pkg | npm ls, pip install, pip3 install |
| gh | api, pr, run, run view |
| docker | ps, logs, kubectl, exec, compose |
| script | python-file, bash-file, pwsh-file |
| php | php |
| sys | wc, ps, diff |
| generic | всё остальное (ANSI, шум, JSON compact, preview) |

Полные детали поведения — в [06-plugin-catalog.md](06-plugin-catalog.md).