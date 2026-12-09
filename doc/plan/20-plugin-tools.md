# 20. Архитектура плагинов: Python-класс + YAML + инструменты вывода

**Статус:** план v3, не начато · **Дата:** 2026-12-09 · **Замена:** v1 (только tools-API), v2 (открытые вопросы)
**Связанные:** [19-token-accounting.md](19-token-accounting.md) (токены — ортогонально),
`doc/constitution.md` 2.8 (без тяжёлых зависимостей), 6.1 (декларативность), 6.4 (детерминизм)

## 0. Решение (что меняется)

Плагин — **одна из двух равноправных форм**:

```
# форма 1 — один YAML (как сегодня)
multi_cli/plugins/<domain>/manifests/<name>.yml

# форма 2 — папка с Python-классом
multi_cli/plugins/<domain>/<name>/
  manifest.yml     # метаданные: name, match, defaults, hint, tests, capabilities
  plugin.py        # class Status(Plugin): анализ и решение
```

- **YAML** отвечает за соответствие команде, подстановку аргументов, подсказки и golden-тесты.
- **Python-класс** (опционально) наследует базовый `Plugin` и получает инструменты работы
  с выводом (линии, группировка, таблицы, сортировка, top-k, критические строки).
- Плагин **анализирует и принимает решение**: может вернуть изменённый текст, оставить
  исходный, вернуть таблицу или отказаться от обработки (`keep_raw`).
- Все 51 существующий манифест мигрирует на папочную раскладку одной фазой (P4);
  YAML-only форма остаётся поддерживаемой.

## 0.1. Решения по открытым вопросам v2

| # | Вопрос | Решение |
|---|---|---|
| 1 | Доверие к внешним Python-плагинам | **Полное доверие** — все плагины свои; флаг `MULTI_CLI_PYTHON_PLUGINS` и реестр trusted-dirs не нужны |
| 2 | I/O плагина | **Только `OutputDoc`**: плагин видит лишь команду (со всеми атрибутами) и её результат, работает только через методы родительского класса; никакого чтения файлов |
| 3 | Миграция 51 манифеста | **Все сразу**, одной фазой (P4), с байт-в-байт golden-сравнением |
| 4 | Форма плагина | **Обе формы равноправны**: один YAML или папка `manifest.yml` + `plugin.py`; `table.*` доступен и в YAML, и в Python через общий реестр |
| 5 | Базовый класс | Публичный импорт `from multi_cli.plugins import Plugin`; реализация — `multi_cli/plugins/_pyplugin.py`; чистая ООП-иерархия по SOLID (§2.8) |

## 1. Текущее состояние (факты)

| Факт | Значение |
|---|---|
| Манифестов | 51 (`multi_cli/plugins/*/manifests/*.yml`) |
| Python-плагинов | 0 |
| Валидация манифеста | 2 поля: `name`, `match.argv_prefix` (`_manifest.py:_load_file`) |
| `process()` движка | 874 строки, порядок стадий захардкожен |
| Операций `line_ops` | 12 (`_lineops.py`): keep/remove/strip/from_marker/truncate_line_at/dedup/aggregate/group_by/regex_extract/replace/head+tail/truncate_bytes |
| Группировка строк | есть: `group_by` (плоско) и `treegroup` (иерархия) |
| Группировка файлов | нет (только `multi-search --tree`) |
| Таблицы / sort / top-k / stats | нет |

## 2. Целевая модель

### 2.1. Раскладка плагина

Две равноправные формы:

```
# форма 1 — один YAML (как сегодня)
multi_cli/plugins/<domain>/manifests/<name>.yml

# форма 2 — папка с Python-классом
multi_cli/plugins/<domain>/<name>/
  manifest.yml
  plugin.py        # опционально: class X(Plugin)
```

Новые встроенные плагины — папкой; форма 1 остаётся поддерживаемой для совместимости.
После P4 все встроенные манифесты лежат в папках; YAML-only плагин = папка с одним
`manifest.yml` (или старый одиночный файл).

### 2.2. `OutputDoc` — документ вместо строки

```python
@dataclass
class OutputDoc:
    text: str
    exit: int | None
    streams: dict[str, str]      # stdout / stderr
    attrs: dict                  # из --attr
    budget: int                  # байтовый потолок
    settings: dict               # per-plugin конфиг
    provenance: dict             # sha256, путь, плагин

    @property
    def lines(self) -> list[str]: ...
    def replace(self, text: str) -> "OutputDoc": ...
```

Плагин получает и возвращает документ. Никакого I/O внутри плагина: файлы уже прочитаны
движком, исходник доступен через `streams` и `provenance`. Плагин видит только команду
(со всеми атрибутами) и её результат и работает исключительно через методы родительского
класса (решение §0.1, вопрос 2).

### 2.3. Базовый класс `Plugin`

