# 20. Архитектура плагинов: Python-класс + инструменты вывода (YAML удалён)

**Статус:** план v4 (Python-only), P0 выполнен (`c6c8f07d`), остальные фазы не начаты · **Дата:** 2026-12-09 · **Замена:** v1 (только tools-API), v2 (открытые вопросы), v3 (две формы)
**Связанные:** [19-token-accounting.md](19-token-accounting.md) (токены — интеграция в §2.9),
`doc/constitution.md` 2.8 (без тяжёлых зависимостей), 6.4 (детерминизм), 6.1 (форма плагина)

## 0. Решение (что меняется)

Плагин — **единственная форма: Python-класс в папке** (решение 2026-12-09: полный отказ
от YAML-манифестов; мотивация — одна ветка кода, реальный язык вместо DSL, удаление
снапшота/валидатора/интерпретатора `line_ops`):

```
multi_cli/plugins/<domain>/<name>/
  plugin.py        # class X(Plugin): name, argv_prefix, transform(doc), TESTS, children
```

- **Класс** наследует базовый `Plugin`: метаданные — атрибуты класса (`name`,
  `argv_prefix`, `on_empty`, `original`, `answers`, `caption`, `capabilities`,
  `TESTS`, `children`), анализ — `transform(doc)`.
- Плагин **анализирует и принимает решение**: может вернуть изменённый текст, оставить
  исходный, вернуть таблицу или отказаться от обработки (`keep_raw`).
- Плагин может иметь **дочерние плагины** по условиям (exit, атрибуты, статус, паттерны,
  токены) — цепочка обработки, вплоть до дерева (§2.10).
- Все 51 существующий YAML-манифест **конвертируется в классы одной фазой** (P4) под
  байт-в-байт golden; YAML-DSL (`line_ops`, `state_machine`, `extends`, снапшот,
  `verify_manifests.py`) после конвертации **удаляется**.

## 0.1. Решения по открытым вопросам v2

| # | Вопрос | Решение |
|---|---|---|
| 1 | Доверие к внешним Python-плагинам | **Полное доверие** — все плагины свои; флаг `MULTI_CLI_PYTHON_PLUGINS` и реестр trusted-dirs не нужны |
| 2 | I/O плагина | **Только `OutputDoc`**: плагин видит лишь команду (со всеми атрибутами) и её результат, работает только через методы родительского класса; никакого чтения файлов |
| 3 | Миграция 51 манифеста | **Все сразу**, одной фазой (P4): YAML → Python-классы, байт-в-байт golden-сравнение; затем YAML-DSL удаляется |
| 4 | Форма плагина | **Только Python-класс в папке** (`plugin.py`); YAML-манифесты и вторая форма удалены — одна ветка кода, метаданные атрибутами класса |
| 5 | Базовый класс | Публичный импорт `from multi_cli.plugins import Plugin`; реализация — `multi_cli/plugins/_pyplugin.py`; чистая ООП-иерархия по SOLID (§2.8) |
| 6 | Единицы учёта | **Токены — основная единица** статистики и расчёта экономии; байты и символы тоже считаются (совместимость/отладка); конфиг — ключи `*_tokens` (план 19) |
| 7 | Иерархия плагинов | **Да**: у плагина могут быть дочерние плагины по условиям, у тех — свои (рекурсивно); контракт тот же `transform(doc)`; срабатывает первый подходящий; циклы запрещены (§2.10) |
| 8 | Статус вывода | **Явный `status`** (`ok/empty/error/timeout/fail_open`); пусто **не равно** успеху; политика `on_empty` задаётся per-plugin (§2.2, §2.6) |

## 1. Текущее состояние (факты)

| Факт | Значение |
|---|---|
| Манифестов | 51 (`multi_cli/plugins/*/manifests/*.yml`) — источник для конвертации в классы (P4) |
| Python-плагинов | 0 |
| Валидация манифеста | **P0 выполнен:** неизвестный ключ = ошибка в `manifest_errors()`, strict-режим — `ManifestError`; `scripts/verify_manifests.py` (51/51 чистые). После конвертации валидация переносится на атрибуты класса |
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

Единственная форма — **папка с Python-классом**:

```
multi_cli/plugins/<domain>/<name>/
  plugin.py        # class X(Plugin): name, argv_prefix, transform(doc), TESTS, children
```

Метаданные — атрибуты класса, анализ — `transform(doc)`; YAML-манифестов нет.
Новые встроенные плагины — только так; после P4 все 51 существующих конвертированы
в классы, старые YAML-файлы удалены. Полная структура файлов, анатомия класса
и примеры вывода — [`20-examples.md`](20-examples.md).

**Область действия:** плагины вызываются для **exec-строк** (команда +
stdout/stderr). Строки `--read` обрабатываются отдельным контуром `_process_read`
(`_engine.py:219-300`), плагины там не применяются — это не дефект, а граница.

**Каталоги загрузки (drop-in: «закинул в папку — работает»):**

| Приоритет | Каталог | Форма |
|---:|---|---|
| 1 | `MULTI_CLI_PLUGINS` (через `:`, как сегодня) | папка `plugin.py` |
| 2 | `<cwd>/.multi-cli/plugins/` | папка `plugin.py` |
| 3 | `${XDG_CONFIG_HOME:-~/.config}/multi-cli/plugins/` | папка `plugin.py` |
| 4 | встроенные `multi_cli/plugins/<domain>/<name>/` | папка `plugin.py` |

Правила: каталоги 2–3 **автоматические** — никаких флагов, реестров и
«trusted-dirs»; плагин появляется в следующем процессе (кеш — на процесс).
Доверие полное (§2.7): код из drop-in исполняется с правами пользователя.
Валидация общая: неизвестный атрибут класса — ошибка, `capabilities` проверяются.
Одинаковый `name` — побеждает каталог с высшим приоритетом, в отчёт пишется
`shadowed: <name>` (пользователь может переопределить встроенный плагин).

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
    def clear_original(self) -> "OutputDoc": ...                          # §2.2.1
