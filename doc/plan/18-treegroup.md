# Нереализованное: treegroup (остаток)

Базовая стадия уже в коде (см. [../state/05-plugin-engine.md](../state/05-plugin-engine.md),
[../state/03-exec.md](../state/03-exec.md), [../state/11-data-formats.md](../state/11-data-formats.md)).
**Ниже — только то, чего нет.**

## 1. Тесты: есть, но 4 падают; сэмплов нет
`tests/test_treegroup.py` (507 строк) добавлен, но падают:
`TestBuild::test_optional_capture_group_not_participating`,
`TestEngineStage::test_capped_marker`, `TestExpandGroup::test_expand_node`,
`TestExpandGroup::test_binary_stdout_unavailable`. `tests/samples` — 64.
**Сделать:** починить реализацию под тесты (или тесты под контракт), затем
добавить сэмплы.
- `tests/test_treegroup.py`: приоритет уровней (первый выигрывает), «до
  следующего родителя», `tail`/`other`, капы и `… +K nodes`, режимы
  `counts|lines`, детерминизм (два прогона байт-в-байт), идемпотентность,
  невалидный regex/`max_pattern_len`/`max_levels`, safe-list меток,
  критические строки (view + sidecar), CRLF/CR-диапазоны, изменённый источник.
- `tests/test_exec.py`: `--group` — валидный узел, нет узла, битый sidecar,
  hash mismatch, дубль (`groups` нет), несовместимости с `--view/--bytes/--
  text`, standalone-валидация, лок.
- `tests/test_plugins.py`/`test_lifecycle_plugins.py`: отключения (filter,
  protected, lossless, JSON, preserve_list_rows, lockfile, NUL, raw, read).
- Сэмплы `access-log-tree`, `build-log-tree`, `pytest-tree` с `must_contain`
  и `check_fact_recall`; обновить `verify_docs.py` (64 → 67).
**Приёмка:** 100% ветвей; fact-recall зелёный; ratchet ≥20% или SKIP.

## 2. Валидация до запуска — нет
Сейчас неверная конфигурация/атрибуты дают `treegroup_disabled:bad_*`
**после** выполнения команды (fail-open).
**Сделать:** в `exec.main` преflight: если заданы `treegroup.*` атрибуты или
`treegroup` в конфиге, вызвать `_treegroup.resolve` на фиктивном манифесте;
невалидно → `fail(..., rc 2)` до запуска батча.
**Приёмка:** плохой regex/режим/лимит → rc 2 без выполнения команд.

## 3. Манифесты — ни один не использует `treegroup`
**Сделать:** объявить `treegroup: {levels:[...], mode, max_nodes, max_lines}`
там, где это полезно (`search/*` — файл/строка; `build/*` — шаг/строка), и
`view.format: "tree"`; добавить golden-тесты в манифесты.
**Приёмка:** диспетчеризация/золотые тесты зелёные; ratchet плагина не хуже.

## 4. Документация и гейты — частично
Состояние кода уже описано (`03`, `04`, `05`, `11`, `02`), но:
- `README.md`, `start.mdc`, `CHANGELOG.md` — раздел про treegroup и `--group`;
- `doc/state/10-testing-quality.md` — новые сэмплы (64 → 67);
- `doc/state/06-plugin-catalog.md` — если манифесты начнут использовать
  `treegroup`;
- поправка `doc/constitution.md` 4.3/4.4/6.11 (`groups`, `format: tree`);
- `verify_docs.py`: число сэмплов (64 → 67) после добавления.
**Приёмка:** `verify_docs.py` OK; ссылки `path.py:LINE` валидны.

## 5. Бенчмарк — нет
**Сделать:** задачи на `access.log`/лог сборки (raw vs tree) в
`scripts/bench_representative.py`, parity-гейты как у остальных, отчёт
`benchmark/18-benchmark-report.md` по
[../../benchmark/README.md](../../benchmark/README.md).
**Приёмка:** отчёт воспроизводится офлайн; рост view не допускается
(потолок [17](17-economy-hardening.md) T1).

## Риски, которые нельзя сломать в остатке
- Критические строки → `force_all_critical` + sidecar.
- CRLF/CR → байтовые диапазоны + sha256 (`line_spans`).
- Взрыв узлов → `max_nodes` + overflow-указатель.
- ReDoS → `max_levels`/`max_pattern_len`, один проход.
- Дерево больше raw → потолок `view ≤ raw` (17 T1).