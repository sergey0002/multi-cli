# 20. Инструменты вывода: какой API нужен плагинам

**Статус:** разбор + предложение, не начато · **Дата:** 2026-12-09
**Предмет:** можно ли плагинами анализировать вывод (группировка, таблицы, сортировка,
фильтрация) и как перестроить модули по ООП.

## 0. Короткие ответы

| Вопрос | Ответ |
|---|---|
| Есть группировка **файлов** с множеством строк? | **Нет.** Группировка есть только по строкам одного вывода: `group_by` (regex → `label (count)`) и `treegroup` (иерархия уровней со счётчиками). Дерево файлов строит `multi-search --tree` (`search.py:_build_tree`), но это CLI, плагинам недоступно. |
| Есть API для плагинов по анализу вывода? | **Есть DSL, нет API.** Плагин — YAML-манифест; движок применяет `line_ops` / `state_machine` / `treegroup` / `attributes`. Произвольный код плагина невозможен. |
| Плагин может полностью модифицировать вывод? | **Да, в рамках DSL.** `state_machine` первым сработавшим правилом заменяет `line_ops` целиком; `chain` подключает до 2 плагинов. Но выразительности не хватает: нет таблиц, сортировки, top-k, статистик, окна по строкам. |
| Где сейчас инструменты анализа? | `_lineops.py` (12 операций), `_treegroup.py`, `_state.py`, `_generic.py`, `_critical.py`, `_dedup.py`. Анализ: `search.py` (BM25, дерево, лимиты), `exec.py` (`--symbols`, `--expand`), `bench.py`. |
| Можно ли давать плагинам универсальные инструменты? | Да — см. §3. Ядро должно остаться реестром + контрактом, а инструменты — чистыми `Op` без I/O. |

## 1. Карта текущих возможностей

| Возможность | Где | Плагину из YAML | Из CLI |
|---|---|---|---|
| `keep_lines`, `remove_lines`, `strip_lines_matching`, `from_marker` | `_lineops.py` | да | нет |
| `truncate_line_at`, `truncate_bytes`, `head`/`tail` | `_lineops.py` | да | нет |
| `dedup` (`×N`), `aggregate` (счётчики), `group_by` (regex) | `_lineops.py` | да | нет |
| `regex_extract`, `replace` | `_lineops.py` | да | нет |
| `state_machine` (первое совпадение → ops) | `_state.py` | да | нет |
| `treegroup` (иерархия уровней, счётчики, байтовые диапазоны) | `_treegroup.py` | да (`--attr treegroup.N`) | нет |
| `attributes` (параметры из `--attr`) | `exec.py:498` → `row.attrs` | частично | да |
| generic: `ansi_strip`, `noise_filter`, `json_compact`, `preview` | `_generic.py` | автоматически | нет |
| critical lines + recovery | `_critical.py` | автоматически | нет |
| BM25-ранжирование, дерево файлов, лимиты | `search.py` | **нет** | да |
| `--symbols` (оглавление символов) | `exec.py:870` | **нет** | да |
| `--expand` (байты/view), `multi-bench` | `exec.py`, `bench.py` | **нет** | да |

## 2. Проблемы (взгляд ООП)

1. **Бог-функция.** `_engine.process()` — 874 строки; порядок стадий и ветки
   (`protected`/`json_passthrough`/`lossless`/`filter`/`treegroup`/`min_input_length`)
   захардкожены. Новую стадию нельзя добавить, не поправив монолит.
2. **Нет контракта.** `_manifest._load_file()` проверяет только `name` и
   `match.argv_prefix`. Опечатка в `line_ops` или неизвестный ключ **молча игнорируется** —
   плагин «работает», но ничего не делает.
3. **`line_ops` — if-chain.** Одна функция на 12 операций; добавление операции = правка
   монолита и риск сломать порядок существующих.
4. **Данные — голая строка.** По конвейеру ходит `text: str`; линии, байты, exit-код,
   потоки, attrs и бюджет живут в разных местах. Плагин не получает «документ», он получает
   строку и словарь настроек.
5. **Два мира.** `search.py` умеет BM25 и дерево, `plugins/` умеет трансформацию — код не
   переиспользуется, хотя это одни и те же операции над строками.
6. **Нет структур данных.** Кроме списка строк: нет таблицы (колонки), нет сортировки,
   нет top-k, нет статистик (min/max/avg/percentile), нет скользящего окна.
7. **Нет группировки по файлам.** `treegroup` группирует строки одного спилла; собрать
   «все `git status` за день по файлам» плагин не может.
8. **Плагины не бывают кодом.** Для сложных алгоритмов (цепочки traceback, парсинг
   многострочных записей) YAML-выразительности не хватает — приходится городить
   `state_machine` с regex.

## 3. Целевая архитектура