```python
class Plugin:
    name: str = ""
    capabilities: tuple[str, ...] = ()     # объявляет, какие инструменты нужны

    def __init__(self, manifest: dict, cfg: dict): ...

    # точка решения — единственный обязательный метод
    def transform(self, doc: OutputDoc) -> OutputDoc:
        raise NotImplementedError

    # --- наследуемые инструменты анализа ---
    def lines(self, doc: OutputDoc) -> list[str]: ...
    def group_by(self, lines, pattern) -> dict[str, list[str]]: ...
    def treegroup(self, lines, levels) -> "Node": ...
    def table(self, lines, regex) -> "Table": ...
    def sort(self, rows, by, desc=False) -> list[dict]: ...
    def topk(self, rows, k, by) -> list[dict]: ...
    def stats(self, values) -> dict: ...          # count/min/max/avg/p50/p95
    def critical(self, text) -> list[str]: ...    # reuse _critical.py
    def keep_raw(self, doc) -> OutputDoc: ...     # осознанный отказ
```

Публичный импорт: `from multi_cli.plugins import Plugin` (реализация — `_pyplugin.py`).

### 2.4. `Table` — то, чего не хватает

```python
@dataclass
class Table:
    columns: list[str]
    rows: list[dict]

    def filter(self, **where) -> "Table": ...
    def sort(self, by: str, desc: bool = False) -> "Table": ...
    def topk(self, k: int, by: str) -> "Table": ...
    def aggregate(self, by: str, **funcs) -> "Table": ...
    def to_text(self, header: bool = True) -> str: ...
```

Пример плагина «лог → топ файлов по ошибкам»:

```python
class ErrorTop(Plugin):
    name = "logs/error-top"

    def transform(self, doc):
        t = self.table(doc.lines, r"(?P<file>[^:]+):(?P<line>\d+): (?P<msg>.*)")
        t = t.filter(msg=lambda m: "error" in m.lower())
        t = t.aggregate(by="file", count="count")
        return doc.replace(t.sort("count", desc=True).topk(20, "count").to_text())
```

### 2.5. `tools/` — общий реестр операций

Инструменты, которые использует и `Plugin`, и YAML-манифест, и CLI:

```
multi_cli/tools/
  base.py      # Op (Protocol), REGISTRY
  lines.py     # keep/remove/strip/truncate/dedup/head/tail/from_marker
  group.py     # group_by, treegroup, group_files (новое)
  table.py     # parse/filter/sort/topk/aggregate/to_text
  text.py      # ansi, json_compact, regex_extract, replace
  scan.py      # critical, success-диагностика, state machine
  rank.py      # BM25 + дерево (перенос из search.py — один код)
```

`Op` — чистая функция `doc → doc`, без I/O, детерминированная. `line_ops` в YAML
становится сахаром над списком `{op: name, params}`; `table.*` (sort/topk/aggregate)
доступен и YAML-плагинам, и Python-плагинам через один реестр.

### 2.6. Что именно задаёт YAML

| Поле | Назначение |
|---|---|
| `name`, `match.argv_prefix` | идентификация и диспетчер |
| `defaults`, `env`, `inject` | pre-rewrite (безопасные подстановки) |
| `hint`, `hint_ok` | подсказки агенту |
| `on_empty` | семантика пустого результата |
| `tests` | golden-кейсы `input → expected` |
| `capabilities` | какие инструменты нужны плагину |
| `line_ops` / `state_machine` | операции над строками, включая `table.*`; **игнорируются**, если рядом есть `plugin.py` |

### 2.7. Контракт и модель доверия

- **Валидация:** неизвестный ключ манифеста = ошибка при загрузке (сейчас молчит).
- **`capabilities`** проверяются при загрузке: нет инструмента → плагин не загружается,
  в отчёте причина.
- **Доверие:** все плагины считаются своими (встроенные и внешние) — **полный доступ,
  без opt-in флагов и реестров**. Код плагина исполняется с правами пользователя;
  это осознанное решение проекта (§0.1, вопрос 1).
- **Отказ и ошибки:** `keep_raw(doc)` или исключение в `transform` → fail-open,
  сырой вывод сохраняется.

### 2.8. ООП-структура и SOLID

```
OutputDoc ───────────┐
Table ───────────────┤
                     ▼
              Plugin (abstract)
              │ transform(doc) -> OutputDoc
              │ lines/group_by/treegroup/table/sort/topk/stats/critical/keep_raw
              ▼
      ConcretePlugin (plugin.py)

tools.Op (Protocol): __call__(doc) -> doc      REGISTRY[name] -> Op
```

| Принцип | Как соблюдается |
|---|---|
| **S** — единственная ответственность | каждый модуль `tools/` — одно семейство операций; `Plugin` — только анализ и решение, без I/O |
| **O** — открытость/закрытость | новые операции и плагины добавляются через реестр и наследование, без правки движка |
| **L** — подстановка Барбары Лисков | любой наследник `Plugin` взаимозаменяем в стадии движка (контракт `transform`) |
| **I** — разделение интерфейсов | маленькие протоколы: `Op` (операция), `Plugin` (точка решения); плагину не навязан лишний API |
| **D** — инверсия зависимостей | движок зависит от абстракций `Plugin`/`Op`, а не от конкретных плагинов; инструменты приходят через базовый класс |