```

- **Команда обязательна:** решения принимаются по `command` + `attrs` + `exit` + `status`
  + тексту; без команды плагин не вызывается.
- **`status` вычисляет движок до плагина** (L0, без чтения текста), приоритет:
  `fail_open` → `timeout` → `error` (exit ≠ 0) → `empty` (exit 0, вывода нет) → `ok`.
  Пустой вывод — **явный статус**, а не «успех».
- **`status` — производный статус документа, а не row.** `row.status` остаётся
  `ok|error|timeout|skipped` (контракт `doc/state/11-data-formats.md`); `OutputDoc.status`
  не записывается в row и не меняет exit. Соответствие:

| `row.status` / `processing.state` | `OutputDoc.status` | Плагин вызывается? |
|---|---|---|
| `ok`, exit 0, текст пустой | `empty` | да (если `on_empty` не запретил) |
| `ok`, exit 0, текст есть | `ok` | да |
| `error` | `error` | да, если `handles_failure` |
| `timeout` | `timeout` | нет |
| `skipped` | `skipped` | нет |
| `failed_fail_open` | `fail_open` | нет (уже отработал fail-open) |

- **Guard входа:** если `raw_text` больше `plugin.max_input_bytes` (по умолчанию
  1 МБ), плагин не вызывается, `processing.state=skipped_plugin_input`, raw сохраняется.
  Это защищает от OOM/лагов на гигантских логах (практика agentgrep: bounded capture).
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
- **Политика `original`** (атрибут класса, per-plugin, §2.6): `never` (по умолчанию),
  `always` (всегда добавлять оригинал к выжимке), `on_error` (только при
  `status: error`), `only` (только оригинал, выжимка не строится). Политика применяется
  движком **после** `transform`, поэтому отдельный код для неё не нужен.
- **Сериализация:** если `original` задан, в результат добавляется блок
  `original`; если `text` пуст — блок один, без дублирования.
  Если `original` не задан — блока нет, как сегодня.
- **Ref-режим для крупного оригинала:** `original` публикуется как `{text}` только
  при размере ≤ `original.max_inline_bytes` (по умолчанию 64 КБ); иначе —
  `{path, bytes, lines, sha256}` + маркер, а полный текст остаётся в spill.
  Это сохраняет «полный оригинал» доступным, не раздувая row и контекст.
- **`original` вне `view`:** digest-гейт (`view.bytes <= source.bytes`, 6.23) и
  `ratio_gate` применяются к **digest**; `original` — отдельное поле, поэтому
  `digest + original` не отбрасывается как «больше источника». Режим `original`-only
  не создаёт `view` и обходит `ratio_gate` (`processing.state=original_only`).
- **Приоритет:** pass-through одиночной короткой команды (4.20) и дубли (`dup_of`)
  приоритетнее — `original` для них не публикуется, чтобы не дублировать уже
  отданный текст и не публиковать пустой канал.
- **Бюджет:** `original` учитывается в `budget` отдельно; если оригинал не влезает —
  движок пишет маркер `… [original truncated, N tokens]`, а не теряет его молча.
- **Порог для `original`:** `original.min_raw_tokens` (по умолчанию 200) — если
  raw меньше порога, оригинал не прикрепляется даже при `always`/`on_error`:
  иначе `digest + original` может быть больше raw (бенчмарк: `test-fail`
  −46,8%, `build-error` −142,5%).
- **Семантика методов:** `replace(text)` сохраняет уже установленный `original`;
  `with_original()`/`with_original(digest)` устанавливает его; `clear_original()`
  снимает. `keep_raw(doc)` ≡ `doc.with_original()`.
- **Не путать:** `raw_text` — вход для плагина (анализ), `original` — выход для модели
  (что попадёт в контекст). Плагин может прочитать `raw_text`, ничего не выдав.

### 2.3. Базовый класс `Plugin`

```python
class Plugin:
    # --- метаданные (атрибуты класса; валидируются при загрузке) ---
    name: str = ""                          # "test/pytest"
    argv_prefix: tuple[str, ...] = ()       # ("pytest",) — привязка к команде
    capabilities: tuple[str, ...] = ()      # объявляет, какие инструменты нужны
    on_empty: str | dict = "warn"           # строка-сообщение или {policy, message}
    original: str | dict = "never"          # never/always/on_error/only (+min_raw_tokens)
    caption: str = ""                       # ASCII English, <= 80
    answers: str | None = None              # вопрос из закрытого списка 6.18
    handles_failure: bool = False
    streams: str = "stdout"                 # stdout | stderr | both
    exclude_argv: tuple[str, ...] = ()
    tests: tuple[dict, ...] = ()            # golden-кейсы input -> expected
    children: tuple[dict, ...] = ()         # дочерние плагины с `when`

    def __init__(self, cfg: dict): ...

    # точка решения — единственный обязательный метод
    def transform(self, doc: OutputDoc) -> OutputDoc:
        raise NotImplementedError

    # --- рендер и анализ: тонкий сахар над tools/ (§2.3.1) ---
    def table(self, lines, regex) -> "Table": ...
    def treegroup(self, lines, levels) -> "Node": ...
    def critical(self, text) -> list[str]: ...        # reuse _critical.py
    def render_kv(self, mapping) -> str: ...          # "k: v" по строкам
    def render_counts(self, counts) -> str: ...       # "passed=3 failed=0 ..."
    def render_section(self, title, lines) -> str: ...
    def verdict(self, doc, ok=(), fail=()) -> str: ...  # ok|failed|partial|unknown
    def keep_raw(self, doc) -> OutputDoc: ...         # осознанный отказ
