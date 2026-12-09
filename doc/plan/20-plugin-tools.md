# 20. Архитектура плагинов: Python-класс + YAML + инструменты вывода

**Статус:** план v3, P0 выполнен (`c6c8f07d`), остальные фазы не начаты · **Дата:** 2026-12-09 · **Замена:** v1 (только tools-API), v2 (открытые вопросы)
**Связанные:** [19-token-accounting.md](19-token-accounting.md) (токены — интеграция в §2.9),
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
- Плагин может иметь **дочерние плагины** по условиям (exit, атрибуты, статус, паттерны,
  токены) — цепочка обработки, вплоть до дерева (§2.10).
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
| 6 | Единицы учёта | **Токены — основная единица** статистики и расчёта экономии; байты и символы тоже считаются (совместимость/отладка); конфиг — ключи `*_tokens` (план 19) |
| 7 | Иерархия плагинов | **Да**: у плагина могут быть дочерние плагины по условиям, у тех — свои (рекурсивно); контракт тот же `transform(doc)`; срабатывает первый подходящий; циклы запрещены (§2.10) |
| 8 | Статус вывода | **Явный `status`** (`ok/empty/error/timeout/fail_open`); пусто **не равно** успеху; политика `on_empty` задаётся per-plugin (§2.2, §2.6) |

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
| Токен-учёт | эвристика `n//4` (`_metrics.py`), точного счёта нет — план 19 T1–T6 не начат |
| Иерархия плагинов | нет: каждый манифест обрабатывает вывод сам, ветвления по условию нет |
| Статус вывода | явного нет: пустой вывод обрабатывается на усмотрение стадии `on_empty` |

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
    command: list[str]           # полный argv вызова — обязательный вход
    attrs: dict                  # атрибуты вызова (--attr ...)
    text: str                    # текущий текст (для ребёнка — результат родителя)
    raw_text: str                # оригинальный вывод, неизменяемый
    original: str | None = None  # оригинал для выдачи модели (§2.2.1)
    streams: dict[str, str]      # stdout / stderr (оригинал)
    exit: int | None
    status: str                  # ok | empty | error | timeout | fail_open
    budget: int                  # потолок в токенах (см. §2.9)
    settings: dict               # per-plugin конфиг
    provenance: dict             # sha256, размер, путь спилла — только данные

    @property
    def lines(self) -> list[str]: ...
    @property
    def tokens(self) -> int: ...          # точный счёт (план 19), fallback n//4
    @property
    def chars(self) -> int: ...
    @property
    def bytes(self) -> int: ...
    def replace(self, text: str) -> "OutputDoc": ...
    def with_original(self, text: str | None = None) -> "OutputDoc": ...  # §2.2.1
```

- **Команда обязательна:** решения принимаются по `command` + `attrs` + `exit` + `status`
  + тексту; без команды плагин не вызывается.
- **`status` вычисляет движок до плагина** (L0, без чтения текста), приоритет:
  `fail_open` → `timeout` → `error` (exit ≠ 0) → `empty` (exit 0, вывода нет) → `ok`.
  Пустой вывод — **явный статус**, а не «успех».
- **`raw_text`** — оригинал как параметр: ребёнок видит и результат родителя (`text`),
  и оригинал (`raw_text`).
- Плагин получает и возвращает документ. Никакого I/O внутри плагина: файлы уже прочитаны
  движком, исходник доступен через `streams` и `provenance` (решение §0.1, вопрос 2).
  Все три единицы — токены, символы, байты — доступны плагину и метрикам (§2.9).

#### 2.2.1. Поле `original` — весь оригинальный вывод

Выжимка не всегда полезнее оригинала: иногда модели нужен весь вывод (мелкий вывод,
редкая команда, подозрительное сжатие), иногда — только он. Поэтому в контракт
добавляется явное поле `original`:

- **`original: str | None`** — полный оригинальный вывод (`raw_text`), который движок
  добавляет к результату **только если плагин его попросил**. По умолчанию `None` —
  поле не попадает в контекст вообще (нет накладных расходов).
- **Тривиально в коде плагина — один метод:**
  - `doc.with_original()` — выдать **только оригинал** (`text = ""`, `original = raw_text`);
  - `doc.with_original(digest)` — выдать **выжимку + оригинал** (`text = digest`,
    `original = raw_text`).
  `keep_raw(doc)` эквивалентен `doc.with_original()`.
- **YAML-политика `original`** (per-plugin, §2.6): `never` (по умолчанию), `always`
  (всегда добавлять оригинал к выжимке), `on_error` (только при `status: error`),
  `only` (только оригинал, выжимка не строится). Политика применяется движком
  **после** `transform`, поэтому YAML-плагину не нужен код.
- **Сериализация:** если `original` задан, в результат добавляется блок
  `original` (полный текст); если `text` пуст — блок один, без дублирования.
  Если `original` не задан — блока нет, как сегодня.
- **Бюджет:** `original` учитывается в `budget` отдельно; если оригинал не влезает —
  движок пишет маркер `… [original truncated, N tokens]`, а не теряет его молча.
- **Не путать:** `raw_text` — вход для плагина (анализ), `original` — выход для модели
  (что попадёт в контекст). Плагин может прочитать `raw_text`, ничего не выдав.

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
    def stats(self, values) -> dict: ...          # count/min/max/avg/p50/p95 — в токенах (§2.9)
    def critical(self, text) -> list[str]: ...    # reuse _critical.py
    def keep_raw(self, doc) -> OutputDoc: ...     # осознанный отказ
```

