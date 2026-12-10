# multi-search: пакетный поиск по нескольким паттернам

Источник: `README.md` (раздел multi-search) и `batch-calls.mdc`. Актуальные флаги сверяй с `multi-search --help`.

```
multi-search [--root DIR] --pattern STR [--pattern STR ...] [POSITIONAL ...]
  [--include GLOB ...] [--exclude GLOB ...] [--results]
  [--max-per-file N] [--max-total N] [--context N] [--after-context N] [--before-context N]
  [--truncate N] [--rank {bm25|none}] [--tokenizer {word|code}] [--top-score]
  [--flat] [--strict-limits] [--output FILE]
  [--filter "|word|word"] [--since YYYY-MM-DD] [--until YYYY-MM-DD]
  [--count] [--files-with-matches] [--only-matching]
```

## Флаги

| Флаг | Тип / по умолчанию | Назначение |
|------|--------------------|------------|
| `--root DIR` | str | корень поиска (обязателен; `root="."` требует `--include`) |
| `--pattern STR` | str, повторяемый | regex; alternation `a\|b` и несколько `--pattern` объединяются по OR |
| `--include GLOB` | str, повторяемый | включаемые файлы |
| `--exclude GLOB` | str, повторяемый | исключаемые файлы/каталоги (приоритет над `--include`) |
| `--results` | flag | искать по spill-файлам прошлых прогонов (`*.stdout *.stderr *.view *.errors *.groups`) |
| `--max-per-file N` | int (5) | лимит совпадений на файл (flat) |
| `--max-total N` | int (100) | общий лимит (flat) |
| `--context N` | int (0) | строк контекста вокруг совпадения |
| `--after-context N` / `--before-context N` | int (0) | контекст после / до |
| `--truncate N` | int (300) | cap длины текста совпадения (символы) |
| `--rank` | `bm25` \| `none` | ранжирование (при активном `--filter` принудительно `none`) |
| `--tokenizer` | `word` \| `code` | токенизация BM25 (`code` режет camelCase/snake_case) |
| `--top-score` | flag | добавить `_meta.scores` (`min/mean/max`) |
| `--flat` | flag | плоский inline-список вместо дерева |
| `--strict-limits` | flag | при любом усечении inline пуст, полный результат — в файле |
| `--output FILE` | str | путь файла деталей (перезаписывает указанный путь) |
| `--filter "\|word\|word"` | str | строгий OR-фильтр строк; контекстные строки удаляются |
| `--since` / `--until` | `YYYY-MM-DD` | фильтр по mtime (UTC, включительно) |
| `--count` | flag | строки `{file, count}` вместо совпадений |
| `--files-with-matches` | flag | только список файлов |
| `--only-matching` | flag | только совпавшие фрагменты |
| `--json` | flag | зарезервирован (JSONL и так формат вывода) |

Grep-совместимость: `-e PATTERN`, `-i`, `-w`, `-F`, `-x`, `-n`/`-H` (no-op), `-c`, `-l`, `-o`, `-v`, `-r`/`-R`, `-A N`, `-B N`, `-C N`, `--exclude G`, `--regexp`, `--ignore-case`, `--word-regexp`, `--fixed-strings`, `--whole-line`, `--count`, `--files-with-matches`, `--only-matching`, `--invert-match`, `--recursive`; поддержаны кластеры (`-iw`), приклеенные значения (`-A2`, `-efoo`), `--flag=value`, `--` и `-h/--help`. Неизвестный короткий флаг → rc 2.

Это **не** замена GNU grep: движок — Rust regex в ripgrep, fallback — `grep -E`; диалекты, экранирование, smart-case и обработка скрытых файлов/ignore-файлов различаются. Когда нужна точная семантика GNU grep, запусти настоящий grep через `multi-exec` и читай `stdout.path`.

## Позиционные аргументы и пути

- С `-r` и явными `-e/--pattern` позиционные трактуются как пути (даже несуществующие), чтобы опечатка не расширяла поиск до cwd.
- Без `--root` при двух и более позиционных аргументах (где остальные — существующие пути) первый — паттерн, остальные — пути.
- Одиночный путь-файл → `root = dirname`, явный файл; несколько файлов допустимы только из одного каталога.
- Явные файлы нельзя сочетать с `--include`, `--exclude`, `--results`; системно исключённые пути и spill как позиционный файл отклоняются.

## Backends и исключения