```

Публичный импорт: `from multi_cli.plugins import Plugin` (реализация — `_pyplugin.py`).
Дочерние плагины — такие же наследники `Plugin`; движок вызывает их по условиям (§2.10).
`doc.lines` — свойство документа; отдельного `Plugin.lines(doc)` больше нет.

### 2.3.1. Универсальный API: что получает любой плагин

Принцип разделения (SOLID, §2.8): **`OutputDoc`** — данные, запросы к тексту и
эмиссия результата; **`Plugin`** — оркестрация и рендер; **`tools/`** — чистые
функции, которые переиспользуют и плагины, и CLI. Всё детерминированно, без I/O.

Обоснование — реальное использование в 51 манифесте: `truncate_line_at` — 41,
`remove_lines` — 15, `strip_lines_matching` — 8 (семантически дубль `remove_lines`),
`group_by` — 7, `keep_lines` — 4, `replace` — 3, `head`/`tail` — 2, `state_machine` — 5,
`hint` — 46, `preview_*` — 10. Ниже — перенос этих потребностей на Python.

**A. Запросы к тексту — методы `OutputDoc`**

| Метод | Что делает | Покрывает |
|---|---|---|
| `doc.text` / `doc.raw_text` / `doc.lines` | очищенный текст, оригинал, строки | вход плагина |
| `doc.stderr_text`, `doc.status`, `doc.exit_code`, `doc.argv`, `doc.attrs`, `doc.attr(k, default)` | потоки, статус, команда и её атрибуты | `streams`, `when.attrs` |
| `doc.grep(pattern) -> list[str]` | строки по регэкспу | `keep_lines` (4) |
| `doc.keep(*patterns)` / `doc.drop(*patterns)` | оставить/убрать строки | `keep_lines`, `remove_lines` (15), `strip_lines_matching` (8) |
| `doc.first(n)` / `doc.last(n)` | первые/последние n строк | `head`/`tail` (2), preview |
| `doc.from_marker(pattern)` | от первого совпадения до конца | `from_marker` (FAILURES) |
| `doc.between(start, end=None)` | секция между маркерами | `state_machine` (5): FAILURES, `npm ERR!`, cargo error, docker step |
| `doc.count(pattern) -> int` | число вхождений | счётчики |
| `doc.counts(**named) -> dict[str,int]` | именованные счётчики (`passed=r"(\d+) passed"`) | pytest/jest/cargo totals |
| `doc.extract(pattern, group=1, default=None)` / `doc.findall(...)` / `doc.numbers(pattern)` | первое значение, все значения, числа | версии, счётчики, размеры |
| `doc.group_by(key_pattern) -> dict[str,list[str]]` | группировка строк по ключу | `group_by` (7) |
| `doc.tree(levels, mode="counts", max_nodes=20, max_lines=3) -> Node` | **иерархическое дерево со счётчиками**: уровни — упорядоченные regex, один проход (перенос `_treegroup.build` в `tools/group.py`) | дерево логов: session → file → test; `make` → target → step |
| `doc.tree_files(paths) -> Node` | дерево путей со счётчиками (дедуп каталогов) | `group_files` (B3), топ файлов |
| `doc.count_by(key_pattern)` / `doc.top(k, key_pattern)` | топ ключей по числу строк | «топ файлов по ошибкам» |
| `doc.stats(values) -> dict` | count/min/max/avg/p50/p95 — в токенах (§2.9) | метрики |
| `doc.sub(pattern, repl) -> str` | замена по регэкспу | `replace` (3) |
| `doc.cut_lines(limit, marker="…[cut]")` | усечение каждой строки | `truncate_line_at` (41) — и в движке, и в плагине |
| `doc.fit(text, budget=None) -> str` | усечение по токенам с маркером `… [N tokens omitted]` | бюджет (6.32) |
| `doc.tokens(text=None) -> int` | точный счёт токенов (план 19 T1) | всё |

**B. Решение и ответ — методы `OutputDoc`**

| Метод | Что делает |
|---|---|
| `doc.has(pattern)` / `doc.has_any(*patterns) -> bool` | наличие маркеров успеха/ошибки |
| `doc.where(*kinds) -> dict` | указатели на полные данные (`stdout`/`stderr`/`view`/`full`) для поля `where` |
| `doc.answer(verdict, counts=None, items=None, where=None) -> OutputDoc` | структурированный ответ по 6.17–6.26 |
| `doc.refuse(reason) -> OutputDoc` | `kind: refuse` — плагин отказался, оригинал сохранён |

**C. Рендер — методы `Plugin`**

| Метод | Что делает |
|---|---|
| `self.render_kv(mapping) -> str` | `"verdict: ok"` по строкам, фиксированный порядок |
| `self.render_counts(counts) -> str` | `"passed=3 failed=0 skipped=0"` — одна строка |
| `self.render_section(title, lines) -> str` | заголовок + строки, детерминированно |
| `self.table(lines, regex) -> Table` + `Table.filter/sort/topk/aggregate/to_text` | таблица → ASCII `lines` (6.11) |
| `self.render_tree(node) -> str` | ASCII-дерево со счётчиками (`×N`), детерминированный порядок |
| `self.critical(text) -> list[str]` | строки, меняющие решение (reuse `_critical.py`) |
| `self.verdict(doc, ok=(), fail=()) -> str` | `ok|failed|partial|unknown` по маркерам |

Дерево для движка и для плагина строит **один и тот же код**: `_treegroup.build`
переезжает из движка в `tools/group.py`; стадия движка (атрибуты `treegroup.<N>`,
план 18) продолжает работать для команд без плагина, а плагины вызывают тот же
builder через `doc.tree(...)`. Дублирования логики нет.

**D. Эмиссия — методы `OutputDoc`**

`doc.replace(text)`, `doc.with_original(digest=None)`, `doc.clear_original()`,
`doc.answer(...)`, `doc.refuse(reason)` — существующий контракт §2.2.1 без изменений.

**Что НЕ добавляем в базовый класс:**

- **Op-registry на Python** (`apply_ops([{op: ...}])`) — это возвращение DSL; в плагине
  пишется обычный код.
- **Доменные счётчики** (`pytest_counts`, `cargo_counts`) — они остаются в плагинах
  семейства; база даёт только `counts(**patterns)`.
- **I/O, время, случайность, сеть** — запрещено конституцией 6.4; `transform` чистый.
- **Автогенерация `hint`** — подсказки статичны (4.18).
- **Дубль `strip_lines_matching`** — семантически совпадает с `remove_lines`; в API
  один метод `drop`.

**Пример: YAML → Python (pytest)**

```python
def transform(self, doc):
    if doc.status == "empty":
        return doc.replace(self.render_kv({"verdict": "empty", "counts": "none"}))
    counts = doc.counts(passed=r"(\d+) passed", failed=r"(\d+) failed",
                        skipped=r"(\d+) skipped", errors=r"(\d+) error")
    fails = doc.between(r"^=+ FAILURES =+$", r"^=+ .+ =+$")
    v = self.verdict(doc, fail=(r"^=+ FAILURES =+$",), ok=(r"\d+ passed",))
    return doc.answer(verdict=v, counts=self.render_counts(counts),
                      items=fails[:5], where=doc.where("view"))