Публичный импорт: `from multi_cli.plugins import Plugin` (реализация — `_pyplugin.py`).
Дочерние плагины — такие же наследники `Plugin`; движок вызывает их по условиям (§2.10).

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
| `name`, `match.argv_prefix` | идентификация и диспетчер: плагин **привязан к команде** |
| `defaults`, `env`, `inject` | pre-rewrite (безопасные подстановки) |
| `hint`, `hint_ok` | подсказки агенту |
| `on_empty` | политика пустого вывода: `ok` (пусто ожидаемо) / `warn` (подозрительно, default) / `error` (недопустимо) / `original` (показать как есть) |
| `original` | политика выдачи оригинала: `never` (default) / `always` / `on_error` / `only` (§2.2.1) |
| `caption` | короткая подпись для модели (≤ 80 символов): что плагин делает с выводом |
| `tests` | golden-кейсы `input → expected` |
| `capabilities` | какие инструменты нужны плагину |
| `children` | дочерние плагины с условиями `when` (§2.10) |
| `line_ops` / `state_machine` | операции над строками, включая `table.*`; **игнорируются**, если рядом есть `plugin.py` |

### 2.7. Контракт и модель доверия

- **Валидация:** неизвестный ключ манифеста = ошибка при загрузке (P0: реализовано —
  манифест с опечаткой загружается, ошибка попадает в `manifest_errors()`; strict-режим
  бросает `ManifestError`).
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
              │ children (по условиям §2.10)
              ▼
      ChildPlugin (plugin.py)  ──  и далее рекурсивно