```
multi_cli/
  tools/                     # чистые функции, без I/O и без состояния
    base.py                  # Op (Protocol), Registry, params-схема
    lines.py                 # keep/remove/strip/truncate/dedup/head/tail/from_marker
    group.py                 # group_by (строки), treegroup (иерархия), group_files (новое)
    table.py                 # parse_table → select/filter/sort/topk/aggregate/to_text
    text.py                  # ansi, json_compact, regex_extract, replace
    scan.py                  # critical, success-диагностика, state machine, patterns
    rank.py                  # BM25 + дерево (перенос из search.py, один код)
  plugin/
    model.py                 # OutputDoc: text, lines, exit, streams, attrs, budget, provenance
    contract.py              # Manifest (dataclass) + валидация ключей/типов
    pipeline.py              # Pipeline = list[Op]; собирается из YAML
    runtime.py               # исполнение, applied/ratio/state, fail-open
```

### 3.1. `Op` — единый интерфейс

```python
class Op(Protocol):
    name: str
    def run(self, doc: OutputDoc, params: dict) -> OutputDoc: ...
```

- Чистая функция: `doc → doc`, без I/O, без глобального состояния, детерминирована.
- Реестр: `REGISTRY["keep_lines"] = KeepLines()`. Манифест ссылается по имени.
- `line_ops` становится **сахаром** над списком `{op: name, ...params}` — старые
  манифесты работают без изменений.

### 3.2. `OutputDoc` — вместо голой строки

```python
@dataclass
class OutputDoc:
    text: str
    lines: list[str]
    exit: int | None
    streams: dict[str, str]        # stdout / stderr
    attrs: dict                    # из --attr
    budget: int                    # байтовый потолок
    provenance: dict               # sha256, путь, плагин
```

Плагин работает с документом: может читать линии, потоки, attrs, менять текст и
фиксировать, что применил. Это и есть «файл или переменная» из твоего вопроса —
но в виде объекта с контрактом, а не строки.

### 3.3. `table` — то, чего не хватает

```yaml
line_ops:
  - op: table.parse
    params: {regex: "(?P<file>[^:]+):(?P<line>\d+): (?P<msg>.*)"}
  - op: table.filter
    params: {where: "msg contains 'error'"}
  - op: table.sort
    params: {by: "file", desc: false}
  - op: table.topk
    params: {by: "count", k: 20}
  - op: table.to_text
    params: {columns: [file, count, msg], header: true}
```

Даёт: таблицы из логов, топ файлов по ошибкам, сортировку, агрегаты — без нового кода.

### 3.4. Контракт манифеста

- Схема ключей: обязательные (`name`, `match.argv_prefix`), допустимые (`line_ops`,
  `state_machine`, `attributes`, `treegroup`, `chain`, `on_empty`, `hint`, …).
- Неизвестный ключ → **ошибка при загрузке** (не молчание), с указанием файла.
- `capabilities: [table, scan]` — плагин объявляет, какие инструменты нужны; движок
  проверяет, что они доступны.
- `tests:` в манифесте — golden-кейсы, уже есть в схеме, но не обязательны.

## 4. Регламент для плагинов (что зафиксировать)

1. Плагин = **данные + pipeline**, не код. Детерминизм: одинаковый вход → одинаковый view.
2. Вход — `OutputDoc`, выход — `OutputDoc`. Никаких I/O внутри `Op` (файлы читает движок).
3. `view.bytes <= source.bytes` — обязательно; `ratio_gate` и critical recovery —
   стадии ядра, их нельзя обойти из манифеста.
4. Маркеры потери данных — только стандартные: `… [N lines omitted]`, `…[cut]`,
   `×N`, `other (N unmatched)`.
5. `on_empty` — обязательная семантика пустого результата.
6. Fail-open: ошибка `Op` → raw + `failed_fail_open`, никогда не падать.
7. Golden-тест: минимум один кейс `input → expected` на плагин.

## 5. Миграция

| Фаза | Что | Критерий |
|---|---|---|
| **P0** | Валидация манифестов (неизвестный ключ = ошибка) + отчёт по 51 манифесту | опечатки находятся на загрузке; существующие проходят |
| **P1** | `tools/` + реестр; перенос `line_ops`, `state_machine`, `treegroup` на `Op` | поведение байт-в-байт, golden-тесты зелёные |
| **P2** | `table.*`: parse/filter/sort/topk/aggregate/to_text | новый golden-кейс «лог → таблица» |
| **P3** | `OutputDoc` + `Pipeline`; `process()` = оркестратор | покрытие 100%, старые манифесты без изменений |
| **P4** | Python-плагины (opt-in, `Op`-подкласс) для сложных алгоритмов | флаг + песочница + детерминизм-тест |
| **P5** | Документация для авторов плагинов + `verify_docs` | регламент §4 в `doc/state/05-plugin-engine.md` |

P0–P1 обязательны до P2: без контракта новые инструменты не проверить.

## 6. Что не меняем

- YAML остаётся основным способом описания плагина (конституция 6.1).
- Spill и сырые каналы не трогаем: `Op` работает с текстом, исходник всегда доступен.
- `ratio_gate`, critical recovery, errors-sidecar — стадии ядра, не `Op`.
- Модели/эмбеддинги не появляются: все `Op` — чистые строки/regex/арифметика.

## 7. Ожидаемый эффект

- Новый плагин — 10 строк YAML вместо правки движка.
- Логи и тесты превращаются в таблицы/топ-к без внешних инструментов.
- Один код BM25/дерева для `multi-search` и плагинов.
- Опечатки в манифестах перестают быть молчаливыми.
