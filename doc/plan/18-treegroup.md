# 18. Механизм `treegroup`: иерархическая группировка длинных выводов

**Дата:** 2026-12-09 · **Основа:** [formats.md](formats.md) (`view.format: tree|group`),
[03-search-read.md](03-search-read.md), [03-search-read.md](03-search-read.md),
[bug-audit-summary](../../benchmark/audits/bug-audit-summary.md),
[BUG-RATCHET-search-critical](../bugreports/BUG-RATCHET-search-critical.md),
[17-economy-hardening.md](17-economy-hardening.md) (T1/T2/T6), [research/06](../../research/06-plugin-candidates.md) (E2, A10) ·
**Граница:** только regex/счётчики/строки; без моделей, AST, прокси, сети
(конституция 2.1/2.2/2.8). Механизм **движка**, не плагин: плагины и ad-hoc
атрибуты только объявляют уровни.

## 0. Зачем

Длинные неструктурированные выводы (access.log, логи сборки, CI, системные
журналы, незнакомые команды) сейчас получают только `generic`:
`ansi_strip → noise_filter → json_compact → preview (head+tail)`. Середина
теряется, агент вынужден читать spill. Плоский `line_ops.group_by` даёт
`label (N)` + **все строки группы** — это не сжатие. `aggregate` даёт только
счётчики без иерархии. Иерархия «родитель → дети до следующего родителя» с
капами и раскрытием узла закрывает пробел и переиспользует уже готовые
паттерны дерева поиска (`search._build_tree`, `max_files_per_dir`,
`overflow_file`, `--strict-limits`).

## 1. Семантика (контракт поведения)

1. **Уровни** — упорядоченный список regex `L1..Ln`, `1 ≤ n ≤ max_levels`
   (дефолт 4). Метка узла: `group(1)`, если групп нет — весь match; метка
   обрезается `truncate_line_at` и проходит safe-list.
2. **Один проход** по строкам, стек глубины. Уровни проверяются сверху вниз:
   **первое совпавшее условие выигрывает** (родитель сильнее ребёнка).
3. Строка уровня `k` открывает узел; строки уровней `> k` до следующего
   совпадения уровня `≤ k` — его дети («до следующего родителя»).
4. **Unmatched** (не подошёл ни один уровень) — `tail` текущего самого
   глубокого узла, считается отдельно (`tail (N)`). Строка глубокого уровня до
   первого родителя — в корневой `other (N)`.
5. **Счётчики**: `label (N)` — прямые дети + tail. Порядок узлов — **по первому
   появлению** (детерминизм; сортировка по частоте не вводится в v1).
6. **Режимы**: `counts` (только узлы) и `lines` (узлы + первые `max_lines`
   строк на узел).
7. **Капы**: `max_nodes` на уровень (дефолт 20); сверх — строка
   `… +K nodes → <id>.groups`. Аналог `overflow_file` в поиске.
8. **Критические строки не схлопываются в счётчик**: строка, где
   `_critical.is_critical(line)` истинно, всегда присутствует в view как
   строка узла (в пределах капа) **и** гарантированно попадает в
   `<id>.errors`; sidecar для treegroup-строк пишется по `find_critical`
   независимо от `status` (см. BUG-RATCHET-search-critical).
9. **Значения не нормализуются** (IP, ID, адреса, query-строки): метка — только
   захваченный текст. Точный `dedup` — только побайтно идентичных строк.
10. **Отключено** при: `--filter`, `protected`, `lossless`, JSON-passthrough,
    `preserve_list_rows`, lockfile-сводке `git/diff`, NUL-stdout, `--raw`,
    дубль-строках (dedup), read-строках (v1 — только stdout), наличии маркеров
    агентов в источнике (`unsafe_source`). Причина фиксируется в
    `processing.applied` как `treegroup_disabled:<reason>`.
11. Идемпотентность и детерминизм — как у всех стадий (конституция 6.4):
    одинаковый вход → байт-в-байт одинаковый view и sidecar.

## 2. Архитектура