tools.Op (Protocol): __call__(doc) -> doc      REGISTRY[name] -> Op
```

| Принцип | Как соблюдается |
|---|---|
| **S** — единственная ответственность | каждый модуль `tools/` — одно семейство операций; `Plugin` — только анализ и решение, без I/O |
| **O** — открытость/закрытость | новые операции и плагины добавляются через реестр и наследование, без правки движка |
| **L** — подстановка Барбары Лисков | любой наследник `Plugin` взаимозаменяем в стадии движка (контракт `transform`) |
| **I** — разделение интерфейсов | маленькие протоколы: `Op` (операция), `Plugin` (точка решения); плагину не навязан лишний API |
| **D** — инверсия зависимостей | движок зависит от абстракций `Plugin`/`Op`, а не от конкретных плагинов; инструменты приходят через базовый класс |

### 2.9. Токен-учёт: токены, символы, байты

- **Источник истины** — `multi_cli/tokens.py` (план 19): `count(text) -> int`,
  `source = "tiktoken" | "heuristic"`, ленивая загрузка, кэш по `sha256` текста.
- **`OutputDoc` несёт все три единицы:** `tokens`, `chars`, `bytes` — плагин и инструменты
  могут опираться на любую, но статистика и лимиты — в токенах.
- **Статистика и расчёты — в токенах:** `stats()`, `--gain`, `max_output_tokens`,
  `min_input_tokens`, `truncate_line_tokens`, `row.inline_max_tokens`.
- **Экономия считается на токенах:** `saved = raw_tokens - view_tokens`,
  `saved_pct = saved / raw_tokens`; байты и символы записываются рядом для совместимости.
- **Конфиг:** новые ключи с суффиксом `*_tokens` (план 19 §4), старые `_bytes`/символьные
  ключи деприкейтнуты; при одновременном указании приоритет у `*_tokens`.
- **Метрики:** в каждой записи и `_meta` — `tokens_count`, `tokens_est`, `tokens_source`
  (план 19 T3); `ratio_gate` остаётся безразмерной долей.

### 2.10. Дочерние плагины — обработка по условиям

Плагин может иметь **дочерние плагины**: после `transform` родителя движок выбирает
дочерний по условию и передаёт ему документ; дочерний обрабатывает вывод дальше и сам
может иметь детей — получается дерево обработки.

```yaml
# manifest.yml плагина юнит-тестов
name: pytest
children:
  - name: pytest/empty          # тесты не вывели ничего — подозрительно
    when: { status: empty }
    plugin: empty.py            # hint: "тесты не запустились?"
  - name: pytest/errors         # одна или более ошибок
    when: { status: error }
    plugin: errors.py           # список фейлов
    children:                   # у дочернего — свои дети по условиям
      - name: pytest/errors/one
        when: { match: "^=+ (FAILURES|ERRORS) =+$", count: 1 }
        plugin: one_error.py
      - name: pytest/errors/many
        when: { match: "^=+ (FAILURES|ERRORS) =+$" }
        plugin: many_errors.py
  - name: pytest/ci             # специализация по атрибутам вызова
    when: { attrs: { mode: ci }, status: ok }
    plugin: ci.py               # компактный CI-summary
  - name: pytest/local
    when: { attrs: { mode: local }, status: ok }
    plugin: local.py            # подробные фейлы
