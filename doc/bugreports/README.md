# doc/bugreports — фактически нерешённые дефекты

Только дефекты, которые **воспроизводятся в текущем коде** (3.0.0). Реестр
Исходный реестр (169 записей) помечал 13 открытыми; сводка — [../../benchmark/audits/bug-audit-summary.md](../../benchmark/audits/bug-audit-summary.md). Сверка
с кодом/прогонами показывает: большинство «открытых» уже закрыты или являются
ограничениями/нереализованными требованиями плана. Здесь — только реальные
дефекты; требования плана — в [../plan/](../plan/README.md).

| Файл | Приоритет | Суть |
|------|-----------|------|
| [BUG-06-secrets-not-masked.md](BUG-06-secrets-not-masked.md) | P1 | секреты остаются в view и raw |
| [BUG-54-token-cap-symbols.md](BUG-54-token-cap-symbols.md) | P2 | `--symbols` игнорирует `max_output`/`max_output_tokens` |
| [BUG-GREP-wxo.md](BUG-GREP-wxo.md) | P2 | ЗАКРЫТ: `-w -x -o` — артефакт GNU grep; эталон аудита исправлен |
| [BUG-RATCHET-search-critical.md](BUG-RATCHET-search-critical.md) | P2 | lose critical-строки в view `search/grep` без sidecar |
| [ENV-python314-json-nesting.md](ENV-python314-json-nesting.md) | P2 | тест `is_json` падает на Python 3.14 |

## Почему остальные 11 из 13 «открытых» не включены

Сверка с кодом (прогоны в изолированном spill) и `doc/state`:

| Реестр | Вердикт по коду | Куда |
|--------|-----------------|------|
| BUG-02 allowlist обходится | составная команда отклоняется (rc 2, файл не создан); остаётся ограничение «не песочница» | [plan/01](../plan/01-engine-generic.md) |
| BUG-12 `--since` не фильтрует | для git log фильтрует; прочие команды **отклоняются** (rc 2), не молчат | [plan/06](../plan/06-integration-metrics.md) |
| BUG-15 нет `--lossless/--until` | оба есть; дата — только git log/read | [plan/06](../plan/06-integration-metrics.md) |
| BUG-22 исключения fallback | `vendor`/build-каталоги исключаются обоими backend (S12: total=1) | ограничение |
| BUG-43 dedup перезаписан | снапшоты v2 + hash-проверка: `dup_of` не создаётся | — |
| BUG-47 >10 ошибок inline | view содержит 0 исходных `ERROR`-строк, sidecar 20 + «ещё» | — |
| BUG-75 слово error у успеха | ложного sidecar нет (I18 PASS) | — |
| BUG-80 метрики read/ratio | нет воспроизводимого дефекта; остаётся оценка bytes/4 | ограничение |
| BUG-82 fail-open снимает фильтр | форс-сбой → view `two` (строгий фильтр сохранён) | — |
| BUG-86 невалидный UTF-8 | структурированная ошибка rc 2, не подмена пути | ограничение |
| BUG-138 содержимое как имя файла | группировка ограничена явными файлами и совпадением labels | ограничение |

## Воспроизведение
Каждый файл содержит шаги, фактический результат, ссылки `file.py:LINE` и
команду проверки. Тесты: `PYTHONPATH=$PWD python3 -m pytest -q --no-cov`.