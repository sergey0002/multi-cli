# 04. `multi-search` — пакетный поиск с деревом и BM25

Модуль: `multi_cli/search.py` (точка входа `main` — `search.py:1230`,
`main_entry` — `search.py:1260`). USAGE — `search.py:28`.

`multi-search` ищет несколько паттернов одним проходом `rg` (или `grep -rn`
fallback), строит дерево «каталог → файлы» со счётчиками и сохраняет полные
совпадения в файл. `--flat` даёт плоский inline-список, ранжированный BM25.

## 1. Флаги (`search.py:720-752`)

| Флаг | Тип | Назначение |
|------|-----|-----------|
| `--root DIR` | str | корень поиска |
| `--pattern STR` | str, multi | regex/ERE; повторяемый |
| `--include GLOB` | str, multi | включаемые файлы |
| `--exclude GLOB` | str, multi | исключаемые файлы/каталоги |
| `--max-per-file N` | int (5) | лимит совпадений на файл (flat) |
| `--max-total N` | int (100) | общий лимит (flat) |
| `--context N` | int (0) | контекст вокруг совпадения |
| `--after-context N` / `--before-context N` | int | контекст после/до |
| `--truncate N` | int (300) | cap длины текста совпадения (символы) |
| `--rank bm25\|none` | str (bm25) | ранжирование |
| `--tokenizer word\|code` | str (word) | токенизация BM25 |
| `--top-score` | flag | добавить `_meta.scores` |
| `--flat` | flag | плоский список вместо дерева |
| `--strict-limits` | flag | при усечении — полный результат в файл, inline пуст |
| `--output FILE` | str | путь файла деталей |
| `--json` | flag | зарезервирован (в разборе не используется отдельно) |
| `--results` | flag | искать по spill-файлам прошлых прогонов |
| `--filter "\|a\|b"` | str | строгий OR-фильтр строк |
| `--since`/`--until` | str | фильтр по mtime `YYYY-MM-DD` |
| `--ignore-case`, `--word-regexp`, `--fixed-strings`, `--whole-line` | flag | grep-семантика |
| `--only-matching`, `--count`, `--files-with-matches`, `--invert-match` | flag | grep-семантика |
| `--recursive` | flag | `-r` (корень = cwd/каталог) |

`DEFAULT_MAX_PER_FILE=5`, `DEFAULT_MAX_TOTAL=100`, `DEFAULT_TRUNCATE=300`
(`search.py:47-49`).

## 2. grep-совместимость (`_grep_compat`, `search.py:66`)

Перевод grep-argv в спеку до `parse_argv`:

- Короткие флаги со значением: `-e`→`--pattern`, `-A`→`--after-context`,
  `-B`→`--before-context`, `-C`→`--context` (`_SHORT_VALUE`).
- Короткие булевы: `-i -w -F -x -o -c -l -v -r -R`; `-n` и `-H` — no-op
  (`_SHORT_FLAG`).
- Длинные: `--regexp`→`--pattern` (`_LONG_MAP`).
- Поддержаны кластеры (`-iw`), приклеенные значения (`-A2`, `-efoo`),
  `--flag=value`, `--` (конец опций), `-h/--help`.
- Неизвестный короткий флаг → `ValueError` (rc 2).

## 3. Backend-ы

### 3.1 ripgrep (`_rg_run`, `search.py:277`)

- Запуск `rg -n --json --no-heading -S`, плюс `-i/-w/-F/-x/-v`, `-g` для
  include/exclude, `-C/-A/-B`, `--no-ignore-vcs`.
- `EXCLUDE_GLOBS` (`search.py:134`) всегда исключают `vendor`, `node_modules`,
  `bower_components`, `dist`, `build`, `.git`, `.venv`, `.venv-rivals`,
  `.rivals-src`, `references/rivals`. Собственный spill `cli-results/**` исключается, кроме `--results`.
- Парсинг JSON-событий (`match`/`context`); `ctx_before/ctx_after` прикрепляются к
  совпадению (`_attach_context`).
- Strict-режим (`strict_events=True`, используется CLI): обязателен единственный
  финальный `summary`, согласованный по `matched_lines`; иначе
  `SearchBackendError` (rc 2). Невалидный UTF-8/JSON — ошибка.
- `submatches` собираются только для `--only-matching` (без `-v/-c/-l`).

### 3.2 grep fallback (`_grep_run`, `search.py:422`)

- `grep -rn -I -H -Z -E|-F`; несколько `-e` OR-ятся.
- Smart-case: `-i`, если `icase` или все паттерны в нижнем регистре
  (лексическая аппроксимация, не полная семантика rg).
- Разбор через NUL (`filename NUL line:sep:text`), устойчив к переводам строк и
  двоеточиям в именах. Strict-режим отклоняет повреждённые записи.
- Скрытые файлы/каталоги и системные исключения фильтруются
  (`_fallback_hidden_args`, `_fallback_visible`, `_fallback_system_visible`,
  `_fallback_user_dir_visible`).
- `_count_files` (`search.py:514`) перечисляет файлы для `--count` (rg `--files
  --null` или `grep -c`).

### 3.3 Выбор backend-а

`use_rg = _find_rg()` (`shutil.which("rg")`). Если rg нет, но есть grep —
используется fallback с предупреждением в stderr; если нет ни одного — fail
`neither_engine` (`search.py:928-933`).

## 4. Позиционные аргументы и пути (`search.py:789-845`)

- С `-r` и явными `-e/--pattern` позиционные — это пути (даже несуществующие),
  чтобы опечатка не расширяла поиск.
- Без `--root` и при `len(pos)>=2` с существующими `pos[1:]` — `pos[0]` это
  паттерн, остальное — пути.