```

Правила:

1. **Контракт тот же:** дочерний — обычный `Plugin` со своим `transform(doc) -> OutputDoc`;
   получает документ, возвращённый родителем (`text`), и оригинал (`raw_text`).
2. **Условие `when`** — детерминированный предикат по `OutputDoc`: `status`, `exit`
   (значение или `!=0`), `attrs` (комбинации атрибутов вызова), `match`/`not_match`
   (регэксп по тексту, `count` — число вхождений), `tokens` (пороги `min`/`max`).
   Никакого времени, случайности, сети.
3. **Выбор:** дети проверяются по порядку объявления; срабатывает **первый** подходящий
   (`mode: first`, по умолчанию). Опционально `mode: all` — все подходящие по очереди.
4. **Ни один не подошёл** — документ остаётся таким, каким его вернул родитель;
   опционально можно указать `default`-ребёнка.
5. **Рекурсия и защита:** у дочернего могут быть свои `children`; **циклы запрещены**,
   глубина ограничена (8 уровней) — проверяется при загрузке манифеста.
6. **Общий бюджет:** `budget` (в токенах) один на всю цепочку; каждый уровень видит остаток.
7. **Fail-open:** ошибка на любом уровне → сырой вывод для всей цепочки,
   статус `failed_fail_open`.
8. **YAML-only дети:** дочерний может быть и без `plugin.py` — тогда его обработка
   это его `state_machine`/`line_ops`.
9. В `processing.applied[]` пишется путь цепочки: `pytest > pytest/errors > pytest/errors/many`.

### 2.11. Уровни решений и подготовка данных для модели

**Три уровня решений:**

| Уровень | На чём решает | Текст читается? | Примеры |
|---|---|---|---|
| **L0 — метаданные** | `command`, `attrs`, `exit`, `status`, `tokens`/`bytes`, `budget` | **нет** | выбор ребёнка по `status`/`attrs`; `on_empty`; пропуск мелкого вывода; бюджет |
| **L1 — текст** | один детерминированный проход: regex, line ops, таблицы, счётчики | да | «N passed», список фейлов, таблицы, дедуп |
| **L2 — сырой результат** | спилл | — | только ядро: ratio-gate, critical recovery, sidecar |

Правила:

- **Metadata first:** при выборе ветки/ребёнка сначала вычисляются L0-условия
  (`status` → `exit` → `attrs` → `tokens`), и только если они не решили — L1 (`match`).
- **Пусто — не успех:** `status: empty` — явное состояние; реакция задаётся политикой
  `on_empty` (§2.6), а не подразумевается.
- **Плагины привязаны к команде:** семейство (`argv_prefix`) + специализации детей
  по комбинациям атрибутов (`mode`, `env`, флаги).
- **Контракт полезности:** плагин готовит для модели не «сжатый текст», а структурную
  выжимку по своей предметной области. Для тестов: `total/passed/failed/skipped`
  + список фейлов (имя + первая строка ошибки) + `status` + duration, если есть.
  Оригинал всегда доступен через `raw_text` и спилл.

**Случаи, которые закрываются без анализа текста (L0):**

1. Пустой вывод + exit 0 → `status: empty` → политика `on_empty` (ок/предупреждение/ошибка).
2. Пустой вывод + exit ≠ 0 → `status: error` → критический путь ядра (stderr, recovery).
3. exit ≠ 0 → выбор ребёнка `errors` по `status`/`exit` — ветвление до чтения текста.
4. Атрибуты вызова (`mode=ci`) → выбор ребёнка по `attrs` — без текста.
5. Маленький вывод (`tokens < min_input_tokens`) → пропуск обработки, view = source.
6. Бюджет исчерпан → решение об усечении по счётчику токенов.
7. Команда без манифеста → generic-путь без семантической обработки.
8. Таймаут/процесс убит → `status: timeout`, плагин не вызывается.
9. Бинарный/нераспознанный вывод → generic-детект; плагин может отказаться (`keep_raw`).

### 2.12. Ассортимент плагинов и алгоритм выбора

Плагины создаются не «под все команды», а под те, где (а) много токенов вывода,
(б) вывод имеет структуру и (в) результат меняет действие модели. Ассортимент
**выводится из измерений**, а не из списка «хотелок».

**Источники данных:**

1. **Бенчмарк** — `benchmark/15-benchmark-report.md` и `scripts/bench_representative.py`:
   13 команд, raw 99 962 → view 9 162 оценки токенов (−90,8%). Экономия концентрируется
   в крупных чтениях и тестах; это подтверждает приоритет, но не заменяет статистику
   реальных вызовов.
2. **История Kilo** — `scripts/kilo_history_stats.py` читает `kilo.db` (read-only,
   схема — `doc/kilo-code-logs.md`) одним проходом и по **всем сессиям** считает:
   уникальные команды, наборы атрибутов (`--attr`, флаги), повторы, размеры вывода
   (символы/байты/оценка токенов), ошибки и пустые выводы. Его таблица — вход алгоритма.
3. **Внешние частоты** — `research/01-commands-statistics.md`, `01b`, `06-plugin-candidates.md`
   (TraceLab, SWE-chat, nilenso) и покрытие конкурентов (`research/02`, `05`).
4. **Текущие 51 манифест** — база ассортимента; новые семьи берутся из research/06.

**Алгоритм выбора (детерминированный, воспроизводимый):**

```
для каждого семейства f из статистики:
    impact(f)  = tokens_total(f) / tokens_total(all)     # доля токенов вывода
    volume(f)  = calls(f) / calls(all)                   # доля вызовов
    spread(f)  = unique_attr_sets(f)                     # сколько специализаций нужно
    risk(f)    = error_rate(f) + empty_rate(f)           # где нельзя терять факты
    size(f)    = p95_tokens_per_call(f)                  # крупный ли один вызов

1. Обязательный минимум (корректность): тесты, git, сборка/линт, пакетные
   менеджеры, HTTP/curl — включаются всегда, даже при малом объёме вывода:
   ошибка или пустой вывод в них меняет действие модели.
