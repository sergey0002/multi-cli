# BUG-54 · P2 · `--symbols` игнорирует `max_output`/`max_output_tokens`

**Статус:** ОТКРЫТ (по коду). Базовая часть BUG-54 (batch-JSONL) исправлена;
пробел остаётся для `--symbols`.

## Ожидание
Жёсткий потолок вывода `max_output_tokens` (в текущем приближении `tokens*4`
байт) действует на вывод `multi-exec`, включая `--symbols`.

## Факт
`_symbols_cmd` вызывает `emit_jsonl(rows, meta, 500000)` с **фиксированным**
бюджетом, не читая `max_output`/`max_output_tokens` из конфига. При
`max_output_tokens=16` вывод `--symbols` ≈ 1111 байт (вместо ~64).

## Воспроизведение
```bash
printf '{"max_output_tokens":16}' > /tmp/mc16.json
MULTI_CLI_CONFIG=/tmp/mc16.json PYTHONPATH=$PWD \
  python3 -m multi_cli.exec --symbols multi_cli/cli.py | wc -c
# 1111 (ожидалось ≤ ~64 с маркером)
```

## Код
- `multi_cli/exec.py:672` `_symbols_cmd` → `cli_mod.emit_jsonl(rows, meta, 500000)`.
- `multi_cli/exec.py:927-938` бюджет `max_output_tokens` применяется только к
  основному батчу (`emit_budget_jsonl`), но не к `--symbols`.
- `multi_cli/cli.py:84` `emit_jsonl` не ограничивает `_meta` по бюджету.

## Границы
- `--expand` намеренно возвращает точные байты и не должен ограничиваться.
- `--symbols` — структурированный вывод, обязан подчиняться бюджету.
- Оценка `bytes/4` не настоящий токенизатор (см. [../plan/06](../plan/06-integration-metrics.md)).

## Проверка
См. команду выше; ожидается `≤ 64` байта с `"truncated": true`.