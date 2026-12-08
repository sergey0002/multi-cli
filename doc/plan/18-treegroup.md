# Нереализованное: treegroup (остаток)

Базовая стадия уже в коде: `_treegroup.py` (`resolve/build/serialize`), стадия в
`_engine`, `view.format="tree"`, `row.groups`, `<id>.groups`, `--expand ID --
group N`, sidecar `force_all_critical`, канал `groups`, `*.groups` в `--results`,
публикация в хуке, ключ конфига. Тесты (`tests/test_treegroup.py`, 507 строк) и
сэмплы (`access-log-tree`, `build-log-tree`, `syslog-tree`) проходят; `tests/
samples` — 67. Ниже — только остаток.

## 1. Preflight-валидация до запуска — НЕТ
Сейчас неверные `treegroup.*` атрибуты/конфиг дают `treegroup_disabled:bad_*`
**после** выполнения команды (fail-open).
**Сделать:** в `exec.main`, если заданы `treegroup.*` атрибуты или `treegroup` в
конфиге, вызвать `_treegroup.resolve` на пустом манифесте; ошибка →
`fail("bad treegroup ...", rc 2)` до запуска батча. Проверить: плохой regex,
`mode` не из `counts|lines`, лимиты ≤0, `max_levels` превышен, дубль
`treegroup.N` (последний уже ловится отдельно).
**Приёмка:** невалидная конфигурация → rc 2 без побочных эффектов; валидная —
как сейчас.

## 2. Манифесты не используют `treegroup`
**Сделать:** объявить `treegroup: {levels:[...], mode: counts|lines,
max_nodes, max_lines}` и `view.format: "tree"` там, где это даёт экономию:
- `search/grep|rg` — уровень 1 `^([^:]+):` (файл), уровень 2 `:\d+:` (строка);
  **осторожно:** counts-only уже даёт `group_by`; сравнить экономию, не
  ухудшить fact-recall;
- `build/*` — шаг/ошибка; `docker logs` — сервис/строка.
Добавить golden-тесты в манифест и ratchet-сэмпл.
**Приёмка:** диспетчеризация и golden зелёные; ratchet не хуже (≥20% или SKIP).

## 3. Документация верхнего уровня — ЧАСТИЧНО
`doc/state/{02,03,05,11}` уже описывают treegroup. Осталось:
- `README.md`, `start.mdc`, `CHANGELOG.md`: `--group`, `row.groups`,
  `view.format: tree`, ключ конфига `treegroup`, счётчики сэмплов 67;
- `doc/constitution.md` 4.3 (`groups`), 4.4/6.11 (`format ∈ {lines,json,tree}`);
- `doc/state/06-plugin-catalog.md` — если манифесты начнут использовать
  `treegroup`;
- `doc/state/04-search.md` — `*.groups` уже указан, проверить фактический вывод.
**Приёмка:** `verify_docs.py` OK; все ссылки валидны; числа (25 ключей,
67 сэмплов) синхронны.

## 4. Бенчмарк — НЕТ
**Сделать:** добавить в `scripts/bench_representative.py` задачи на `access.log`
и лог сборки (raw vs tree), parity-гейты как у остальных (exit/stdout/stderr/
truncation, `large_savings`), опубликовать
`benchmark/18-benchmark-report.md` по методологии
[../../benchmark/README.md](../../benchmark/README.md). Убедиться, что потолок
«view ≤ raw» ([17](17-economy-hardening.md) T1) не нарушается.
**Приёмка:** отчёт воспроизводится офлайн; рост view не допускается.

## Риски, которые нельзя сломать
Критические строки → `force_all_critical` + sidecar; CRLF/CR → байтовые
диапазоны + sha256; взрыв узлов → `max_nodes` + overflow; ReDoS →
`max_levels`/`max_pattern_len`; дерево больше raw → потолок 17 T1.