```

**Пример: логи → дерево**

```python
def transform(self, doc):
    tree = doc.tree([r"^=+ test session", r"^tests?/[\w/]+\.py", r"^_+ .+ _+$"])
    return doc.replace(self.render_tree(tree))
```

### 2.3.2. Что ещё переиспользуем из кода движка

В движке уже есть готовые механизмы, которые заперты в стадиях и недоступны
плагину. Переносим их в `tools/` (один код для движка и плагинов) и даём тонкий
сахар в API:

| Механизм | Источник | Метод API | Зачем плагину |
|---|---|---|---|
| Критические строки | `_critical.find_critical`, `missing_critical` | `doc.critical()`, `doc.missing_critical(view)` | failure retention: проверить, что digest не потерял строки, меняющие решение (6.25, `handles_failure`) |
| Дедуп строк | `_lineops.dedup` | `doc.dedup(marker="×N")` | повторы → `×N`, компактнее digest |
| JSON-компакт | `_generic.json_compact`, `is_json` | `doc.json_compact()`, `doc.is_json` | JSON → строки без потери полей |
| Шум | `_generic.noise_filter` | `doc.noise(*patterns)` | progress-бары, таймстампы, спиннеры |
| ANSI | `_generic.ansi_strip` | `self.strip_ansi(text)` | чистка `raw_text`/`stderr_text` |
| Preview | `_generic.preview_lines` | `doc.preview(head, tail)` | head+tail в compact-выводе |
| Относительные пути | `rowview.relativize_text` | `doc.relativize()` | сократить абсолютные пути в digest |
| Символы кода | `symbols.scan_text` | `doc.symbols()` | digest чтения/поиска: определения, классы, функции |
| Ранжирование строк | `search.py` (BM25) | `doc.rank(query, k)` | топ-k релевантных строк для длинного вывода |
| Дерево поиска | `search._build_tree` | сливается с `doc.tree_files` | один builder деревьев вместо двух |

**Что НЕ выносим в API плагинов:**

- `_pre.rewrite` / `deny_reason` / `is_state_change` — плагин не меняет семантику
  команды (6.2); pre-rewrite остаётся стадией движка.
- `_dedup` (storage, `record`/`lookup`) — это I/O и сессионный индекс, запрещённые
  плагину (6.10); дедуп **строк** — другое, он выносится (`doc.dedup`).
- `rowview.project_row` — компакт-проекция row, стадия движка после плагина.
- `config.py`, `hints.py` — данные CLI/конфига, плагин получает готовый `cfg` в
  `__init__` и статический `hint`-атрибут.

**Сводный реестр проброса (метод → источник → задача плана 21):**

| Слой | Методы | Источник в коде | Задача |
|---|---|---|---|
| `OutputDoc`: данные | `text`, `raw_text`, `lines`, `stderr_text`, `status`, `exit_code`, `argv`, `attrs`, `attr` | `_engine`, `_state` | A2 |
| `OutputDoc`: запросы | `grep`, `keep`, `drop`, `first`, `last`, `from_marker`, `between`, `count`, `counts`, `extract`, `findall`, `numbers`, `group_by`, `count_by`, `top`, `stats`, `sub`, `cut_lines`, `fit`, `tokens` | `_lineops`, `_generic` | A2, B5 |
| `OutputDoc`: дерево | `tree`, `tree_files` | `_treegroup.build`, `search._build_tree` | B3 |
| `OutputDoc`: ответ | `has`, `has_any`, `where`, `answer`, `refuse` | контракт 6.17–6.26 | C4 |
| `OutputDoc`: эмиссия | `replace`, `with_original`, `clear_original` | §2.2.1 | A2 |
| `Plugin`: рендер | `render_kv`, `render_counts`, `render_section`, `render_tree`, `table`, `treegroup`, `critical` | `_critical`, `_treegroup`, `Table` | C1, B1, B3 |
| `Plugin`: решение | `verdict`, `keep_raw` | `_critical` | C1 |
| `tools/`: чистые функции | `lines.py`, `group.py`, `table.py`, `text.py`, `scan.py`, `rank.py` | перенос из движка | A1, B5 |
| Дочерний плагин | контракт `text`/`raw_text`/`answer`/`budget`/`chain` (§2.10.1) | — | C5 |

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

Инструменты, которые использует и `Plugin`, и CLI:

```
multi_cli/tools/
  base.py      # Op (Protocol), REGISTRY
  lines.py     # keep/remove/strip/truncate/dedup/head/tail/from_marker
  group.py     # group_by, treegroup, group_files (новое)
  table.py     # parse/filter/sort/topk/aggregate/to_text
  text.py      # ansi, json_compact, regex_extract, replace
  scan.py      # critical, success-диагностика
  rank.py      # BM25 + дерево (перенос из search.py — один код)
