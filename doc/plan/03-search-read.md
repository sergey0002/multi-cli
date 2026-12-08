# Нереализованное: search и read

Только открытые требования. Реализованное — в
[../state/04-search.md](../state/04-search.md) и
[../state/06-plugin-catalog.md](../state/06-plugin-catalog.md).

## 1. Counts-first порог в плагине
**Сейчас:** `search/grep|rg` всегда группируют по файлу; порог переключения
`max_inline` (30) отсутствует.
**Как сделать:**
1. Добавить `max_inline` (конфиг, 30) для `search/*`; при `hits > max_inline`
   view = `file:count`, иначе `file:line:text`.
2. При выборе строк — применять `truncate_line` к длинным.
3. Хранить оба варианта: counts — view, строки — `matches`/`--expand`.
4. Тесты: 10 vs 500 совпадений.
**Приёмка:** при >30 совпадений view — counts + «Narrow»-хинт; ≤30 — строки.

## 2. «Только файлы» как первый шаг
**Сейчас:** `--files-with-matches` есть вручную; автопереключения нет.
**Как сделать:** при большом числе файлов (`files > threshold`) view = список
путей; строки — по повторному запросу/`--expand`; хинт с сужением.
**Приёмка:** 500 совпадений → пути ≤ N строк; полный список в файле.

## 3. Формат дерева с заголовком и рекурсией
**Сейчас:** `_build_tree` даёт `tree.dirs` + `files_overflow`, но без текстового
заголовка и без «+N files» на каждом уровне.
**Как сделать:**
1. Печатать header `[view by search/<plugin> | based_on sha256:… | filter: … |
   shown A of B]`.
2. Для каждого каталога: `count`, топ-`max_files_per_dir` файлов по
   `(нет score, -score, -count, имя)`, хвост `… +N files → FILE`.
3. Рекурсивная свёртка подкаталогов; детерминированный порядок.
4. Тесты: вложенные каталоги, overflow, пустой каталог.
**Приёмка:** папка не исчезает; хвост ведёт на полный список; байт-в-байт
стабильно.

## 4. Переиспользование tree/group для других выводов
**Сейчас:** формат только в `multi-search` и `line_ops.group_by`.
**Как сделать:** ввести общий рендерер групп (`group`/`tree`) и применить к логам
установки (`progress · warnings · errors`), спискам пакетов, `docker ps`.
**Приёмка:** одинаковый визуальный контракт, счётчики и хвосты.

## 5. Плагин `read/bat`
**Сейчас:** нет.
**Как сделать:** манифест `read/bat` (prefix `bat`): `preview_min_lines`,
`head/tail`, `truncate_line_at`; при `--plain`/`-p` — как cat; save-path не
менять.
**Приёмка:** `bat file` даёт окно с omitted-метками.

## 6. Ratchet-пороги чтения/поиска
**Сейчас:** не проверяются; `search/rg` 0%, `search/grep` FAIL (367 critical),
`read/head|nl|sed|tail` window-samples 0% (см.
[../../benchmark/16-ratchet-inventory.md](../../benchmark/16-ratchet-inventory.md)).
**Как сделать:** подобрать фикстуры/пороги; для window-сэмплов — `SKIP`, если
view намеренно не строится; для `search/grep` решить fact-recall (sidecar или
ослабить критерий — см. [../../doc/bugreports/BUG-RATCHET-search-critical.md](../bugreports/BUG-RATCHET-search-critical.md)).
**Приёмка:** нет `FAIL` по росту; факты сохранены.