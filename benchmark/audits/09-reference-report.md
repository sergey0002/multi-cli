# 09. Отчёт subprocess-проверки справочника

Запуск: `python scripts/smoke_reference.py` (тем же Python, где установлены зависимости).
Каждый пункт — отдельный процесс CLI; рабочие файлы и spill в временном каталоге.
PASS означает выполнение приведённого условия, а не доказательство всех комбинаций.
SKIP означает, что бинарник отсутствует: поведение соответствующего плагина на реальном инструменте не проверено.

| Пункт | Проверка | Результат | Детали |
|---|---|---|---|
| A1 | help | PASS | rc=0 |
| A2 | cmd | PASS | rc=0 |
| A3 | batch | PASS | rc=0 |
| A4 | raw | PASS | rc=0 |
| A5 | detail meta/preview/full | PASS | 3 режима |
| A6 | detail bad | PASS | rc=2 |
| A7 | timeout | PASS | rc=1 |
| A8 | input | PASS | rc=0 |
| A9 | mode sequential | PASS | rc=0 |
| A10 | gain | PASS | rc=0 |
| A11 | expand | PASS | rc=0 |
| A12 | filter | PASS | rc=0 |
| A13 | since | FAIL | AssertionError: rc=2, ожидалось 0; stdout='{"error": "date filter is unsupported for command run", "hint": "dates currently apply only to simple git log and --read"}\n'; stderr='error: date filter is unsupported for command run\nhint: dates currently apply only to simple git log and --read\n' |
| A14 | attr | PASS | rc=0 |
| A15 | symbols | PASS | rc=0 |
| A16 | symbols conflict | PASS | rc=2 |
| A17 | symbols missing | PASS | rc=2 |
| A18 | no args | PASS | rc=2 |
| A19 | unknown flag | PASS | rc=2 |
| A20 | empty command | PASS | rc=0 |
| B1 | read default | PASS | rc=0 |
| B2 | read window | PASS | rc=0 |
| B3 | read EOF | PASS | rc=1 |
| B4 | read missing | PASS | rc=1 |
| B5 | signatures | PASS | rc=0 |
| B6 | read dedup | PASS | rc=0 |
| C1 | help | PASS | rc=0 |
| C2 | tree | PASS | rc=0 |
| C3 | flat | PASS | rc=0 |
| C4 | OR patterns | PASS | rc=0 |
| C5 | include | PASS | rc=0 |
| C6 | max per file | PASS | rc=0 |
| C7 | max total | PASS | rc=0 |
| C8 | context | PASS | rc=0 |
| C9 | truncate | PASS | rc=0 |
| C10 | rank none | PASS | rc=0 |
| C11 | rank bad | PASS | rc=2 |
| C12 | tokenizer code | PASS | rc=0 |
| C13 | tokenizer bad | PASS | rc=2 |
| C14 | top score | PASS | rc=0 |
| C15 | output | PASS | rc=0 |
| C16 | results | PASS | rc=0 |
| C17 | missing root | PASS | rc=2 |
| C18 | missing pattern | PASS | rc=2 |
| C19 | missing root directory | PASS | rc=2 |
| C20 | root dot | PASS | rc=2 |
| C21 | no hits | PASS | rc=1 |
| D1 | positional | PASS | rc=0 |
| D2 | positional file | PASS | rc=0 |
| D3 | positional directory | PASS | rc=0 |
| D4 | -e repeated | PASS | rc=0 |
| D5 | -e attached | PASS | rc=0 |
| D6 | -i | PASS | rc=0 |
| D7 | case-sensitive upper | PASS | rc=1 |
| D8 | -w | PASS | два вызова |
| D9 | -F | PASS | rc=0 |
| D10 | -x | PASS | rc=0 |
| D11 | -n | PASS | rc=0 |
| D12 | -H | PASS | rc=0 |
| D13 | -c | PASS | rc=0 |
| D14 | -l | PASS | rc=0 |
| D15 | -o | PASS | rc=0 |
| D16 | -v | PASS | rc=0 |
| D17 | -A1 -B1 | PASS | rc=0 |
| D18 | -C2 | PASS | rc=0 |
| D19 | -r cwd | PASS | rc=0 |
| D20 | -r dir | PASS | rc=0 |
| D21 | exclude directory | PASS | rc=0 |
| D22 | exclude glob | PASS | rc=0 |
| D23 | -iw | PASS | rc=0 |
| D24 | --regexp= | PASS | rc=0 |
| D25 | -- | PASS | rc=0 |
| D26 | -h | PASS | rc=0 |
| D27 | unknown -z | PASS | rc=2 |
| D28 | -e missing | PASS | rc=2 |
| D29 | context bad | PASS | rc=2 |
| D30 | pattern begins dash | PASS | rc=1 |
| D31 | smart case | PASS | rc=0 |
| D32 | no match | PASS | rc=1 |
| E1 | git status | PASS | rc=0 |
| E2 | git log | PASS | rc=0 |
| E3 | git diff | PASS | rc=0 |
| E4 | git branch | PASS | rc=0 |
| E5 | git stash | PASS | rc=0 |
| E6 | git remote | PASS | rc=0 |
| E7 | git blame | PASS | rc=0 |
| E8 | ls | PASS | rc=0 |
| E9 | cat | PASS | rc=0 |
| E10 | head и tail | PASS | 2 вызова |
| E11 | wc | PASS | rc=0 |
| E12 | find | PASS | rc=0 |
| E13 | grep | PASS | rc=0 |
| E14 | rg | PASS | rc=0 |
| E15 | pytest | PASS | rc=0 |
| E16 | pytest empty | PASS | rc=1 |
| E17 | npm version | PASS | rc=0 |
| E18 | npm ls | PASS | rc=0 |
| E19 | gh version | SKIP | gh отсутствует; плагин не проверен реальным инструментом |
| E20 | curl version | PASS | rc=0 |
| E21 | pip version | PASS | rc=0 |
| E22 | cargo test | SKIP | cargo отсутствует; плагин не проверен реальным инструментом |
| E23 | docker ps | PASS | rc=0 |
| E24 | kubectl | SKIP | kubectl отсутствует; плагин не проверен реальным инструментом |
| E25 | ruff | SKIP | ruff отсутствует; плагин не проверен реальным инструментом |
| E26 | mypy | SKIP | mypy отсутствует; плагин не проверен реальным инструментом |
| F1 | bench help | PASS | rc=0 |
| F2 | bench 12 задач | FAIL | AssertionError: rc=1, ожидалось 0; stdout='{"tasks": 12, "passed": 11, "tokens_raw": 46, "tokens_used": 46, "tokens_saved": 0, "cost_per_success": 4.2, "results": [{"id": "b01", "ok": true, "missing": [], "facts_checked": 1, "status": "ok", "gates": {"raw_integrity": true, "view_integrity": true}, "plugin": "generic", "tokens": 3, "tokens_raw": 3}, {"id": "b02", "ok": true, "missing": [], "'; stderr='' |
| F3 | bench baseline | FAIL | AssertionError: rc=1, ожидалось 0; stdout='{"tasks": 12, "passed": 11, "tokens_raw": 46, "tokens_used": 46, "tokens_saved": 0, "cost_per_success": 4.2, "results": [{"id": "b01", "ok": true, "missing": [], "facts_checked": 1, "status": "ok", "gates": {"raw_integrity": true, "view_integrity": true}, "plugin": "generic", "tokens": 3, "tokens_raw": 3}, {"id": "b02", "ok": true, "missing": [], "'; stderr='' |
| F4 | bench missing | PASS | rc=2 |
| F5 | hook disabled | PASS | rc=0 |
| F6 | hook enabled | PASS | rc=0 |
| F7 | hook invalid stdin | PASS | rc=0 |
| F8 | hook usage | PASS | rc=2 |
| G1 | dedup stdout | PASS | rc=0 |
| G2 | small output | PASS | rc=0 |
| G3 | secrets in view | FAIL | AssertionError: не выполнено условие; stdout='{"id": "g3", "cmd": "echo api_key=SECRET123456789", "cmd_executed": "echo api_key=SECRET123456789", "status": "ok", "exit": 0, "ms": 65, "stdout": {"path": "/tmp/multi-cli-smoke-yumlt0rk/results/2026-12-09/g3.stdout", "bytes": 24, "lines": 1, "sha256": "11827e6186e7bb0bd4e578210a664b32f738a03a76d7f47215e63fa51763f2e3"}, "stderr": {"path": "/tmp/multi-cli-smoke-yumlt0rk/results/2026-12-09/g3.stderr", "bytes": 0, "lines": 0, "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b8'; stderr='' |
| G4 | gain metrics | PASS | rc=0 |
| G5 | error sidecar | PASS | rc=1 |
| G6 | denylist pipe | PASS | rc=0 |
| X1 | grep -o: все совпадения в строке | PASS | rc=0 |
| X2 | grep -c: полный счётчик | PASS | rc=0 |
| X3 | grep -v: поздние строки | PASS | rc=0 |
| X4 | grep --: паттерн с дефисом | PASS | rc=1 |
| X5 | синтаксическая ошибка regex | PASS | rc=2 |
| X6 | mode parallel allowlist | PASS | rc=0 |
| X7 | mode parallel отказ | PASS | rc=2 |
| X8 | --json | PASS | rc=0 |
| X9 | --ignore-case long | PASS | rc=0 |
| X10 | --word-regexp long | PASS | rc=1 |
| X11 | --fixed-strings long | PASS | rc=0 |
| X12 | --whole-line long | PASS | rc=0 |
| X13 | --only-matching long | PASS | rc=0 |
| X14 | --count long | PASS | rc=0 |
| X15 | --files-with-matches long | PASS | rc=0 |
| X16 | --invert-match long | PASS | rc=0 |
| X17 | --recursive long | PASS | rc=0 |
| X18 | --after-context long | PASS | rc=0 |
| X19 | --before-context long | PASS | rc=0 |