```

`Op` — чистая функция `doc → doc`, без I/O, детерминированная. Операции реестра
вызываются из Python-плагинов (`self.table(...)`, `self.lines(...)`); отдельного
YAML-сахара нет — интерпретатор `line_ops` удаляется вместе с YAML (P4).

### 2.6. Что именно задаёт плагин (атрибуты класса)

| Атрибут | Назначение |
|---|---|
| `name`, `argv_prefix` | идентификация и диспетчер: плагин **привязан к команде** |
| `defaults`, `env`, `inject` | pre-rewrite (безопасные подстановки) |
| `hint`, `hint_ok` | подсказки агенту |
| `on_empty` | пустой вывод: **строка** — легаси-сообщение (≡ `{policy: message}`); **объект** `{policy: ok\|warn\|error\|original\|message, message: "..."}`. `ok` — пусто ожидаемо; `warn` — default, пустой view + hint; `error` — `verdict: failed`, `state=empty_error`, **exit не меняется** (6.2); `original` — показать пустой оригинал; `message` — синтетическая строка |
| `original` | `never` (default) / `always` / `on_error` / `only` — строкой или `{policy: ..., min_raw_tokens: 200}`; порог не прикрепляет оригинал к мелкому выводу (§2.2.1) |
| `caption` | metadata для выбора плагина и документации: ASCII English, ≤ 80 символов, без директив; в compact-вывод **не публикуется** (4.19), доступен в полном row |
| `answers` | обязательный вопрос плагина из закрытого списка 6.18 (для отвечающих плагинов); `expect_answer` — в golden-тесте |
| `handles_failure` | `true` для error-digest (тесты/линт/сборка): плагин обязан сохранить строки, меняющие решение (тест «failure retention») |
| `streams` | `stdout` (default) / `stderr` / `both` — какой поток анализирует плагин/ребёнок |
| `match.exclude_argv` | список токенов/флагов; если встретились — команда не матчится (практика Snip `exclude_flags`: явный `--porcelain`/`--json` = «пользователь хочет машинный формат») |
| `tests` | golden-кейсы `input → expected`; для каждой формы вывода — отдельный кейс (6.33) |
| `capabilities` | какие инструменты нужны плагину |
| `children` | дочерние плагины с условиями `when` (§2.10) |

### 2.7. Контракт и модель доверия

- **Валидация:** неизвестный атрибут класса = ошибка при загрузке (семантика P0
  переносится с ключей YAML на атрибуты; strict-режим бросает исключение загрузки).
- **`capabilities`** проверяются при загрузке: нет инструмента → плагин не загружается,
  в отчёте причина.
- **Доверие:** все плагины считаются своими (встроенные, drop-in и внешние) —
  **полный доступ, без opt-in флагов и реестров**. Код плагина исполняется с правами
  пользователя; это осознанное решение проекта (§0.1, вопрос 1). Drop-in каталоги
  (`<cwd>/.multi-cli/plugins`, `~/.config/multi-cli/plugins`) загружаются
  автоматически; любой, кто может писать в них, может выполнить код — это
  документированное следствие полного доверия.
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

```python
# multi_cli/plugins/test/pytest/plugin.py
from multi_cli.plugins import Plugin


class Pytest(Plugin):
    name = "test/pytest"
    children = (
        # тесты не вывели ничего — подозрительно
        {"name": "pytest/empty", "when": {"status": "empty"}, "plugin": "empty.py"},
        # одна или более ошибок — у дочернего свои дети по условиям
        {"name": "pytest/errors", "when": {"status": "error"}, "plugin": "errors.py",
         "children": (
             {"name": "pytest/errors/one", "when": {"match": "^=+ (FAILURES|ERRORS) =+$", "count": 1},
              "plugin": "one_error.py"},
             {"name": "pytest/errors/many", "when": {"match": "^=+ (FAILURES|ERRORS) =+$"},
              "plugin": "many_errors.py"},
         )},
        # специализация по атрибутам вызова
        {"name": "pytest/ci", "when": {"attrs": {"mode": "ci"}, "status": "ok"},
         "plugin": "ci.py"},        # компактный CI-summary
        {"name": "pytest/local", "when": {"attrs": {"mode": "local"}, "status": "ok"},
         "plugin": "local.py"},     # подробные фейлы
    )

    def transform(self, doc):
        ...