| Слой | Где | Что делает |
|---|---|---|
| Построитель | **новый** `multi_cli/plugins/_treegroup.py` | `build(lines, levels, opts) -> (tree_text, nodes)`; один проход, предкомпилированные regex, капы, индекс узлов |
| Интеграция | `multi_cli/plugins/_engine.py` (`_process_inner`) | стадия после `state_machine`/`line_ops` и **до** `preview`; гварды п.1.10; маркеры `applied`; `view.format = "tree"` |
| Индекс узлов | sidecar `<id>.groups` (JSONL) через `store.spill` | `{i, depth, path:[labels], count, tail, ranges:[[start,end],…], source:{channel, sha256}}`; публикация в row как `groups: {path, bytes, lines, sha256}` |
| Раскрытие | `multi_cli/exec.py` (`_expand_id_locked`) + новый флаг `--group N` | читает `<id>.groups`, проверяет `source.sha256`, режет **байтовые диапазоны** исходного spill, печатает точные байты |
| Конфиг | `multi_cli/config.py` | `treegroup: {max_levels: 4, max_nodes: 20, max_lines: 3, max_pattern_len: 512}` |
| Манифест | `multi_cli/plugins/<domain>/manifests/*.yml` | `treegroup: {levels: [...], mode: counts\|lines, max_nodes, max_lines}` |
| Ad-hoc | `--attr treegroup.1=… --attr treegroup.2=… [--attr treegroup.mode=lines]` | уровни без манифеста |

## 3. Задачи

### 18.1 Модуль `_treegroup.py`
- `compile_levels(levels, max_levels, max_pattern_len)` — валидация: список
  непустых строк, длина каждого ≤ `max_pattern_len`, `re.compile` в try/except;
  невалидный уровень → `ValueError` (движок превращает в
  `treegroup_disabled:bad_level`).
- `build(lines, compiled, mode, max_nodes, max_lines, truncate_line_at,
  is_critical)` → `(text, nodes)`; `nodes[i] = {depth, path, count, tail,
  line_numbers}`.
- Нормализация переводов строк: вход — уже нормализованный текст движка
  (`\n`), терминальный LF не считается строкой (BUG-137/BUG-142).
- Нумерация узлов стабильна: индекс = порядок первого появления.

### 18.2 Интеграция в `_engine._process_inner`
- Точка: после блока `state_machine`/`line_ops` (после `summarized_diff`),
  **до** `preview`.
- Гварды п.1.10; при срабатывании — `applied.append("treegroup")` +
  `treegroup:level{n}` для задействованных уровней; при капе —
  `treegroup_capped`.
- `view.format = "tree"`; дальше работают существующие стадии: safe-list
  (метки могут содержать маркеры), `_errors_sidecar`, `errors_inline_cap`,
  `critical_recovery`, `errors_section`, потолок «view ≤ raw» (17-economy-hardening.md T1).
- Sidecar: `_errors_sidecar` получает признак `force_all_critical=True` для
  treegroup-строк (критические строки по `find_critical` независимо от
  `status`).
- Fail-open: любое исключение построителя → `treegroup_disabled:error`,
  обработка продолжается обычным конвейером (конституция 6.9).

### 18.3 Индекс узлов и байтовые диапазоны
- `nodes` → `<id>.groups` (JSONL) через `store.spill(id, "groups", …)`;
  row получает `groups: {path, bytes, lines, sha256}`.
- **Диапазоны — байтовые** (`[start, end)` в исходном spill), а не номера
  строк: `_verified_spill_text` декодирует с `newline=None`
  (`_engine.py:340-346`), поэтому нормализованные номера строк не совпадают с
  байтовыми границами для CRLF/CR-источников.
- **Без повторного чтения файла (аудит F4):** `process()`/`_process_inner`
  должны один раз прочитать байты spill, сверить `sha256`, декодировать и
  передать `source_bytes` в стадию treegroup; смещения считаются сканированием
  `b"\r\n|\r|\n"` по этим же байтам. Это убирает TOCTOU и двойной IO.
- `groups.source = {channel: "stdout", sha256: <based_on>}`; при несовпадении
  хеша на раскрытии — `rc 2`, никакого молчаливого отката.
- Если байты недоступны/изменились — `groups` не публикуется,
  `applied.append("treegroup_no_index")`, раскрытие недоступно (rc 2 + hint).
- `store.clear_spills` (`store.py:79`) обязан включать канал `groups`, иначе
  повторное использование `id` оставит устаревший индекс.
- `multi-search --results` (`*.stdout *.stderr *.view *.errors`) — **включить
  `*.groups`** (структурированный JSONL, поиск по нему безопасен) и отразить в
  `doc/state/04-search.md`.