2. Порог объёма: tokens_total(f) >= max(1000, 0.01 * total) ИЛИ volume(f) >= 0.02.
3. Сжимаемость (оценка по классу, подтверждается golden-кейсом):
   тесты 0.85–0.95; git 0.50–0.80; lint/build 0.60–0.90; чтение 0.70–0.95;
   прочее 0.30–0.60.
4. Стоимость специализаций: если spread(f) > 20 — не плодить 20 детей; выбрать
   топ-N наборов атрибутов, покрывающих >= 95% вызовов; остальные — семейный плагин.
5. Приоритет: priority = impact * compressibility * (1 + risk); сортировка по
   убыванию; в план попадают первые K + обязательный минимум.
6. Каждый плагин получает caption — короткую подпись для модели (<= 80 символов),
   что он делает с выводом.
```

**Атрибутные наборы.** Скрипт отдаёт `signatures` — `(family, attrs)` с числом вызовов
и токенами. Для семейства выбираются наборы, покрывающие ≥ 95% вызовов
(например `pytest + [-q]`, `pytest + [--attr mode=ci]`, `git status + [--short]`,
`git log + [--oneline]`); они становятся условиями `when` дочерних плагинов (§2.10).
Остальные вызовы обрабатывает семейный плагин без детей. Так покрываются **все**
команды и **все** атрибутные наборы: у каждого вызова есть семейный плагин,
а частые специализации получают собственного ребёнка.

**Начальный ассортимент** (числа — из бенчмарка и research/06; уточняются прогоном
`scripts/kilo_history_stats.py` на реальной базе). В колонке «Манифесты» — какие
из текущих 51 покрывает строка; «новый» — кандидат из research/06.

| Семейство | `argv_prefix` | Манифесты (51) | Атрибутные наборы (дети) | Плагин / `caption` | Приоритет |
|---|---|---|---|---|---|
| pytest / unittest | `[pytest]`, `[python, -m, pytest]`, `[python, -m, unittest]` | `test/pytest`, `test/pytest-module` | `-q`; `--attr mode=ci`; `--attr mode=local` | `test/pytest`: «тесты: total/passed/failed/skipped + первые строки ошибок» | 1 |
| jest / vitest / npm test | `[npx, jest]`, `[npx, vitest]`, `[npm, test]` | `test/jest`, `test/jest-npx` (+ новый vitest/npm-test) | `--watch`; `--coverage` | `test/jest`: «тесты: упавшие + summary» | 2 |
| прочие тест-раннеры | `[go, test]`, `[cargo, test]` | `test/go-test`, `test/cargo-test` | `--json`; `--nocapture` | `test/*`: «тесты: итог + упавшие» | 3 |
| git status/diff/log/show | `[git, status]`, `[git, diff]`, `[git, log]`, `[git, show]` | `git/status`, `git/diff`, `git/log`, `git/show` | `--short`; `--oneline`; `--stat` | `git/*`: «git: изменённые файлы / коммиты / hunk-выжимка» | 4 |
| git (остальное) | `[git, add\|commit\|push\|branch\|remote\|stash\|blame]` | `git/_parent`, `git/add`, `git/blame`, `git/branch`, `git/commit`, `git/push`, `git/remote`, `git/stash` | `--short`; `--oneline` | `git/*`: «git: результат операции + список ссылок» | 5 |
| ruff / clippy / eslint / tsc / mypy / prettier | `[ruff]`, `[cargo, clippy]`, `[eslint]`, `[tsc]`, `[mypy]`, `[prettier]` | `lint/ruff`, `lint/clippy`, `lint/eslint`, `lint/tsc`, `lint/mypy`, `lint/prettier` | `--fix`; `--format` | `lint/*`: «линт: файл:строка + правило, группировка по типу» | 6 |
| cargo / make / go build | `[cargo, build]`, `[cargo]`, `[make]`, `[go, build]` | `build_ops/cargo`, `build_ops/cargo-build` (+ новый make/go-build) | `--release`; `-j` | `build/*`: «сборка: ошибки компиляции + итог» | 7 |
| npm install / pip / uv | `[npm, install]`, `[npm, i]`, `[pip, install]`, `[uv, sync]` | `build_ops/npm-install`, `build_ops/npm-i`, `pkg/pip-install`, `pkg/pip3-install` (+ новый uv) | `--frozen`; `-q` | `pkg/*`: «установка: добавлено/изменено, итог» | 8 |
| npm run / npm ls | `[npm, run]`, `[npm, ls]` | `build_ops/npm-run`, `pkg/npm-ls` | `--json`; `--depth` | `pkg/*`: «скрипт: итог + ошибки» | 9 |
| docker ps / logs / build / kubectl | `[docker, ps]`, `[docker, logs]`, `[docker, build]`, `[kubectl]` | `docker/ps`, `docker/logs`, `docker/kubectl`, `build_ops/docker-build` | `--format`; `-f` | `docker/*`: «docker: состояние контейнеров / хвост лога» | 10 |
| gh pr / run / api | `[gh, pr]`, `[gh, run]`, `[gh, api]` | `gh/pr`, `gh/run`, `gh/run-view`, `gh/api` | `--json`; `--list` | `gh/*`: «gh: список PR/прогонов + статус» | 11 |
| чтение (cat/head/tail/sed/nl) | `[cat]`, `[head]`, `[tail]`, `[sed]`, `[nl]` | `read/cat`, `read/head`, `read/tail`, `read/sed`, `read/nl` | `-n`; диапазоны | `read/*`: «файл: нужный диапазон, счётчики» | 12 |
| поиск (grep/rg/find/ls/tree) | `[grep]`, `[rg]`, `[find]`, `[ls]`, `[tree]` | `search/grep`, `search/rg`, `search/find`, `search/ls`, `search/tree` | `-n`; `-l`; `--json` | `search/*`: «поиск: файлы/строки, группировка» | 13 |
| curl / HTTP | `[curl]` | `build_ops/curl` | `-s`; `-I`; `-w` | `build/curl`: «HTTP: статус, размер, ошибки» | 14 |
| shell-error (контентный) | без префикса — по `status: error` | — (новый) | — | `generic/shell-error`: «команда не найдена / доступ / синтаксис» | обязательный |

Числа приоритета — не константа: после прогона скрипта на `kilo.db` таблица
пересобирается по `priority` (п. 5), а семейства ниже порога уходят в generic.
Плагин без подтверждённой потребности не пишется: сначала статистика, потом код.

## 3. Жизненный цикл вызова

```
load_manifests (обе формы)
  → pre_rewrite (defaults/inject/env)
  → subprocess + spill
  → статус: ok | empty | error | timeout | fail_open     ← L0, до плагина
  → generic: ansi → noise → json_compact
  → treegroup
  → Python-плагин: transform(doc)      ← новая стадия
      • выбор дочернего по `when` (status → exit → attrs → tokens → match) → рекурсивно
      • иначе: state_machine → line_ops
  → on_empty (политика) → filter → chain
  → preview → safe-list → ratio-gate → critical recovery → errors-sidecar
  → metrics (tokens_count/est/source + chars + bytes)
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
6. `on_empty` — обязательная политика пустого результата (`ok/warn/error/original`).
7. Дочерние плагины — только по детерминированным условиям `when`; циклы запрещены.
8. Минимум один golden-тест в `manifest.yml` (`tests:`).
9. `original` — политика выдачи оригинала (`never/always/on_error/only`, §2.2.1);
   по умолчанию оригинал в контекст не попадает.
10. `caption` — короткая подпись для модели (≤ 80 символов): что плагин делает с выводом.
11. Ассортимент — только по статистике (§2.12): перед новым плагином показать
    `calls`/`tokens`/`unique_attr_sets` из `kilo_history_stats.py` или research/06.
9. Покрытие — 100% (`pyproject.toml: --cov-fail-under=100`).

## 5. Миграция

| Фаза | Что | Критерий готовности |
|---|---|---|
| **P0** | Валидация манифестов + отчёт по 51 файлу | **выполнено** (`c6c8f07d`): неизвестный ключ = ошибка, `verify_manifests.py`, 51/51 чистые |
| **P1** | `tools/` + `OutputDoc` с `command`/`status`/`tokens`/`chars`/`bytes` (без смены поведения) | golden-тесты байт-в-байт; покрытие 100% |
| **P2** | `Table` + `table.*`, `sort`, `topk`, `stats` (в токенах), `group_files` (доступны и YAML, и Python) | golden-кейс «лог → таблица»; `stats` и `--gain` в токенах |
| **P3** | Базовый `Plugin`, загрузчик `plugin.py`, **иерархия `children`**, стадия в движке | фичу можно включить/выключить; YAML-ONLY не изменился |
| **P4** | Миграция **всех 51** манифестов на папки одной фазой; `plugin.py` — где нужен Python-анализ; `children` — где полезно (pytest: empty/errors/ci/local) | байт-в-байт совпадение golden; счётчики `verify_docs` обновлены |
| **P5** | Документация автора плагина + `verify_docs` | регламент §4 в `doc/state/05-plugin-engine.md` |

P0–P1 раньше P3: без контракта и `OutputDoc` Python-плагины не проверить.

Токен-учёт — план 19 (T1–T6); в этой архитектуре он закреплён точками интеграции §2.9:
`OutputDoc.tokens/chars/bytes`, `stats` и `--gain` в токенах, конфиг `*_tokens`.

## 6. Тесты и приёмка

- **Golden:** `input → expected` на каждый плагин; для таблиц — отдельные кейсы.
- **Детерминизм:** два прогона = одинаковый view (как trimhook TH-30).
- **Fail-open:** исключение в `transform` → raw, статус `failed_fail_open`, ошибок нет.
- **Загрузка:** и встроенные, и внешние плагины загружаются без флагов; неизвестный
  ключ → ошибка; `capabilities` без инструмента → не грузится.
- **Токены:** golden-счета (ru/en/json/cli), детерминизм (2 прогона = 1 число), fallback
  на эвристику без `tiktoken`; экономия (`saved`, `saved_pct`) считается на токенах.
- **Иерархия:** первый подходящий ребёнок; ни один не подошёл → документ родителя;
  `mode: all`; цикл и глубина > 8 → ошибка загрузки; fail-open на любом уровне;
  общий `budget` по цепочке; путь в `processing.applied[]`.
- **Статус и пусто:** `empty` ≠ `ok`; политика `on_empty` (`ok/warn/error/original`)
  применяется до плагина; ребёнок по `status: empty` выбирается без чтения текста.
- **Оригинал:** `original` по умолчанию не выдаётся; `doc.with_original()` даёт только
  оригинал, `doc.with_original(digest)` — выжимку + оригинал; YAML-политики
  `never/always/on_error/only` дают тот же результат без кода; `original` учитывается
  в бюджете и усекается маркером, а не молча.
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
| Токены: +101 мс загрузки рангов, смена словаря | лениво один раз на процесс, кэш по `sha256`; `tokens_source` в записях (план 19) |
| Циклы/глубина иерархии `children` | валидация при загрузке: цикл и глубина > 8 — ошибка, плагин не грузится |
| Пустой вывод принят за успех | явный `status: empty` + политика `on_empty`; golden-тесты на пустые кейсы |

## 8. Что не меняем

- YAML остаётся обязательной частью плагина (метаданные, match, defaults, tests).
- Spill и сырые каналы не трогаем; исходник всегда доступен.
- `ratio_gate`, critical recovery, errors-sidecar — стадии ядра.
- Модели/эмбеддинги не появляются: все инструменты — строки/regex/арифметика.
- Токен-учёт: реализация — план 19 (T1–T6), здесь только точки интеграции (§2.9).

## 9. Статус открытых вопросов

Вопросы v2 решены (§0.1). Вопрос 2 (I/O плагина) подтверждён пользователем: плагин
видит только команду с атрибутами и её результат, работает через API родительского
класса, без чтения файлов. Добавлены решения: 6 (единицы учёта), 7 (иерархия
дочерних плагинов), 8 (явный статус вывода; пусто не равно успеху; политика
`on_empty` per-plugin). Уровни решений и контракт полезности — §2.11.
Ассортимент плагинов выводится из измерений: алгоритм — §2.12, скрипт статистики
истории Kilo — `scripts/kilo_history_stats.py`, поле `original` — §2.2.1.
**P0 (валидация манифестов) выполнен** — `c6c8f07d`; следующие фазы требуют
подтверждения.