```

Правила:

1. **Контракт тот же:** дочерний — обычный `Plugin` со своим `transform(doc) -> OutputDoc`;
   получает документ, возвращённый родителем (`text`), и оригинал (`raw_text`).
2. **Условие `when`** — детерминированный предикат по `OutputDoc`: `status`, `exit`
   (`0`, `!=0` или список значений), `attrs` (subset: все перечисленные должны
   совпасть, значения — точные строки), `attrs_not` (ни один из перечисленных не
   совпал), `streams` (`stdout|stderr`), `match`/`not_match` (регэксп по текущему
   `text`, `count` — число вхождений), `raw_match` (регэксп по `raw_text`),
   `tokens` (пороги `min`/`max`). Никакого времени, случайности, сети.
3. **Выбор:** дети проверяются по порядку объявления; срабатывает **первый** подходящий
   (`mode: first`, по умолчанию). Опционально `mode: all` — все подходящие по очереди.
4. **Ни один не подошёл** — документ остаётся таким, каким его вернул родитель;
   опционально `children.default: <name>` задаёт ребёнка по умолчанию.
5. **Рекурсия и защита:** у дочернего могут быть свои `children`; **циклы запрещены**,
   глубина ограничена (8 уровней) — проверяется при загрузке плагина.
6. **Общий бюджет:** `budget` (в токенах, default `plugin.budget_tokens`, 0 = без
   лимита) один на всю цепочку; каждый уровень видит остаток.
7. **Fail-open:** ошибка на любом уровне → сырой вывод для всей цепочки,
   `processing.state=failed_fail_open`, `OutputDoc.status=fail_open`.
8. **Дочерний — тоже класс `Plugin`** в своём модуле (`plugin: errors.py` разрешается
   относительно папки родителя); YAML-only детей больше нет.
9. **`chain` удалён вместе с YAML-DSL.** В новых плагинах используется только
   `children`; старый `chain` (глубина 2, `_engine.py:~660`) демонтируется в P4.
10. **Видимость данных:** ребёнок получает `text` = результат родителя и `raw_text` =
    исходный вывод. Полный контракт — §2.10.1.
11. В `processing.applied[]` пишутся стадии; путь цепочки — в `processing.chain[]`
    (`pytest > pytest/errors > pytest/errors/many`), а `proc.plugin` для старого
    `chain` остаётся `a->b`.

### 2.10.1. Что получает дочерний плагин от родителя

Дочерний плагин вызывает `transform(doc)` с документом, собранным из результата
родителя. Контракт:

| Поле `OutputDoc` | Что видит ребёнок | Комментарий |
|---|---|---|
| `text` | результат родителя (digest, таблица или raw, если родитель вернул `keep_raw`) | может быть пустым, если родитель выдал только `original` |
| `raw_text` | исходный вывод команды — тот же, что был у родителя | не меняется по всей цепочке |
| `stderr_text` | stderr, если ребёнок объявил `streams: stderr|both` | поток выбирает сам ребёнок |
| `command`, `argv`, `attrs`, `exit_code` | контекст команды родителя | те же значения |
| `status` | L0-статус (`ok/empty/error/timeout`), вычисленный **до** плагинов | родитель его не меняет |
| `verdict`, `counts`, `items`, `where` | ответ родителя, если он отвечал (6.17–6.26) | **только чтение**; ребёнок заменяет поля своим `doc.answer(...)` |
| `tokens`/`chars`/`bytes` | пересчитаны для `text`, который видит ребёнок | не наследуются от родителя |
| `budget_tokens` | остаток общего бюджета цепочки (6.32) | уменьшается на каждом уровне |
| `chain`, `depth` | путь `pytest > pytest/errors`, глубина (0 — корень) | для логики ребёнка и отладки |
| `original` | **не наследуется** | выходное поле родителя; ребёнок строит свой `doc.with_original(...)` |
| `hint`/`hint_ok` | подсказки родителя остаются | подсказки ребёнка дописываются (4.12), не заменяют |

Правила:

1. **`refuse` — терминал:** если родитель вернул `kind: refuse`, дети не вызываются.
2. **Ответ родителя — вход только для чтения:** ребёнок может уточнить
   вердикт/счётчики/`items`, но не может молча «отменить» ответ родителя; его
   `doc.answer(...)` заменяет соответствующие поля в итоговом view.
3. **`original` ребёнок строит сам:** если оригинал нужен в контексте, ребёнок
   вызывает `doc.with_original(...)`; `raw_text` для этого доступен.
4. **Общий бюджет и fail-open:** бюджет один на цепочку; ошибка на любом уровне →
   raw для всей цепочки, `processing.state=failed_fail_open` (6.9).
5. **`streams` ребёнка не влияет на родителя:** родитель анализировал свой поток,
   ребёнок получает объявленный им самим.
6. **Никакого скрытого состояния:** ребёнок не видит локальных переменных
   `transform` родителя — только контракт `OutputDoc`.

Пример:

```python
class PytestErrors(Plugin):
    name = "test/pytest/errors"
    streams = "both"

    def transform(self, doc):
        # doc.text — digest родителя; doc.raw_text — весь вывод pytest
        fails = doc.findall(r"^_+ (?P<name>test_\w+) _+$", group="name")
        counts = doc.counts(failed=r"(\d+) failed", passed=r"(\d+) passed")
        return doc.answer(verdict="failed", counts=counts,
                          items=fails[:10], where=doc.where("view"))
```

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
7. Команда без плагина → generic-путь без семантической обработки.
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
   схема — `doc/kilo-code-logs.md`) одним проходом и берёт **все bash/CLI-команды
   агентов, а не только вызовы multi-cli**: любой tool-вызов с `input.command`
   попадает в статистику. По всем сессиям считает: уникальные команды, наборы
   атрибутов (`--attr`, флаги), повторы, размеры вывода (символы/байты/оценка
   токенов), ошибки и пустые выводы. Шум (патчи, heredoc, inline-код, значения-хеши)
   отфильтровывается. Его таблица — вход алгоритма.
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

### 2.13. Манифест вывода плагина

Чтобы вывод был простым и предсказуемым, состав результата плагина — **закрытый
список полей** (логический манифест; сериализация — по 6.19 конституции):

| Поле | Тип | Когда присутствует | Смысл |
|---|---|---|---|
| `kind` | `digest \| original \| digest+original \| refuse` | всегда | форма вывода (конституция 6.27) |
| `text` | `str` | `digest`, `digest+original` | выжимка: `answer`-строки, таблица или строки |
| `original` | `str \| {text,path,bytes,lines,sha256}` | `original`, `digest+original` | полный оригинал: inline ≤ `original.max_inline_bytes`, иначе ref на spill (§2.2.1) |
| `status` | `ok \| empty \| error \| timeout \| skipped \| fail_open` | всегда | производный статус, `row.status` не меняет |
| `verdict` | `ok \| failed \| empty \| partial \| unknown` | если плагин отвечает (6.17) | однозначный итог |
| `counts` | `dict` | если применимо | полные счётчики (`passed/failed/...`) |
| `items` | `list[str]` | если применимо | только элементы, меняющие решение |
| `where` | `dict` | если применимо | указатели на полные данные (`full/errors/view`) |
| `caption` | `str` | всегда (в **полном** row) | атрибут класса `caption`; в compact не публикуется |
| `metrics` | `dict` | всегда (в **полном** row) | `tokens`, `chars`, `bytes` по факту; в compact скрыто (4.19) |

Правила:

1. **Никаких других полей.** Новое поле — только вместе с правкой конституции
   и `doc/state/11-data-formats.md` (6.15, 6.27).
2. **`kind` определяет состав:** `refuse` → только `original`; `original` → только
   `original`; `digest` → только `text`; `digest+original` → оба.
3. **`original` не редактируется** и не появляется при `original: never`.
4. **Ни прозы, ни директив, ни выдуманных фактов** (конституция 6.29, 6.26).
5. **Усечение — с маркером** (6.31); бюджет — в токенах (6.32).
6. **Проверяемость:** golden-тест на каждую форму (6.33).
7. **Таблица — это `digest`:** рендерится в ASCII-текст (`format: lines`), новый
   `view.format` не вводится (конституция 6.11 без изменений). Детерминизм: порядок
   колонок, сортировка с tie-break по всем колонкам, числа в ASCII, фиксированная сетка.
8. **`answers` обязателен** для плагинов, которые отвечают на вопрос (6.17–6.18);
   golden содержит `expect_answer`. Плагин без `answers` может только сохранять
   оригинал (`refuse`/`original`).
9. **`caption` и `metrics` не публикуются в compact** (4.19): caption — metadata,
   metrics — отладка/полный row. В view попадает только то, что меняет решение.

Готовые примеры всех форм (digest, таблица, original, digest+original, refuse,
`on_empty: error`, цепочка детей) — [`20-examples.md`](20-examples.md) §4.

## 3. Жизненный цикл вызова

```
load_plugins (папки plugin.py + drop-in)
  → pre_rewrite (defaults/inject/env)
  → subprocess + spill
  → статус: ok | empty | error | timeout | fail_open     ← L0, до плагина
  → generic: ansi → noise → json_compact
  → treegroup
  → Python-плагин: transform(doc)
      • выбор дочернего по `when` (status → exit → attrs → tokens → match) → рекурсивно
  → on_empty (политика) → filter
  → preview → safe-list → ratio-gate → critical recovery → errors-sidecar
  → metrics (tokens_count/est/source + chars + bytes)