### 18.4 Раскрытие узла
- Новый флаг `--group N` (int): только вместе с `--expand ID`; несовместим с
  `--view`, `--bytes`, `--text`; standalone-режим как у `--expand`
  (валидация в `exec.main` рядом с существующими правилами).
- `_expand_id_locked`: если `--group`, читать `<id>.groups`, найти узел `i`,
  сверить `source.sha256` с файлом канала, вырезать байтовые диапазоны,
  вывести в stdout **побайтно** (для `--bytes` не применимо).
- Ошибки: нет sidecar / нет узла / битый JSONL / несовпадение sha256 →
  `cli_mod.fail(..., rc 2)` с hint; никакого молчаливого отката на весь канал.
- Дубль-строки (dedup) sidecar не имеют → `rc 2` + hint «node index
  unavailable for duplicate rows; use --expand ID».

### 18.5 Манифесты и атрибуты
- Ключ манифеста `treegroup:` (схема в `doc/state/11-data-formats.md` §6).
- Ad-hoc: `--attr treegroup.<N>=<regex>`; **нумерация уровней — с
  ведущими нулями (`treegroup.01`, `treegroup.02`)**, потому что движок
  обходит `attrs` через `sorted()` (`_engine.py:423-428`) и лексикографический
  порядок ломает `10 < 2`; нечисловые `treegroup.*` ключи — только
  `mode`/`max_nodes`/`max_lines`.
- Атрибуты treegroup **не обязаны** быть объявлены в `attributes:` манифеста
  (иначе ad-hoc не работает) — это явное исключение из текущего правила
  «`attr:KEY` только для объявленных» (`_engine.py:423-428`), фиксируется в
  документации.
- Дубликаты `--attr` с одинаковым ключом перезаписываются
  (`cfg["_attrs"] = attrs`, `exec.py:946-951`) — валидировать и сообщать
  `rc 2` при повторе `treegroup.<N>`.

### 18.6 Конфиг и валидация
- `DEFAULT_CONFIG["treegroup"] = {"max_levels": 4, "max_nodes": 20,
  "max_lines": 3, "max_pattern_len": 512}`; deep-merge через `plugins`.
- Валидация как у лимитов поиска: неотрицательные целые, `bool` отклоняется,
  строки приводит загрузчик конфига; ошибка → структурированный `rc 2` **до**
  запуска команд.

### 18.7 Тесты
- Новый `tests/test_treegroup.py`: уровни и приоритет (первый выигрывает),
  «до следующего родителя», unmatched/tail, `other`, капы и overflow, режимы
  `counts|lines`, детерминизм (два прогона байт-в-байт), идемпотентность
  (`_mc_processed`), невалидный regex, превышение `max_pattern_len`,
  `max_levels`, метки с маркерами агентов (safe-list), критические строки
  (видны + в sidecar), CRLF/CR-источник (байтовые диапазоны), источник
  изменён/удалён (`treegroup_no_index`).
- `tests/test_exec.py`: `--group` — валидный узел, отсутствующий узел, битый
  sidecar, несовпадение sha256, дубль-строка, несовместимость с
  `--view/--bytes/--text`, standalone-валидация, lock id.
- `tests/test_plugins.py`, `tests/test_lifecycle_plugins.py`: отключения
  (`--filter`, `protected`, `lossless`, JSON, `preserve_list_rows`,
  lockfile-сводка, NUL, `--raw`, read-строка), сохранение `errors_section`,
  потолок «view ≤ raw».
- `tests/test_integrity_regressions.py`: `view.format == "tree"`,
  `groups` в row, `based_on`, sha256 sidecar.
- Ratchet-сэмплы: `access-log-tree`, `build-log-tree`, `pytest-tree`
  (с `must_contain`, `check_fact_recall`, `expect_view`);
  `scripts/audit_ratchet.py` — гейт ≥20% либо обоснованный SKIP.
- `tests/test_hooks_bench.py`: post-хук с treegroup-строкой (parity).

### 18.8 Документация и конституция
- `doc/state/05-plugin-engine.md` — новая стадия, порядок, гварды, маркеры
  `applied`, `view.format: tree`.
- `doc/state/11-data-formats.md` — `row.groups`, схема `<id>.groups`, ключ
  манифеста `treegroup`, атрибуты, `view.format ∈ {lines, json, tree}`.
- `doc/state/03-exec.md` — флаг `--group`, правила валидации, rc.
- `doc/state/02-cli-config.md` — ключ `treegroup` (**число ключей
  `DEFAULT_CONFIG` 24 → 25**).
