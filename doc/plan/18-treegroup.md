# Нереализованное: механизм `treegroup`

Иерархическая группировка длинных неструктурированных выводов (логи, CI,
`access.log`) с раскрытием узла. Отличие от `line_ops.group_by` (плоско, все
строки) и `aggregate` (только счётчики): дерево «родитель → дети до следующего
родителя», капы и байтовое раскрытие.

## Уже есть в рабочем дереве (не повторять)
- `multi_cli/plugins/_treegroup.py` — построитель: уровни-regex, один проход,
  стек, `counts|lines`, `max_nodes`, байтовые диапазоны, `TreegroupError`.
- `DEFAULT_CONFIG["treegroup"]` — `{max_levels,max_nodes,max_lines,max_pattern_len}`
  (ключей конфига теперь 25).
- `store.clear_spills` включает канал `groups`.
- `_engine.process` читает spill **один раз** и передаёт `source_bytes` в
  `_process_inner` (основа для байтовых смещений); `_engine` импортирует
  `_treegroup`.
- `force_all_critical` в `_errors_sidecar` (основа для sidecar treegroup).

## Семантика (контракт)
1. Уровни `L1..Ln` (n ≤ `max_levels`); метка — `group(1)` или весь match;
   обрезается `truncate_line_at`, проходит safe-list.
2. Уровни сверху вниз, первое совпадение выигрывает; строка уровня `k` —
   родитель для последующих строк уровней `>k` до следующего `≤k`.
3. Unmatched → `tail (N)` текущего узла; строка до первого родителя → `other`.
4. Счётчик узла — прямые дети + tail; порядок — по первому появлению.
5. Капы: `max_nodes` на уровень; сверх — `… +K nodes → <id>.groups`.
6. Критические строки (`_critical.is_critical`) не схлопываются: остаются
   строкой узла (в пределах капа) и попадают в `<id>.errors` через
   `force_all_critical` независимо от `status`.
7. Значения не нормализуются (IP/ID/адреса/query); dedup — только точные.
8. Отключено при `--filter`, `protected`, `lossless`, JSON-passthrough,
   `preserve_list_rows`, lockfile-сводке, NUL-stdout, `--raw`, read-строках,
   `unsafe_source`, null-канале. Причина → `applied:
   treegroup_disabled:<reason>`.
9. Детерминизм и идемпотентность обязательны.

## Осталось сделать

### 1. Стадия в `_engine._process_inner`
Вставить после `state_machine`/`line_ops`, **до** `preview`. Вызывать
`_treegroup.build(lines, levels, opts)`, используя `source_bytes` (не повторно
читать spill). Гварды из п.8; `applied.append("treegroup")`,
`treegroup:level{n}`, при капе `treegroup_capped`; `view.format="tree"`.
Любое исключение → `treegroup_disabled:error` и обычный конвейер (fail-open).
**Приёмка:** дерево строится; при выключенном уровне view как раньше.

### 2. Индекс узлов и раскрытие
- Публиковать `groups` через `store.spill(id,"groups",jsonl)` и в row
  `groups:{path,bytes,lines,sha256}`; JSONL-узел
  `{i,depth,path,count,tail,ranges:[[start,end]],source:{channel,sha256}}`.
- `ranges` — **байтовые** `[start,end)` в исходном spill (CRLF/CR!); при
  недоступных/изменённых байтах — `treegroup_no_index`, rc 2 при раскрытии.
- Новый флаг `multi-exec --expand ID --group N` (только с `--expand`;
  несовместим с `--view/--bytes/--text`): прочитать `.groups`, найти узел,
  сверить `source.sha256`, вырезать байты, вывести точно. Ошибки (нет файла/
  узла/битый JSON/несовпадение hash/дубль) → `fail(... rc 2)` с hint.
- Включить `groups` в публикацию `hooks.post` и в `--results`
  (`*.groups`) — иначе агент/поиск их не видят.
**Приёмка:** раскрытие возвращает точные байты для CRLF/CR; stale id → rc 2.

### 3. Манифесты, атрибуты, конфиг
- Ключ `treegroup: {levels:[...], mode, max_nodes, max_lines}` в манифестах,
  где нужен (например `search/*`, `build/*`), и `view.format:"tree"`.
- Ad-hoc: `--attr treegroup.01=<regex>`… (нумерация с ведущими нулями, потому
  что `attrs` обходятся `sorted()`); `treegroup.mode/max_nodes/max_lines`.
  Это явное исключение из правила «`attr:KEY` только для объявленных».
  Повтор ключа → `rc 2`.
- Валидация конфига (неотрицательные int, не bool) до запуска команд.
**Приёмка:** невалидный уровень/дубль → rc 2; валидный ad-hoc работает.

### 4. Тесты и сэмплы
- `tests/test_treegroup.py`: приоритет уровней, tail/other, капы/overflow,
  `counts|lines`, детерминизм (байт-в-байт), идемпотентность, bad regex/
  `max_pattern_len`/`max_levels`, маркеры агентов (safe-list), критические
  строки (view+sidecar), CRLF/CR-диапазоны, изменённый источник.
- `tests/test_exec.py`: `--group` (валидный/нет узла/битый sidecar/hash mismatch/
  дубль/несовместимости/лок).
- `tests/test_plugins.py`, `test_lifecycle_plugins.py` — все отключения п.8;
  `test_integrity_regressions.py` — `view.format=="tree"`, `row.groups`.
- Сэмплы `access-log-tree`, `build-log-tree`, `pytest-tree` с `must_contain`
  и `check_fact_recall`; обновить число сэмплов в `verify_docs.py` (64 → 67).
**Приёмка:** 100% ветвей; fact-recall зелёный.

### 5. Документация и гейты
- `doc/state/05` (стадия/порядок/гварды), `11` (`row.groups`, схема `.groups`,
  `view.format`), `03` (`--group`), `02` (ключ уже есть), `10` (сэмплы),
  `04` (`*.groups` в `--results`), `README.md`, `start.mdc`, `CHANGELOG.md`;
  поправка конституции (4.3/4.4/6.11).
- Бенч `benchmark/18-benchmark-report.md` (по методологии
  [../../benchmark/README.md](../../benchmark/README.md)), parity как у
  остальных.
**Приёмка:** `verify_docs.py` OK, `audit_ratchet.py` без FAIL по росту,
`multi-exec --help` rc 0.

## Риски
- Потеря критических строк → п.6 + sidecar + fact-recall.
- CRLF/CR и байтовые диапазоны → только `source_bytes` + sha256.
- Взрыв узлов (уникальные IP/пути) → `max_nodes` + overflow.
- ReDoS пользовательских regex → `max_levels`, `max_pattern_len`, один проход.
- Дерево больше raw на малом вводе → потолок «view ≤ raw»
  ([17](17-economy-hardening.md) T1).