```

- Ошибка `transform` → `failed_fail_open`, raw остаётся доступен (конституция 6.9).
- `ratio_gate`, critical recovery, sidecar — стадии ядра, плагин их не обходит.
- `view.bytes <= source.bytes` — обязательно.

## 4. Регламент для авторов плагинов

1. Плагин — **папка с `plugin.py`** (класс-наследник `Plugin`); YAML-манифестов нет.
2. Вход и выход — `OutputDoc`; никакого I/O внутри `transform`.
3. Детерминизм: никаких `time`/`random`/сети; одинаковый вход → одинаковый view.
4. Отказ — явный: `keep_raw(doc)` или `NotImplementedError` (плагин не загружается).
5. Потеря данных — только стандартными маркерами: `… [N lines omitted]`, `×N`, `…[cut]`.
6. `on_empty` — обязательная политика пустого результата (`ok/warn/error/original`).
7. Дочерние плагины — только по детерминированным условиям `when`; циклы запрещены.
8. Минимум один golden-тест в атрибуте класса `tests` (кейсы `input → expected`).
9. `original` — политика выдачи оригинала (`never/always/on_error/only`, §2.2.1);
   по умолчанию оригинал в контекст не попадает.
10. `caption` — короткая подпись для модели (≤ 80 символов): что плагин делает с выводом.
11. Ассортимент — только по статистике (§2.12): перед новым плагином показать
    `calls`/`tokens`/`unique_attr_sets` из `kilo_history_stats.py` или research/06.
12. `handles_failure: true` — обязателен для error-digest (тесты/линт/сборка);
    golden проверяет, что все строки, меняющие решение, сохранены.
13. `on_empty` — либо строка-сообщение (легаси), либо `{policy, message}`;
    `policy: error` не меняет exit (конституция 6.2), только `verdict`/`state`.
14. `caption` — ASCII English, ≤ 80 символов, без директив; в compact не публикуется.
9. Покрытие — 100% (`pyproject.toml: --cov-fail-under=100`).

## 5. Миграция

| Фаза | Что | Критерий готовности |
|---|---|---|
| **P0** | Валидация манифестов + отчёт по 51 файлу | **выполнено** (`c6c8f07d`): неизвестный ключ = ошибка, `verify_manifests.py`, 51/51 чистые |
| **P1** | `tools/` + `OutputDoc` с `command`/`status`/`tokens`/`chars`/`bytes` (без смены поведения) | golden-тесты байт-в-байт; покрытие 100% |
| **P2** | `Table` + `table.*`, `sort`, `topk`, `stats` (в токенах), `group_files` — Python-вызовы из плагинов | golden-кейс «лог → таблица»; `stats` и `--gain` в токенах |
| **P3** | Базовый `Plugin`, загрузчик папок `plugin.py` + **drop-in каталоги** (`<cwd>/.multi-cli/plugins`, `~/.config/multi-cli/plugins`) с приоритетом и shadowing, **иерархия `children`**, `streams`/`exclude_argv`, реализация **6.17–6.26** (`answers`, `view.format=answer`, `skipped_no_answer`), `capabilities`, стадия в движке | фичу можно включить/выключить; drop-in подхватывается без флагов; `answers`-golden проходит |
| **P4** | **Конвертация всех 51** YAML-манифестов в Python-классы одной фазой (домен за доменом); `children` — где полезно (pytest: empty/errors/ci/local); `on_empty`-строки → `{policy: message}`; **демонтаж YAML-DSL**: `_lineops`-интерпретатор, `_state`, `builtin_data.json`, `generate_builtin_snapshot.py`, `verify_manifests.py`, YAML-ветки loader; обновление `ratchet_known_plugins.json`, `verify_docs` | байт-в-байт совпадение golden; parity-гейты (exit, stderr, raw exactness); `handles_failure`-тесты; YAML-файлов не осталось; ratchet/verify_docs зелёные |
| **P5** | Документация автора плагина + `verify_docs` | регламент §4 в `doc/state/05-plugin-engine.md` |

P0–P1 раньше P3: без контракта и `OutputDoc` Python-плагины не проверить.

**Чек-лист миграции P4 (обязательный, из аудита `20-audit.md`):**

- [ ] Все 51 YAML конвертированы в классы; старые YAML-файлы и `manifests/` удалены.
- [ ] YAML-DSL демонтирован: `_lineops`-интерпретатор, `_state`, `builtin_data.json`,
      `generate_builtin_snapshot.py`, `verify_manifests.py`, YAML-ветки loader.
- [ ] `tests/ratchet_known_plugins.json` обновлён; `doc/state/verify_docs.py` знает
      новые атрибуты.
- [ ] Все 51 golden совпадают байт-в-байт; `answers`/`expect_answer` у отвечающих.
- [ ] Parity-гейты: exit-code, stderr, raw exactness (практика agentgrep).
- [ ] `handles_failure`-тесты для `test/*`, `lint/*`, `build/*`, `pkg/*`.
- [ ] `on_empty`-строки (`git/add`) мигрированы в `{policy: message}`.
- [ ] Покрытие новых модулей 100%; полный набор тестов без новых падений.

**Журнал выполнения (что уже сделано):**

| Пункт | Статус | Коммит |
|---|---|---|
| P0 — валидация манифестов + `verify_manifests.py` | ✅ выполнено | `c6c8f07d` |
| Скрипт статистики истории Kilo `scripts/kilo_history_stats.py` | ✅ выполнено | `4ab3d554` |
| §2.2.1 — поле `original` и `doc.with_original()` | 📝 план | — |
| §2.12 — ассортимент и алгоритм выбора | 📝 план | — |
| §2.13 — манифест вывода | 📝 план | — |
| Конституция 6.27–6.33 — что можно/нельзя выводить | ✅ закреплено | — |
| Отказ от YAML: Python-only, конвертация 51 в классы (решение пользователя) | ✅ решение 2026-12-09 | — |
| P1–P5 — реализация | ⏳ ждёт подтверждения | — |

Декомпозиция реализации **без базы Kilo** (задачи A–F, вехи M1–M6, checkpoint)
— [`21-plugin-implementation.md`](21-plugin-implementation.md).

Токен-учёт — план 19 (T1–T6); в этой архитектуре он закреплён точками интеграции §2.9:
`OutputDoc.tokens/chars/bytes`, `stats` и `--gain` в токенах, конфиг `*_tokens`.

## 6. Тесты и приёмка

- **Golden:** `input → expected` на каждый плагин; для таблиц — отдельные кейсы.
- **Детерминизм:** два прогона = одинаковый view (как trimhook TH-30).
- **Fail-open:** исключение в `transform` → raw, статус `failed_fail_open`, ошибок нет.
- **Загрузка:** и встроенные, и внешние плагины загружаются без флагов; неизвестный
  атрибут класса → ошибка; `capabilities` без инструмента → не грузится.
- **Токены:** golden-счета (ru/en/json/cli), детерминизм (2 прогона = 1 число), fallback
  на эвристику без `tiktoken`; экономия (`saved`, `saved_pct`) считается на токенах.
- **Иерархия:** первый подходящий ребёнок; ни один не подошёл → документ родителя;
  `mode: all`; цикл и глубина > 8 → ошибка загрузки; fail-open на любом уровне;
  общий `budget` по цепочке; путь в `processing.applied[]`.
- **Статус и пусто:** `empty` ≠ `ok`; `on_empty` — строка или `{policy, message}`
  (политики `ok/warn/error/original/message`); `error` не меняет
  exit; ребёнок по `status: empty` выбирается без чтения текста.
- **Матч и потоки:** `match.exclude_argv` пропускает явный `--porcelain`/`--json`;
  `streams: stderr|both` читает нужный поток; `when.attrs_not` исключает атрибуты.
- **Таблицы:** детерминизм `Table` (порядок колонок, tie-break, ASCII-числа),
  `to_text` стабилен между прогонами.
- **Оригинал:** `original` по умолчанию не выдаётся; `doc.with_original()` даёт только
  оригинал, `doc.with_original(digest)` — выжимку + оригинал; политики атрибута
  `never/always/on_error/only` дают тот же результат без кода; `original` учитывается
  в бюджете и усекается маркером, а не молча.
- **Совместимость:** после конвертации все 51 класс проходят прежние golden
  байт-в-байт; YAML-файлы удалены.
- **Покрытие:** 100% на новых модулях.

## 7. Риски

| Риск | Митигация |
|---|---|
| Произвольный код плагина | принято: все плагины свои (полное доверие); защита — валидация, fail-open, запрет недетерминизма |
| +время на импорт модуля | загрузка один раз, кэш по `path+mtime`; в `--help` не импортировать |
| Нарушение детерминизма | запрет `time`/`random`/сети; тест двух прогонов |
| Поломка 51 плагина при конвертации | байт-в-байт golden-сравнение в P4; домен за доменом, откат — вернуть YAML до удаления |
| Счётчики в `verify_docs` (заhardcode 51) | обновить в P4 вместе с миграцией |
| Рост сложности движка | `process()` slim-down: стадия Python-плагина — 10 строк, логика в `Plugin` |
| Токены: +101 мс загрузки рангов, смена словаря | лениво один раз на процесс, кэш по `sha256`; `tokens_source` в записях (план 19) |
| Циклы/глубина иерархии `children` | валидация при загрузке: цикл и глубина > 8 — ошибка, плагин не грузится |
| Пустой вывод принят за успех | явный `status: empty` + политика `on_empty`; golden-тесты на пустые кейсы |

## 8. Что не меняем

- Метаданные плагина (name, match, defaults, tests) остаются декларативными —
  атрибутами класса; меняется только носитель (YAML → Python), не состав контракта.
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
**P0 (валидация манифестов) выполнен** — `c6c8f07d`; скрипт статистики Kilo —
`4ab3d554`; манифест вывода — §2.13; правила вывода закреплены в конституции
(6.27–6.35). Глубокий аудит плана против кода и конкурентов —
[`20-audit.md`](20-audit.md): исправлены `on_empty`/`status`/`answers`/loader/
`original`-semantics, добавлены `streams`/`exclude_argv`/`attrs_not`/guard входа.
Структура файлов и примеры формата вывода — [`20-examples.md`](20-examples.md).
Оценка идей плана против конкурентов — [`20-assessment.md`](20-assessment.md).
Потенциал выигрыша токенов после реализации — [`20-token-potential.md`](20-token-potential.md).
Решения по открытым вопросам аудита: **drop-in каталоги** (без реестра, полный
доверий), `caption` — **ASCII English**, `on_empty: error` → `verdict: failed`
без смены exit, repeat cache — вне плана 20 (достаточно dedup), таблицы —
ASCII `lines` без нового `view.format`.
Следующие фазы требуют подтверждения.
