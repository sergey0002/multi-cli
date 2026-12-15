# tokenslim — zero-dependency композиция всех техник сжатия (Python)

> **Два разных проекта с одним именем:** Python-библиотека `kamalmosadegh/tokenslim` (этот раздел) и Rust-движок `nuoyazhizhou/tokenslim` (нижний раздел «Кодовый разбор»; см. `SOURCES.md`).

**Слой:** 2 (context). **Репо:** [kamalmosadegh/tokenslim](https://github.com/kamalmosadegh/tokenslim).

## Технологии

Библиотека + CLI, 0 зависимостей, собирает сильнейшие open-source-техники в один конвейер:

1. **Аудит** — показывает, куда уходят токены;
2. **Trim bulky tool outputs** — усечение tool-сообщений (напр. `truncate_text(max_tokens=400)`);
3. **Cache повторов** — повторные tool calls → короткие референсы;
4. **RAG-компрессия** (LLMLingua-style, rate 0.75, protected-токены: ключи, имена сущностей);
5. **Compact history** — бюджет истории + дословный recent-tail (напр. keep_recent=6);
6. **Budget/контроль окна** — жёсткий потолок токенов.

Ключевая дисциплина: **fact-recall тесты** — сжатие засчитывается только если ERROR-строка, trace ID, сумма и ответ выживают (18 unit + 12 stress + 112 adversarial кейсов в CI).

## Плюсы

- Прозрачная «сборка из кубиков»: каждую технику можно включать/выключать.
- Честные замеры на реалистичном транскрипте coding-агента (17 сообщений): **−72.5%** конвейером, из них кэш повторов −21.5%, усечение tool outputs −3.1%, compact history −45.8%.
- Fact-recall = тот же принцип, что quality-contracts Token-Saver.
- Ноль зависимостей, всё локально.

## Минусы

- Слой 2/истории, не CLI-процессоры: не разбирает `git`/`pytest` семантически — усечение «по токенам» грубее контент-фильтров.
- Compact history — lossy по определению (нужен аккуратный recent-tail).
- first-party evidence; сравнение с Headroom в репо (98% vs 68%) — спорное, т.к. у Headroom в тесте не запустился ML-блок (авторы это честно пишут).
- Нет интеграций с харнессами «из коробки» — это библиотека для своих циклов.

## Доказательства (first-party)

| Шаг конвейера (реалистичный транскрипт, 2 150 токенов) | Кумулятивно |
|--------------------------------------------------------|-------------|
| сырой | — |
| + кэш повторов | −21.5% |
| + trim tool outputs (400 tok) | −24.6% |
| + RAG-компрессия | −26.7% |
| + compact history (budget 2500) | **−72.5%** |

Факт-тест: 23/24 accuracy raw vs tokenslim vs headroom при −73.9% контекста.

## Сравнение с multi-cli

tokenslim комплементарен: мы режем *вывод до попадания в историю*, он — *историю/чанки уже внутри*. Для multi-cli релевантна его идея **fact-recall тестов** и компактный recent-tail при компактации (у нас пока нет компактации вообще — это вне scope, но hint-система может подсказывать `/compact`).

**Что взять:** методологию fact-recall регрессий для наших процессоров; паттерн «keep recent verbatim, older → summary».

**Источники:** [GitHub tokenslim](https://github.com/kamalmosadegh/tokenslim)

## Кодовый разбор (декабрь 2026, исходники `nuoyazhizhou/tokenslim`, Rust)

Клон `.rivals-src/tokenslim` (бывший `Paritok/token-slim` удалён → репо **nuoyazhizhou/tokenslim**; PyPI `tokenslim` 0.5.1 = pyo3-wheel). Главный кладезь — `COMPRESSION.md` («законы сжатия»), переведённые в research/05 §6:

1. **Anchor Guard** — первая строка-команда (`git log`, `svn status`) священна: фильтровать/обрезать запрещено, это координата намерения LLM.
2. **Единая таблица символов статусов** — только каноничные `M A D R C ? U T I`, префиксы `*`/`!`/`->`; выдумывать свои символы запрещено.
3. **Redaction-плейсхолдеры** `[SEC]/[LLMKEY]/[AWSKEY]/[GHTOK]/[BEARER]/[JWT]/[DBCRED]/[PK]/[UR]` — короткие, необратимые, без карты «→原文»; легенда при ≥3; user-rules `.tokenslim-redact.toml` + allowlist.
4. **Path dictionary + ROI:** пути → `$Pn` + словарь `[paths] $Pn=prefix` в шапке; **`prefer_non_expanding(raw, compacted)`** — compact никогда не больше raw (жёстче ratio-gate).
5. **Time normalization:** убрать weekday/month/microseconds/tz → `YYYY-MM-DD HH:MM:SS`; относительные не трогать.
6. **Anti-Amnesia:** commit message → одна строка; error/fatal — никогда; многострочные записи плющатся; label-теги (`CH:`/`CM:`) — опция, при росте откат к oneline.
7. **Короткий уникальный hash:** 10–12, при коллизии +2 (12→14→16); полный 40 — только audit/replay.
8. **Ноль шума:** прогресс (`Counting objects`, `Receiving objects:`, `Resolving deltas:`, `Transmitting…`), `{2,}` пробелы, дедуп `---/+++`, единый префикс `DIFF://path`.
9. **`ST:[CLEAN]`** — пустое состояние не должно быть двусмысленным (аналог `on_empty`).
10. **Diff anti-explosion:** `Binary files differ` пропуск, per-file cap 100 строк + `<TRUNCATED>`.
11. **Email → `@prefix`** (`alice.chen@domain.com` → `@alice.chen`).
12. **Железные тестовые правила:** без хардкода моков — `samples/<plugin>/*.log`; ≥1 sample-case на каждый parser; общие test-utils не дублировать; регресс-стена.

**Что взяли в plan:** всё в formats §3 (anchor-first, on_empty, line-ops) и 01/02/04 (правила плагинов, git-нормализации, структура samples/).
