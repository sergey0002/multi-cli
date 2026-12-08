# SWE-agent ACI — научная база проектирования вывода под модель

**Слой:** наука/harness-дизайн. **Бумага:** NeurIPS 2024, [arXiv:2405.15793](https://www.researchgate.net/publication/383148436_SWE-agent_Agent-Computer_Interfaces_Enable_Automated_Software_Engineering) · docs: [swe-agent.com/latest/background/aci](https://swe-agent.com/latest/background/aci/).

## Ключевые находки (абляции на SWE-bench Lite)

| Компонент | Вариант | Resolve rate |
|-----------|---------|--------------|
| **File viewer** | 30 строк | 14.3% |
| | **100 строк (выбрано)** | **18.0%** |
| | 400 строк | 17.0% |
| | весь файл | 12.7% |
| **Поиск** | summarized (список + кап 50 + «сузьте запрос») | **18.0%** |
| | iterative (по одному, next/prev) | 12.0% (хуже even no-search 15.7%) |
| | без спец. поиска | 15.7% |
| **Редактор** | с линтер-гардом | **18.0%** |
| | без линтера | 15.0% |
| | без редактора | 10.3% |
| Shell-only baseline | | 11.0% |
| Полный ACI vs старый SOTA RAG | | **12.47% full bench vs 3.8%** |

## Приёмы, которые мы должны копировать

1. **Окно 100 строк** с line numbers, полным путём, «всего строк N», «пропущено X до / Y после», stateful scroll/goto — output **всегда ограничен** независимо от размера файла.
2. **Кап поиска = 50 совпадений**; при превышении — не выдавать список, а **просить уточнить запрос** (вывод: только файлы, без контекста строк — «больше контекста сбивало модель»).
3. **Collapse истории**: наблюдения старше последних 5 турнов → одна строка; повторные malformed-errors → только первая.
4. **Явный ответ на пустой вывод**: «Your command ran successfully and did not produce any output» (никакой неопределённости).
5. **Линтер-гард на edit**: откат правки + ошибка с before/after, если сломан синтаксис.
6. **Информативный, но лаконичный фидбек** — принцип №3 из бумаги.

## Плюсы

- Доказано влиянием: +10.7 п.п. только от интерфейса при той же модели.
- Числа вместо мнений (абляции по каждому компоненту).
- Принципы форматно-независимы — применимы к нашему JSON-выводу.

## Минусы/ограничения

- ACI собран вручную под GPT-4 Turbo/SWE-bench; переносимость на другие модели/домены — открытый вопрос (сами авторы).
- Интерактивный viewer (scroll/goto) требует state — противоположность нашего stateless-подхода (мы компенсируем offset/limit).
- Итеративный поиск показал себя **хуже** — не копировать «пошаговый next».

## Что взять в multi-cli (прямое применение)

- `--max-total` дефолт + при превышении **не молча обрезать**, а вернуть `hint`: «N совпадений > лимита — сузьте --pattern/--include» (у нас есть лимиты, но нет «отказа с руководством» — SWE-agent-паттерн).
- В `--read` — обязательные метки окна: «lines 41–80 of 412, omitted 40 above / 332 below» (сейчас в JSON есть `total_lines`/`eof`, но не «omitted»).
- Пустой результат поиска → явное «успешно, 0 совпадений; попробуйте …» (у нас `hint` уже пишется — сверить с этим паттерном).

**Источники:** [NeurIPS paper](https://proceedings.neurips.cc/paper_files/paper/2024/file/5a7c947568c1b1328ccc5230172e1e7c-Paper-Conference.pdf) · [aci.md](https://github.com/SWE-agent/SWE-agent/blob/main/docs/background/aci.md) · [alphaxiv разбор](https://www.alphaxiv.org/abs/2405.15793) · [Clarvia: harness is everything](https://clarvia.dev/blog/harness-is-everything)

## Кодовый разбор (декабрь 2026, исходники `SWE-agent/SWE-agent`)

Клон `.rivals-src/SWE-agent`; разобраны `config/*.yaml` и `tools/*/config.yaml`.

- **Шаблоны наблюдений** (`config/bash_only.yaml`): `max_observation_length: 10_000`; при переполнении — `<observation_head>` = первые `//2`, `<elided_chars>` = **«N characters elided»**, `<observation_tail>` = последние `//2`; рядом — `<warning>` с инструкцией: «попробуй команду с меньшим выводом / head, tail, sed / селективный grep / перенаправь в файл и ищи в нём». **Гейт + образовательный hint в одном** — наш `«narrow»`-хинт родом отсюда.
- `next_step_no_output_template` — отдельный warning «команда прошла без вывода» (агент не залипает).
- **Инструменты-бандлы** (`tools/*/config.yaml` + registry): `search/{find_file, search_dir, search_file}` (узкие по построению), `windowed`-редактор (`goto/open/scroll_up/scroll_down`, `{WINDOW}`-шаг), `edit_anthropic`, `filemap`, `diff_state`, `submit`; `execution_timeout: 60`.
- `parsing.py` — строгий парс параметров (`view_range` как JSON-пара, ошибки с объяснением формата).

**Что в multi-cli:** формат обрезки (head+tail+elided+warning-хинт) — наш `formats §1`; «команда без вывода» → отдельное состояние в row (P2).