Итого: 138 пунктов; PASS 129, FAIL 4, SKIP 5.

Не охвачены все сочетания флагов, синтаксисов, вариантов конфигурации, версий ОС и внешних CLI. Данные являются smoke-проверкой, а не доказательством полной совместимости.

## Важные выводы и границы

- G3: `protected` сохраняет секрет в view; raw и командная строка также могут его содержать. Это тестовый маркер; не запускайте команды с настоящими секретами.
- X1–X5 сравнивают выбранные случаи с GNU grep; актуальные статусы указаны в таблице. Аргументы и эталонные вызовы находятся в раннере.
- Реальный вызов G6 выявил переписывание `git status | cat` с добавлением git-флагов к cat; добавлена защита и повторный вызов проходит.
- F6 передаёт готовый tool_response в post-хук; отсутствие повторного исполнения проверяется отдельно в H01 и регрессионных тестах.
- A13 проверяет исходное требование применения даты к произвольной команде: неподдерживаемая команда сейчас отклоняется до запуска (fail-closed), поэтому пункт остаётся FAIL. A14 и ряд E проверяют только успешный запуск, а не семантику атрибута или качество view; для E22–E24 нет соответствующих утилит в текущем окружении.
- Bench использует синтетические задачи и baseline; он не подтверждает parity, качество реальных сценариев или эффект сжатия.
