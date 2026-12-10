# 20-E. Предполагаемая структура файлов и формат вывода (примеры)

**Дата:** 2026-12-09 · **Связано:** [20-plugin-tools.md](20-plugin-tools.md) (§2.1, §2.13),
[20-audit.md](20-audit.md), `doc/constitution.md` 6.17–6.36.
**Статус:** иллюстрация целевой модели; код не реализован (P1–P5).

## 1. Предполагаемая структура файлов

### 1.1. Пакет

```
multi_cli/
  plugins/
    __init__.py                 # публичный API: Plugin, load_plugins, ...
    _pyplugin.py                # базовый класс Plugin (P3)
    _manifest.py                # загрузчик: папки plugin.py + drop-in + валидация атрибутов
    _dispatch.py                # specificity-диспетчер по argv_prefix
    _engine.py                  # стадии движка; точка вызова Plugin (P3)
    tools/                      # общий реестр операций (P1/P2)
      __init__.py
      base.py                   # Op (Protocol), REGISTRY
      lines.py                  # keep/remove/strip/truncate/dedup/head/tail/from_marker
      group.py                  # group_by, treegroup, group_files
      table.py                  # parse/filter/sort/topk/aggregate/to_text
      text.py                   # ansi, json_compact, regex_extract, replace
      scan.py                   # critical, success-диагностика
      rank.py                   # BM25 + дерево (перенос из search.py)
    tokens/                     # план 19
      __init__.py
      cl100k_base.tiktoken
    build_ops/ docker/ gh/ git/ lint/ pkg/ read/ search/ test/
      <name>/
        plugin.py               # class X(Plugin): name, argv_prefix, transform, tests, children
```

YAML-манифестов после P4 нет: метаданные — атрибуты класса.

### 1.2. Drop-in каталоги (пользователь и проект)

```
<cwd>/.multi-cli/plugins/
  my-domain/
    my-plugin/
      plugin.py

~/.config/multi-cli/plugins/
  my-domain/
    my-plugin/
      plugin.py
```

Приоритет: `MULTI_CLI_PLUGINS` → проектный → пользовательский → встроенные.
Одинаковый `name` — старший перекрывает, в отчёте `shadowed: <name>`.
Форма внутри каталогов одна: папка `plugin.py` (класс-наследник `Plugin`).

### 1.3. Тесты и документация

```
tests/
  test_plugin_test_pytest.py    # unit + golden для нового плагина
  test_plugin_git_status.py
  test_manifest_validation.py   # P0 (уже есть)
  test_manifest_load_errors.py  # P0 (уже есть)
  ratchet_known_plugins.json    # реестр имён (обновляется в P4)
doc/
  plan/20-plugin-tools.md       # архитектура
  plan/20-audit.md              # аудит против кода и конкурентов
  plan/20-examples.md           # этот файл
  state/05-plugin-engine.md     # контракт движка (обновляется в P5)
  state/06-plugin-catalog.md    # каталог (обновляется в P4)
  state/11-data-formats.md      # форматы row/view (обновляется в P4)
```

## 2. Анатомия плагина

### 2.1. Python-плагин (полный пример)

```python
# multi_cli/plugins/test/pytest/plugin.py
from multi_cli.plugins import Plugin


class Pytest(Plugin):
    name = "test/pytest"
    caption = "pytest: totals plus first error lines"   # ASCII English, <= 80 chars
    argv_prefix = ("pytest",)
    exclude_argv = ("--collect-only",)                  # явный «машинный» режим — не трогать
    answers = "verdict_failures"                        # вопрос из 6.18
    on_empty = {"policy": "warn", "message": "pytest produced no output"}
    original = "on_error"                               # never | always | on_error | only
    handles_failure = True                              # error-digest обязан сохранять причины
    streams = "both"                                    # stdout | stderr | both
    capabilities = ("lines", "table", "critical")       # закрытый список (§2.7)

    tests = (
        {"name": "pass",
         "input": "============================= test session starts ==============================\n"
                  "platform linux -- Python 3.12.0\ncollected 3 items\n"
                  "tests/test_a.py ..                                                   [100%]\n"
                  "============================== 3 passed in 0.02s ==============================\n",
         "expect_answer": {"verdict": "ok",
                           "counts": "passed=3 failed=0 skipped=0 errors=0"}},
        {"name": "fail",
         "input": "================================== FAILURES ==================================\n"
                  "______________________________ test_bad _______________________________\n"
                  "E       assert 1 == 2\n"
                  "=========================== 1 failed, 2 passed in 0.03s ===========================\n",
         "expect_answer": {"verdict": "failed",
                           "counts": "passed=2 failed=1 skipped=0 errors=0"}},
    )

    children = (
        {"name": "test/pytest/errors", "when": {"status": "error"}, "plugin": "errors.py"},
        {"name": "test/pytest/ci", "when": {"attrs": {"mode": "ci"}, "status": "ok"},
         "plugin": "ci.py"},
    )

    def transform(self, doc):
        ...   # анализ — см. §2.2
```

