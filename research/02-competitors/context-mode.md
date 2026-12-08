# context-mode — sandbox + SQLite FTS5/BM25 по выводу команд

**Слой:** 1 → 4 (CLI output → evidence extraction). **Репо:** [mksglu/context-mode](https://github.com/mksglu/context-mode). **Лицензия:** Elastic License 2.0 (не OSI).

## Технологии

- Вывод команд попадает в **sandbox и индексируется в SQLite FTS5**; вместо чтения всего — **BM25-поиск агентом по выводу** (`grep`-семантика поверх истории выполнений).
- **Session guide ≤ 2K токенов**, переживающий compaction — карта «что уже выполнено и где лежит».
- Репортинг сжатия per-workload; независимый тест — **20–98%** в зависимости от нагрузки.

## Плюсы

- Меняет модель «вывод → контекст» на «вывод → дисковый индекс, в контекст — только релевантное»: это ровно философия spill в multi-cli, но с **поиском по прошлым выводам**.
- BM25 по истории = дешёвая замена повторного выполнения команд (агент находит нужную строку, не перезапуская `cargo test`).
- Session guide противопотери навигации между компактациями.

## Минусы

- **Elastic License 2.0** — нельзя использовать как основу open-source-продукта (для наших целей — только изучение/внутреннее использование).
- Сложнее детерминизма: индекс — состояние; нужна очистка/сборка мусора.
- Нет per-command семантического форматирования (это уже не про «красивый вывод», а про «поиск по сырому»).
- Evidence: в основном first-party + один independent-обзор (20–98%).

## Доказательства

- first-party: 315KB вывода → 5.4KB; Playwright-снимок 56KB → 299B; access-log 45KB → 155B.
- independent (через обзоры): −20…98% по нагрузкам.

## Сравнение с multi-cli

| | context-mode | multi-cli |
|---|--------------|-----------|
| Хранение | SQLite FTS5-индекс | flat spill-файлы по дням |
| Поиск по выводу | BM25 по индексу истории | ❌ (только matches.jsonl текущего поиска) |
| Повторное чтение | дёшево (grep по индексу) | дёшево (read spill), но **без поиска по прошлым прогонам** |
| Лицензия | Elastic 2.0 | MIT-style (по проекту) |

**Что взять:** идею **поиска по архиву spill** (`multi-search --results "pattern"` — grep/BM25 по `cli-results/**`): у нас уже есть sha256/структура, нужен только индекс/обход. Это закрывает «агент перезапускает команду, чтобы снова увидеть вывод».

**Источники:** [GitHub context-mode](https://github.com/mksglu/context-mode) · [computalis](https://www.computalis.cc/p/token-saving-tools-for-coding-agents) · [balazscsorba top-20](https://balazscsorba.com/blog/token-saving-tools-coding-agents-top-20)

## Кодовый разбор (декабрь 2026, исходники `mksglu/context-mode`, TypeScript)

Клон `.rivals-src/context-mode`; разобраны README (How it works) + `src/core/{policy,compaction,store,hooks,tools}`.

**Политика PreToolUse** (`policy/decipe.ts`) — фиксированный порядок: пользовательский deny-list → WebFetch/curl/wget → inline HTTP/build-команды → **полный Read > `OUTPUT_CAP`=16 384 B** → однокомандные дампы файлов (`cat`, `tail`); Read с диапазоном строк проходит. **Отказ всегда называет точную замену** («используй `ctx_execute` с intent» / `ctx_index` + `ctx_search`).

**Индексация:** чанки ≤4096 B (markdown — внутри секции заголовка, код-блок целиком если влезает) → **две SQLite FTS5-таблицы: Porter-stemming для слов + trigram для путей/имён**; поиск — BM25 по обеим + **Reciprocal Rank Fusion (k=60)**, spelling-fix из индексированных слов; сниппет ≤800 B.

**PostToolUse-replace:** результат > `REPLACE_TRIGGER_BYTES`=4096 B → в индекс целиком, агенту — **best-matching чанки + одна строка `ctx_search` для остального**.

**Компрессия/восстановление:** журнал событий → после compaction **state block ≤2048 B**, каждая длинная строка → `ctx_resume(seq)`-указатель (ответ ≤2048 B); на следующем промпте — prompt-match блок (BM25 по журналу).

**Хуки:** всегда **exit 0** (на любой ошибке — allow-reply + строка в `hook-errors.log`), `HOOK_TIMEOUT_MS`=5000; SQLite WAL + PASSIVE checkpoint, атомарная сборка новой БД.

**Code Mode** (`ctx_execute`): агент шлёт короткий скрипт в песочницу, в контекст — только `print` (1 039 898 B → 254 B); `ctx_batch` — 228 881 B → 8 667 B релевантных.

**Что взяли в plan:** deny-ответ с точной заменой = наши hints (formats), порог-триггер по байтам для preview (01), exit-0 fail-open хуков (06.5), RRF+trigram — кандидат для расширения multi-search (03, P2).