- `rg -n --json --no-heading -S` + `-i/-w/-F/-x/-v`, `-g` для include/exclude, `-C/-A/-B`. JSON-события разбираются в strict-режиме: требуется единственный финальный `summary`, согласованный по `matched_lines`; повреждённые события, невалидный UTF-8/JSON → структурированная ошибка rc 2 (частичный результат не публикуется).
- Fallback: `grep -rn -I -H -Z -E|-F`, разбор через NUL; smart-case — лексическая аппроксимация.
- Всегда исключаются `vendor`, `node_modules`, `bower_components`, `dist`, `build`, `.git`, `.venv`, `.venv-rivals`, `.rivals-src`, `references/rivals`; собственный spill `cli-results/**` исключается, кроме `--results`.
- Без `--include` скрытые элементы ниже явно заданного root не ищутся (сам скрытый root доступен).
- Выбор: `rg`, если есть в `PATH`; иначе `grep` с предупреждением в stderr; если нет ни одного — ошибка `neither_engine` (rc 2).
- Для некорректного UTF-8 в именах search может вернуть ошибку; невалидный текст может быть преобразован или пропущен backend.

## Режимы вывода

**Дерево (по умолчанию)** — карта результата: каталоги → файлы со счётчиками и лучшим BM25-скором; полные совпадения — в `matches_file`.

```json
{"_meta":{"patterns":1,"files":4,"dirs":3,"total":7,"rank":"bm25",
  "tree":{"total":7,"dirs":{
    "lib/Order":{"count":5,"files_total":2,"files":{
      "lib/Order/OrderService.php":{"count":3,"best_score":0.98},
      "lib/Order/OrderRepo.php":{"count":2,"best_score":0.82}}},
    "lib/User":{"count":1,"files_total":1,"files":{"lib/User/UserService.php":{"count":1}}}}},
  "matches_file":{"path":"…/matches-<uuid>.jsonl","bytes":664,"lines":7,"sha256":"…"},
  "hint":"7 hits / 4 files / 3 dirs. …"}}
```

- В каталоге остаются первые `max_files_per_dir` (10) файлов по убыванию лучшего score, затем по count и имени; остальные — в `overflow_file`, у каталога появляется `files_overflow`. Score — оценка одной строки, а не файла; дерево группирует по относительным путям и не является рекурсивной иерархией.
- `--flat` — плоский inline-список с лимитами `--max-per-file`/`--max-total`/`--truncate`; полный список после фильтров — в `matches_file`. `_meta`: `{patterns, files, shown, total, skipped, rank, matches_file, hint, [filter], [filter_truncated], [truncated], [scores]}`.
- `--count` — `{file, count}`, сортировка по `(-count, file)`, `_meta.mode="count"`; отдельный проход перечисления файлов, исчезнувший между проходами файл — ошибка, а не «ложный ноль». В count могут присутствовать файлы с нулевым счётчиком.
- `--files-with-matches` — уникальные файлы, `_meta.mode="files-with-matches"`.
- `--only-matching` — только совпавшие фрагменты (`-v -o` → пусто).
- `--strict-limits` — если результат усечён лимитами, бюджетом, overflow каталога или обрезкой строк, inline-строки не публикуются (`shown=0`, `truncated=true`), полный результат пишется в `matches_file`/`results_file`.
- `--filter` — `_meta.filter = {expr, matched, total}` (для `--only-matching` дополнительно `output_matched/output_total`); ранжирование отключается; контекстные строки удаляются даже при `--context`.
- Файлы результатов (`matches_file`, `overflow_file`, `results_file`) — `{path, bytes, lines, sha256}`, публикуются атомарно с правами 0600; конечная символьная ссылка заменяется, а не разыменовывается. Без `--output` каждый поиск получает уникальный `matches-<uuid>.jsonl` в каталоге дня. `--output FILE` **перезаписывает** файл — не дели путь между независимыми поисками.

Нет совпадений → `_meta` с `hint_empty` и rc 1. Ошибки аргументов/backend → `{error, hint}` в stdout и rc 2.

## BM25

- Документ — одно совпадение `{file, line, match}`; корпус — все совпадения прогона; запрос — токены `--pattern`. `K1 = 1.5`, `B = 0.75`.
- Токенизация: `word` — split по `\W+` + lowercase; `code` — дополнительно camelCase/snake_case. Токены короче 2 символов отбрасываются.
- Score округляется до 4 знаков, сортировка по убыванию; при ≤1 документе или пустом запросе score не выставляется.

## Как читать результат

- Сводка не доказывает, что совпадений больше нет: проверяй `shown`, `skipped`, `truncated` и полный `matches_file.path`; при сокращённых папках — `_meta.overflow_file.path`.
- Полный поиск загружается в память — сужай область для больших деревьев.
- `--since`/`--until` ограничивают UTC mtime файлов включительно, а не дату события внутри текста; это не снимок файловой системы.
- Коды: `0` — совпадения есть (даже если inline скрыт лимитами; после `-o` фрагменты могут быть пустыми), `1` — совпадений нет, `2` — ошибка аргументов/backend. Проверяй JSON и `_meta`, не только код.
- `--results` без root выбирает текущий каталог spill и может содержать чувствительные данные.