- Иначе позиционные добавляются к паттернам.
- Одиночный путь-файл → `root=dirname`, `explicit_files=[abs]`.
- Несколько путей допускаются, только если это файлы в одном каталоге; иначе fail.
- `explicit_files` нельзя комбинировать с `--include/--exclude/--results`
  (`search.py:835-840`); исключённые системные/спил-пути отклоняются.
- `-r` без корня → корень = cwd.

## 5. `--results` (`search.py:851-856`)

- Корень по умолчанию — корень spill (`store._root()`).
- Include по умолчанию: `*.stdout *.stderr *.view *.errors *.groups`.
- Поиск ведётся по сохранённым каналам прошлых прогонов.

## 6. Валидация и даты

- `max_output`, `max_files_per_dir` проверяются до запуска backend-а
  (`search.py:858-865`).
- Обязательны `--root` и `--pattern`; корень должен существовать; `root=="."` без
  `--include` запрещён (защита от сканирования всего репозитория).
- `--rank` ∈ `{bm25,none}`, `--tokenizer` ∈ `{word,code}`.
- `--since/--until`: формат `YYYY-MM-DD`, `since` не позже `until`; календарные
  даты включительны, интерпретируются в UTC (`search.py:771-782`, `949-959`).
  Файл с недоступным mtime → `SearchBackendError`.

## 7. Фильтр (`--filter`, `search.py:960-975`)

- `"|a|b"` → слова `[a,b]`; совпадение оставляется, если содержит любое слово.
- Контекстные строки удаляются (они не обязаны удовлетворять фильтру).
- В `_meta.filter`: `{expr, matched, total}`.
- Для `--only-matching` дополнительно `output_matched/output_total`.
- При активном фильтре ранжирование принудительно `none` (`search.py:1104`).

## 8. Режимы вывода

### 8.1 `--count` (без `--files-with-matches`) (`search.py:977-1018`)

- Отдельный проход перечисления файлов; файл, исчезнувший между проходом
  совпадений и перечислением, — ошибка (не «ложный ноль»).
- `rows=[{file,count}]`, сортировка по `(-count,file)`; `_meta.mode="count"`.
- При `--strict-limits` и усечении бюджета — полная сводка в `results_file`.
- rc: `0` при `total>0`, иначе `1`.

### 8.2 `--files-with-matches` (`search.py:1038-1059`)

- Уникальные файлы, `_meta.mode="files-with-matches"`; rc `0` при наличии
  совпадений (даже если бюджет скрыл все строки).

### 8.3 `--only-matching` (`search.py:1061-1102`)

- `-v -o` → пусто; rg — из `_submatches`; grep — повторный проход с `-o`.
- С фильтром пересчитываются `output_matched/output_total`.

### 8.4 `--flat` (`search.py:1143-1181`)

- Плоский список, `_apply_limits` (per-file + total + truncate), бюджет JSONL.
- `_meta`: `patterns, files, shown, total, skipped, rank, matches_file, hint`;
  `truncated` при усечении бюджета/фильтра; `scores` при `--top-score`.
- rc `0` (совпадения есть; полный список в `matches_file`).

### 8.5 Дерево (по умолчанию) (`search.py:1183-1227`)

- `_build_tree` (`search.py:625`): агрегирует `dir → file → {count,best_score}`;
  файлы в каталоге сортируются по `(нет score, -score, -count, имя)`; первые
  `max_files_per_dir` попадают в дерево, остальные — в `overflow_file`.
- `_meta`: `patterns, files, dirs, total, rank, tree, matches_file`;
  `overflow_file` + hint при переполнении.
- Полные совпадения (с score при bm25) — в `matches_file`.

### 8.6 `--strict-limits` (`search.py:1113-1141`)

- Если результат усечён (лимиты, бюджет, overflow каталога, обрезанные строки) —
  inline-строки не публикуются, полный результат пишется в `matches_file`;
  `_meta.truncated=true`, `shown=0`, `skipped`.

## 9. BM25 и файлы результатов

- Ранжирование: `rerank.bm25_rank` (см. [08-symbols-rerank.md](08-symbols-rerank.md)).
- `_write_matches_to_file` (`search.py:695`) пишет JSON-Lines атомарно
  (`store._atomic_write`), не следует symlink; возвращает
  `{path,bytes,lines,sha256}`.
- `_default_output` (`search.py:1237`) при отсутствии `--output` генерирует
  уникальный файл `matches-<uuid>.jsonl` / `overflow-<uuid>.jsonl` в каталоге дня.

## 10. Ошибки и подсказки

- Ошибки аргументов/backend → `cli.fail(..., tool="search")` (rc 2).
- Нет совпадений → `errlog.log("search","no_matches",...)` и `_meta` с
  `hint_empty`, rc 1.
- Подсказки — секция `search` в `hints.json`.

## 11. Коды возврата

- `0` — совпадения есть (даже если inline-строки скрыты).
- `1` — совпадений нет.
- `2` — ошибка аргументов, backend-а или отсутствие rg/grep.

## Как проверить по коду

```bash
bash ./multi-search.sh --root multi_cli --include '*.py' --pattern 'timeout' | tail -1
bash ./multi-search.sh -r -e 'def main' multi_cli/cli.py | tail -1
bash ./multi-search.sh --root multi_cli --include '*.py' --pattern 'def ' --count | tail -1
bash ./multi-search.sh --root multi_cli --include '*.py' --pattern 'def ' --flat --top-score | tail -1
bash ./multi-search.sh --results 'error' --include '*.errors' 2>/dev/null | tail -1

grep -n "def _grep_compat\|def _rg_run\|def _grep_run\|def _build_tree\|def _apply_limits\|def _main" multi_cli/search.py
```