## 3. Жизненный цикл вызова

```
load_manifests (обе формы)
  → pre_rewrite (defaults/inject/env)
  → subprocess + spill
  → generic: ansi → noise → json_compact
  → treegroup
  → Python-плагин: transform(doc)      ← новая стадия
      • иначе: state_machine → line_ops
  → on_empty → filter → chain
  → preview → safe-list → ratio-gate → critical recovery → errors-sidecar
  → metrics
```

- Ошибка `transform` → `failed_fail_open`, raw остаётся доступен (конституция 6.9).
- `ratio_gate`, critical recovery, sidecar — стадии ядра, плагин их не обходит.
- `view.bytes <= source.bytes` — обязательно.

## 4. Регламент для авторов плагинов

1. Плагин — **одна из двух форм**: один YAML или папка `manifest.yml` + `plugin.py`
   (класс-наследник `Plugin`).
2. Вход и выход — `OutputDoc`; никакого I/O внутри `transform`.
3. Детерминизм: никаких `time`/`random`/сети; одинаковый вход → одинаковый view.
4. Отказ — явный: `keep_raw(doc)` или `NotImplementedError` (плагин не загружается).
5. Потеря данных — только стандартными маркерами: `… [N lines omitted]`, `×N`, `…[cut]`.
6. `on_empty` — обязательная семантика пустого результата.
7. Минимум один golden-тест в `manifest.yml` (`tests:`).
8. Покрытие — 100% (`pyproject.toml: --cov-fail-under=100`).

## 5. Миграция

| Фаза | Что | Критерий готовности |
|---|---|---|
| **P0** | Валидация манифестов + отчёт по 51 файлу | опечатки находятся при загрузке; существующие проходят |
| **P1** | `tools/` + `OutputDoc` (без смены поведения) | golden-тесты байт-в-байт; покрытие 100% |
| **P2** | `Table` + `table.*`, `sort`, `topk`, `stats`, `group_files` (доступны и YAML, и Python) | golden-кейс «лог → таблица» |
| **P3** | Базовый `Plugin`, загрузчик `plugin.py`, стадия в движке | фичу можно включить/выключить; YAML-ONLY не изменился |
| **P4** | Миграция **всех 51** манифестов на папки одной фазой; `plugin.py` — где нужен Python-анализ | байт-в-байт совпадение golden; счётчики `verify_docs` обновлены |
| **P5** | Документация автора плагина + `verify_docs` | регламент §4 в `doc/state/05-plugin-engine.md` |

P0–P1 раньше P3: без контракта и `OutputDoc` Python-плагины не проверить.

## 6. Тесты и приёмка

- **Golden:** `input → expected` на каждый плагин; для таблиц — отдельные кейсы.
- **Детерминизм:** два прогона = одинаковый view (как trimhook TH-30).
- **Fail-open:** исключение в `transform` → raw, статус `failed_fail_open`, ошибок нет.
- **Загрузка:** и встроенные, и внешние плагины загружаются без флагов; неизвестный
  ключ → ошибка; `capabilities` без инструмента → не грузится.
- **Совместимость:** все 51 YAML-манифест проходят старые тесты без изменений.
- **Покрытие:** 100% на новых модулях.

## 7. Риски

| Риск | Митигация |
|---|---|
| Произвольный код плагина | принято: все плагины свои (полное доверие); защита — валидация, fail-open, запрет недетерминизма |
| +время на импорт модуля | загрузка один раз, кэш по `path+mtime`; в `--help` не импортировать |
| Нарушение детерминизма | запрет `time`/`random`/сети; тест двух прогонов |
| Поломка 51 манифеста при миграции | байт-в-байт golden-сравнение в P4; YAML-only путь не меняется |
| Счётчики в `verify_docs` (заhardcode 51) | обновить в P4 вместе с миграцией |
| Рост сложности движка | `process()` slim-down: стадия Python-плагина — 10 строк, логика в `Plugin` |

## 8. Что не меняем

- YAML остаётся обязательной частью плагина (метаданные, match, defaults, tests).
- Spill и сырые каналы не трогаем; исходник всегда доступен.
- `ratio_gate`, critical recovery, errors-sidecar — стадии ядра.
- Модели/эмбеддинги не появляются: все инструменты — строки/regex/арифметика.
- Токен-учёт (план 19) — отдельная работа, не блокирует эту.

## 9. Статус открытых вопросов

Все пять вопросов v2 решены (§0.1). Вопрос 2 (I/O плагина) подтверждён пользователем:
плагин видит только команду с атрибутами и её результат, работает через API
родительского класса, без чтения файлов.