Метаданные — атрибуты класса; движок читает их при загрузке и валидирует
(неизвестный атрибут — ошибка загрузки, как раньше неизвестный ключ YAML в P0).

### 2.2. Логика `transform` (пример)

```python
# multi_cli/plugins/test/pytest/plugin.py
from multi_cli.plugins import Plugin


class Pytest(Plugin):
    name = "test/pytest"
    capabilities = ("lines", "table", "critical")

    def transform(self, doc):
        counts = self.counts(doc.text)          # total/passed/failed/skipped
        failures = self.failures(doc.text)      # name + first error line
        if doc.status == "empty":
            return doc.replace("verdict: empty\ncounts: none\nitems: none\n")
        digest = self.render(counts, failures)  # answer-строки 6.19
        if doc.status == "error":
            # digest + original: модель видит и выжимку, и весь вывод
            return doc.with_original(digest)
        return doc.replace(digest)
```

### 2.3. Дочерний плагин

```python
# multi_cli/plugins/test/pytest/errors.py
from multi_cli.plugins import Plugin


class PytestErrors(Plugin):
    name = "test/pytest/errors"
    capabilities = ("lines", "critical")

    def transform(self, doc):
        # doc.text — результат родителя, doc.raw_text — исходный вывод
        fails = self.failures(doc.raw_text)
        return doc.replace(self.render_many(fails))
```

## 3. Формат вывода: контракт

Логический манифест (сериализация — по 6.19, таблица — ASCII `lines`):

| Поле | Тип | Когда | Пример |
|---|---|---|---|
| `kind` | `digest \| original \| digest+original \| refuse` | всегда | `digest+original` |
| `text` | `str` | `digest`, `digest+original` | `verdict: failed\ncounts: ...` |
| `original` | `str \| {text,path,bytes,lines,sha256}` | `original`, `digest+original` | полный вывод или ссылка на spill |
| `status` | `ok \| empty \| error \| timeout \| skipped \| fail_open` | всегда | `error` |
| `verdict` | `ok \| failed \| empty \| partial \| unknown` | если `answers` | `failed` |
| `counts` | `dict` | если применимо | `{"passed": 2, "failed": 1}` |
| `items` | `list[str]` | если применимо | `["FAILED tests/test_x.py::test_y ..."]` |
| `where` | `dict` | если применимо | `{"full": "...", "errors": "...", "view": "..."}` |
| `caption` | `str` | полный row | `"pytest: totals plus first error lines"` |
| `metrics` | `dict` | полный row | `{"tokens": 41, "chars": 180, "bytes": 190}` |

`caption` и `metrics` в compact-вывод не попадают (4.19).

## 4. Примеры вывода

### 4.1. Digest — успешный pytest (`kind: digest`)

```text
verdict: ok
counts: passed=3 failed=0 skipped=0 errors=0
items: none
where: full=cli-results/2026-12-09/tests.stdout errors=cli-results/2026-12-09/tests.errors view=cli-results/2026-12-09/tests.view
```

Контекст получает ~5 строк вместо ~12 сырых; `where` позволяет открыть полный вывод.

### 4.2. Digest — упавший pytest (`kind: digest+original`)

```text
verdict: failed
counts: passed=2 failed=1 skipped=0 errors=0
items: 1
item: FAILED tests/test_bad.py::test_bad AssertionError: assert 1 == 2
where: full=cli-results/2026-12-09/tests.stdout errors=cli-results/2026-12-09/tests.errors view=cli-results/2026-12-09/tests.view
original:
================================== FAILURES ==================================
_______________________________ test_bad _________________________________
E       assert 1 == 2
========================== 1 failed, 2 passed in 0.03s ===========================
```

`original: on_error` добавляет весь вывод только для ошибок — причина сбоя не теряется.

### 4.3. Digest — таблица (например, lint по правилам)

```text
verdict: failed
counts: findings=4 files=2
items: 4
item: F401 src/a.py:12 unused import 'os'
item: F401 src/a.py:20 unused import 'json'
item: E501 src/c.py:3 line too long (121 > 120)
item: E501 src/c.py:9 line too long (140 > 120)
where: full=... errors=... view=...
```

Табличная форма того же digest (ASCII `lines`, без нового `view.format`):

```text
rule  count  files
F401      2  src/a.py
E501      2  src/c.py
```

Правила: заголовок, две колонки — минимум два пробела, числа справа,
сортировка по убыванию `count`, при равенстве — по `rule`.

### 4.4. `original` only (`kind: original`)

Compact row:

```json
{
  "id": "tests",
  "cmd": "pytest -q",
  "status": "ok",
  "processing": {"plugin": "test/pytest", "state": "original_only"},
  "original": {"text": "3 passed in 0.02s\n"}
}
```

Крупный оригинал — ссылкой:

