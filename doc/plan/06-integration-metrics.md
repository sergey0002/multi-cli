# Нереализованное: интеграция, дедуп, хуки, бенч

Реализованное — в [../state/07-storage-dedup-metrics.md](../state/07-storage-dedup-metrics.md),
[../state/08-symbols-rerank.md](../state/08-symbols-rerank.md),
[../state/09-hooks-bench.md](../state/09-hooks-bench.md).

## 1. Дедуп: дифф при изменении файла
**Сейчас:** range-ref только при точном совпадении среза; диффа нет.
**Как сделать:**
1. Хранить в индексе mtime/sha полного файла и диапазон чтения.
2. При повторном чтении: если файл изменён — вернуть изменённые строки ±1
   (`{dup_of, diff:[...]}`), при разбросанных правках — полный текст.
3. Пометка `processing.applied.append("file_diff")`; TTL сохраняется.
**Приёмка:** изменение одной строки → дифф вместо полного файла; тесты на
range/полный файл.

## 2. `--results`: rule-based ранжирование (RRF/recency)
**Сейчас:** обычный BM25/дерево.
**Как сделать:**
1. `confidence = 0.5*BM25_norm + 0.3*keyword + 0.2*recency(mtime)`; RRF `k=60`
   для слияния списков.
2. Только формулы, без эмбеддингов; детерминизм при равных score — по пути.
3. Флаг `--rank rrf` (по умолчанию текущий `bm25`).
**Приёмка:** порядок воспроизводим; старые режимы не меняются.

## 3. Токен-бюджет: полный охват
**Сейчас:** batch-JSONL ограничен (`emit_budget_jsonl`), но `--symbols`
игнорирует `max_output`/`max_output_tokens`; `--expand` — точные байты.
**Как сделать:**
1. `_symbols_cmd` читает `cfg.max_output` и `max_output_tokens`, вызывает
   бюджетный writer.
2. `--expand` оставить точным (документировать исключение).
3. Ввести общий `emit_budget_jsonl` для всех структурированных выводов.
**Приёмка:** `--symbols` ≤ cap с `truncated:true`; дефект
[BUG-54](../bugreports/BUG-54-token-cap-symbols.md) закрыт.

## 4. `multi-search --symbols`
**Сейчас:** символы только `multi-exec --symbols FILE` и `--read signatures`.
**Как сделать:** добавить в `search.main` флаг `--symbols`, использовать
`symbols.scan_text`, group-by-file, те же include/exclude/root; `_meta` с
`total/shown`.
**Приёмка:** `multi-search --symbols --include '*.py'` возвращает `path:line
kind name`.

## 5. Хуки: реальная интеграция с агентом
**Сейчас:** `hooks/` содержит только два sh-скрипта; `pre` не меняет вход,
`post` печатает JSON, но не возвращает `updatedToolOutput`.
**Как сделать:**
1. Добавить `hooks/README.md`: установка для Claude/Codex/OpenCode, формат
   settings/hooks, переменные.
2. `pre`: формировать `updatedInput` для безопасных rewrite из манифестов
   (`inject/defaults`), при отказе — pass-through; не запускать команды.
3. `post`: принять `tool_response`, прогнать `plugins.process`, вернуть
   `updatedToolOutput` в формате харнесса (с сохранением оригинального вывода).
4. Включение: env `MULTI_CLI_HOOKS` и конфиг-ключ `hooks.enabled`.
**Приёмка:** реальный агент получает сжатый вывод; отключение — ноль изменений;
команда не исполняется повторно.

## 6. `multi-bench`: интерфейс и отчёт
**Сейчас:** `multi-bench tasks.json [--baseline FILE] [--ab --runs N]`; отчёт
пишется в `benchmark/`.
**Как сделать:**
1. Поддержать `--tasks FILE`, `--baseline raw|FILE`, `--with plugins`,
   `--runs N` (алиасы текущих флагов).
2. Писать отчёт в `benchmark/` (см. [../../benchmark/README.md](../../benchmark/README.md)),
   добавить сценарии малых выводов/null-каналов/traceback.
3. `scripts/audit_ratchet.py` подключить как release-гейт
   (`tests/test_ratchet_gate.py`).
**Приёмка:** отчёт воспроизводится одной офлайн-командой; гейт ломает сборку
при регрессе.

## 7. `--gain`: источник и bypass
**Сейчас:** считается из текущих `rows`; raw не попадает в `_metrics`.
**Как сделать:** `--gain` читает `_metrics.jsonl` последнего прогона (или
агрегирует текущий плюс raw-записи); raw-метрика с `bypassed:true`
([01](01-engine-generic.md) §6).
**Приёмка:** `--gain` показывает `bypassed`; экономия не завышается.

## 8. Дата-фильтр для произвольных команд
**Сейчас:** только `git log`/`--read`; остальное rc 2.
**Как сделать:** объявить `attributes.since`/`until` в манифесте с парсером
строки; постфильтр к view/stdout; необъявленные — fail-closed.
**Приёмка:** работает там, где объявлено; hint и `filter:{expr,matched,total}`.