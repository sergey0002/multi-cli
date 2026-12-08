# BUG-RATCHET-search-critical · P2 · view `search/grep` теряет critical-строки без sidecar

**Статус:** ИСПРАВЛЕН (вариант 1).

## Исправление
- `multi_cli/plugins/_engine.py::_errors_sidecar`: для плагинов `search/*` sidecar
  пишется из **всех** critical-строк оригинала (`find_critical`), даже при
  успешном прогоне; секция `SUMMARY: N error line(s)` во view не добавляется
  (совпадения — не ошибки), вместо неё в `hint` указывается путь к sidecar.
- `multi_cli/plugins/_critical.py::missing_critical_with_sidecar`: кредит получают
  все critical-строки оригинала, присутствующие в sidecar с точным кодированием
  `×N` (политика записи решается движком; проверка лишь подтверждает, что строка
  адресуема).
- Регресс-тест: `tests/test_ratchet.py::test_search_plugin_keeps_every_critical_line_in_sidecar`.

## Ожидание
`../plan/01-engine-generic.md` §1.1: ratchet каждого плагина проверяет, что ни одна
critical-строка оригинала не потеряна молча (есть в view **или** в errors-sidecar).

## Факт
Sample `grep-hits` (плагин `search/grep`): экономия 70.8%, но
**missing critical=367**. View группирует по файлам (counts-first), строки
совпадений не публикуются; errors-sidecar у search-плагинов не создаётся
(движок пишет его только для `test/lint/build/pkg`). Строки реально содержат
слово `error` (это совпадения запроса, а не ошибки) и отсутствуют и во view, и
в sidecar.

## Воспроизведение
```bash
PYTHONPATH=$PWD python3 scripts/audit_ratchet.py
# plugins=50 with_samples=50 with_golden=50 qualifying=31
grep -n "search/grep" benchmark/16-ratchet-inventory.md
# | search/grep | 1 | grep-hits: 70.8%, missing critical=367, ... gate=FAIL |
```

## Код
- `multi_cli/plugins/_engine.py:168` `_errors_sidecar`: sidecar пишется только для
  `plugin.startswith(("test/","lint/","build/","pkg/"))` (строка 182).
- `search/grep` view = `group_by` counts-first (`plugins/search/manifests/grep.yml`),
  поэтому строки не попадают в view.
- Полный raw остаётся в `stdout.path`; это не «тихая» потеря данных, но
  гарантия fact-recall не выполнена.

## Влияние
Агент, читающий только view, не увидит конкретные совпадения со словом `error`;
sidecar их тоже не содержит. Нужно `--expand`/`matches_file`.

## Варианты решения
1. Писать sidecar с critical-строками и для search-плагинов.
2. Ослабить ratchet-критерий для search (counts-first by design), явно
   задокументировав исключение.

## Проверка
```bash
PYTHONPATH=$PWD python3 -m pytest -q --no-cov tests/test_ratchet.py
```