```json
{
  "id": "build",
  "cmd": "cargo build",
  "status": "error",
  "processing": {"plugin": "build/cargo-build", "state": "original_only"},
  "original": {
    "path": "cli-results/2026-12-09/build.stdout",
    "bytes": 812345,
    "lines": 9100,
    "sha256": "…"
  },
  "hint": "original is in build.stdout; view omitted by original:only"
}
```

Полный текст всегда в spill; `path`/`--expand`/`--detail full` работают как обычно.

### 4.5. `refuse` (`kind: refuse`)

```json
{
  "id": "bin",
  "cmd": "file asset.bin",
  "status": "ok",
  "processing": {"plugin": "generic", "state": "skipped_no_answer"},
  "stdout": {"path": "cli-results/2026-12-09/bin.stdout", "bytes": 42}
}
```

Плагин не смог ответить — `view` не публикуется, raw остаётся доступен (6.24).

### 4.6. `on_empty: {policy: error}`

```text
verdict: failed
counts: none
items: none
where: full=cli-results/.../tests.stdout errors=cli-results/.../tests.errors
```

```json
{"status": "ok", "processing": {"plugin": "test/pytest", "state": "empty_error"}}
```

`exit` остаётся 0 (6.2), но агент видит явный `verdict: failed`.

### 4.7. Цепочка детей

```json
{
  "processing": {
    "plugin": "test/pytest",
    "chain": ["test/pytest", "test/pytest/errors", "test/pytest/errors/many"],
    "applied": ["plugin:test/pytest", "child:test/pytest/errors", "child:test/pytest/errors/many"],
    "state": "applied"
  }
}
```

## 5. Политики `original` и `on_empty` (сводка)

| `original` | Что публикуется |
|---|---|
| `never` (default) | только digest; поля `original` нет |
| `always` | digest + оригинал (крупный — ссылкой) |
| `on_error` | digest; при `status: error` — digest + оригинал |
| `only` | только оригинал, digest не строится |

| `on_empty.policy` | Поведение |
|---|---|
| `ok` | пусто ожидаемо; `verdict: empty`, без синтетического текста |
| `warn` (default) | `verdict: empty` + hint «empty output» |
| `error` | `verdict: failed`, `state=empty_error`, exit не меняется |
| `original` | показать пустой оригинал как есть |
| `message` | синтетическая строка `message` (легаси-поведение) |

Приоритет: `on_empty` применяется до `original`; pass-through (4.20) и дубли
(`dup_of`) приоритетнее — `original` для них не публикуется.

## 6. До/после: что попадает в контекст

Сырой `pytest -q` с одной ошибкой — ~40 строк, ~600 токенов. Digest — 6 строк,
~70 токенов; digest + original — ~670 токенов (оригинал нужен для debugging);
original only — ~600 токенов. Выбор формы — политика плагина и `status`, а не
вручную агентом.

## 7. Чек-лист автора плагина

- [ ] Форма: папка `plugin.py` с классом-наследником `Plugin` (YAML нет).
- [ ] `name`, `argv_prefix`, `answers` (если отвечает), `caption` (English).
- [ ] `on_empty` — строка или `{policy, message}`; `original` — осознанно.
- [ ] `handles_failure = True` для error-digest + тест «failure retention».
- [ ] Golden `tests` на каждую форму вывода; `expect_answer` для отвечающих.
- [ ] Никакого I/O, времени, случайности, сети; только `OutputDoc`.
- [ ] Усечение — маркером; `where` указывает на полные данные.

## 8. Запуск Kilo-checkpoint и приватность (план 21 F4)

Реальной базы Kilo в репозитории нет, поэтому E5 заблокирован. Когда база
появится, последовательность такая:

```bash
# 1) статистика по ВСЕМ bash/shell-командам агента (не только multi-cli);
#    секреты маскируются по умолчанию (Bearer, token=, api_key=, password=)
python3 scripts/kilo_history_stats.py \
  --db ~/.local/share/kilo/kilo.db \
  --json benchmark/kilo-history-stats.json \
  --md benchmark/kilo-history-stats.md

# 2) пересборка ассортимента v1 по фактическим объёмам
python3 scripts/plugin_assortment.py \
  --kilo benchmark/kilo-history-stats.json \
  --candidates research/plugin-assortment.json \
  --out benchmark/assortment-v1.md

# 3) проверить версию схемы отчёта (сейчас 1)
python3 scripts/kilo_history_stats.py --schema
```

Правила приватности:

- `--no-redact` — только для локального анализа; такой отчёт не публикуется.
- `benchmark/kilo-history-stats.*` и `tests/fixtures/kilo/*.db` с реальными
  данными в Git не попадают; fixture синтетический.
- Перед публикацией — ручная проверка отчёта на секреты и приватные пути.
- Схема отчёта версионируется: `schema_version` в JSON, старые отчёты без
  версии считаются версией 1 (обратная совместимость), мажорное изменение —
  новая версия.