- `doc/state/10-testing-quality.md` — сэмплы **64 → 67**.
- `doc/state/06-plugin-catalog.md` — если манифесты начнут использовать
  `treegroup` (число манифестов не меняется).
- `doc/state/12-agent-usage.md`, `README.md`, `start.mdc`, `CHANGELOG.md`,
  версия (minor).
- `doc/state/verify_docs.py` — обновить жёстко заданные числа (24 → 25
  ключей, 64 → 67 сэмплов); ссылки `path.py:LINE` в `doc/state/*` проверять
  **после** реализации.
- **Поправка конституции (отдельный коммит):** 4.3 — добавить условное поле
  `groups`; 4.4 — `format ∈ {lines, json, tree}`; 6.11 — состав `view` и
  допустимые `format`; 4.10–4.18 — подсказка про раскрытие узла остаётся
  справочной (не директива).

### 18.9 Бенч и гейты
- `scripts/bench_representative.py`: задачи на access.log/лог сборки
  (raw vs tree), parity-гейты как у остальных; отчёт — `benchmark/18-benchmark-report.md`
  по образцу [benchmark/15-benchmark-report.md](../../benchmark/15-benchmark-report.md) (17-economy-hardening.md T10).
- Гейты приёмки: `pytest` (100% statements+branches),
  `doc/state/verify_docs.py`, `scripts/audit_ratchet.py` (без FAIL по росту
  view), `multi-exec --help` / `multi-search --help` rc 0.

## 4. Порядок работ

1. 18.1 + 18.2 + 18.7 (модуль, стадия, тесты) — без sidecar и раскрытия.
2. 18.3 + 18.4 (индекс + `--group`) — вместе с тестами на CRLF/CR и sha256.
3. 18.5 + 18.6 (манифесты, атрибуты, конфиг) + 18.8 (доки, конституция).
4. 18.9 (бенч, отчёт).
Зависимости: `17-economy-hardening.md` T1 (потолок «view ≤ raw») и T2 (`min_input_length`)
должны быть в коде до 18.2; T6 (scoring) — совместим, но не обязателен.

## 5. Риски

| Риск | Митигация |
|---|---|
| Потеря критических строк в counts-дереве | п.1.8 + sidecar по `find_critical` для всех treegroup-строк + fact-recall в ratchet (прецедент BUG-RATCHET-search-critical) |
| Несовпадение номеров строк и байтов (CRLF/CR) | байтовые диапазоны из `source_bytes` + сверка sha256 (18.3) |
| Взрыв узлов (уникальные IP/пути/query) | `max_nodes` + overflow-указатель + запрет нормализации |
| ReDoS/стоимость пользовательских regex | `max_levels`, `max_pattern_len`, предкомпиляция, один проход |
| Дерево больше raw на малом вводе | потолок 17-economy-hardening.md T1 → view не публикуется |
| Сложные/неоднозначные уровни | правило «первый уровень выигрывает», `treegroup:level{n}` в `applied` |
| Регрессия существующих плагинов | гварды п.1.10 + `treegroup_disabled:<reason>` + fail-open |
| Устаревший sidecar при повторном id | `store.clear_spills` должен включать канал `groups` (18.3) |

## 6. Оценка

**M (4–6 дней)**: модуль и стадия (1–2), индекс+раскрытие (1–2), манифесты/
атрибуты/конфиг (0,5–1), тесты и сэмплы (1), доки/verify_docs/конституция (0,5–1).

## 7. Чек-лист

- [ ] 18.1 модуль `_treegroup.py` + тесты
- [ ] 18.2 стадия в `_engine` + гварды + маркеры `applied`
- [ ] 18.3 sidecar `<id>.groups` (байтовые диапазоны) + `clear_spills`
- [ ] 18.4 `--expand ID --group N` + валидация и ошибки
- [ ] 18.5 манифесты и ad-hoc атрибуты (нумерация с нулями)
- [ ] 18.6 конфиг `treegroup` + валидация
- [ ] 18.7 тесты, сэмплы (64 → 67), fact-recall
- [ ] 18.8 доки, `verify_docs.py` (24 → 25 ключей), поправка конституции
- [ ] 18.9 бенч и отчёт
- [ ] Гейты: pytest 100%, `verify_docs.py` OK, `audit_ratchet.py` без FAIL
