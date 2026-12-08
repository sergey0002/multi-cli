# Этап 3 — Плагины поиска и чтения файлов

**Почему:** grep/rg — 10–15% шагов, sed/head/tail/cat — 10–14% (nilenso/TraceLab). Вместе — половина «чтения мира» агентом. Плюс закрытие СВЕХ-паттернов SWE-agent (cap + omitted-метки).

## 3.1. Плагин `search/` (grep, rg, find, ls, tree)

| Приём | Реализация | Источник |
|-------|------------|----------|
| **Counts-first** | если совпадений > `max_inline` (дефолт 30): view = `file:count` список (group-by-file), не строки | SWE-agent: «список файлов, контекст сбивал модель» |
| **Cap + требование сузить** | превышение `max_total` → `--strict-limits` (или hint в обычном режиме): «847 > 200 — сузьте --include/--pattern» | SWE-agent cap 50 (+2.3 п.п. resolve) |
| **Длинные строки** | `truncate_line` уже есть в конфиге — применять и к view поиска | Token-Saver «long lines cut» |
| **Логика «только файлы»** | первый шаг агента: view = `rg -l`-эквивалент (пути), строки — по повторному запросу | research/01 §B.2 |
| **Наш BM25/дерево не дублировать** | `multi-search` уже даёт дерево+реранк — плагин обрабатывает **raw** `grep`/`rg`, вызванные напрямую через multi-exec | уникальность multi-cli |

View-формат: `tree` (файлы + counts) или `lines` (grouped by file). Хинт: «для контекста: --context N; сузить: -w/F, --type».

**Дерево с ранжированием по папкам (решение обсуждения) — эталон презентации для ВСЕХ списочных view:**
```
[view by search/rg | based_on sha256:… | filter: "|error" | shown 42 of 5400]
multi_cli/                 34 matches        ← папка ВСЕГДА: сколько найдено
  exec.py                  12  ← первые X файлов, самые релевантные (BM25)
  search.py                 9
  … +7 files → cli-results/…/rg1.matches    ← ссылка на полный список
docs/                       8 matches
  setup.md                  4
  … +2 files → …
```
- Правила: папка не выпадает никогда (даже с одним файлом); внутри — топ-X по релевантности (X=`max_files_per_dir`, уже в конфиге); хвост — «… +N files» + путь; рекурсивно по дереву; сортировка детерминирована.
- **Переиспользуем этот же `tree`/`group`-формат** для других выводов: авто-группировка логов установки (`progress · warnings · errors` со счётчиками), логи запросов (dedup ×N), списки пакетов — см. [formats §2](formats.md).

## 3.2. Плагин `read/` (cat, head, tail, sed -n, nl, bat)

| Приём | Реализация | Источник |
|-------|------------|----------|
| **Окно + line numbers** | view = окно строк (дефолт 100 — оптимум SWE-agent: 30→14.3%, **100→18%**, full→12.7%) | SWE-agent viewer |
| **Omitted-метки** | маркер вида `lines 41–80 of 412 · omitted 40 above / 332 below` (в view и в `processing`) | SWE-agent: полный путь, total, omitted |
| **head+tail для длинных** | `cat` > `preview.min_lines` → head+tail, «полный: --expand / read с offset» | trimhook/Claude Code |
| **Чтение бинарных/больших** | > `max_output` → только метаданные + путь (уже есть) + hint «grep по файлу» | — |

## 3.3. Взаимодействие с `--read`

Наш `--read "id=X :: path +off lim"` — уже окно. Плагин добавляет **полную omitted-информацию** в row и хинт «next window: +81 100» (как OpenCode read: «tells the model which offset to use next»).

## 3.4. Форматы

Пример view search (grouped):
```
[view by search/rg | based_on sha256:… | original: ../rg1.stdout]
23 matches in 6 files (max_total=50, shown grouped)
multi_cli/exec.py:6
multi_cli/search.py:4
…
Full: matches via --expand rg1 | Narrow: --include '*.py' -w <term>
```

## Приёмка

- [ ] Ratchet: grep с 500 совпадений → view ≤ `max_inline` строк, «Narrow»-хинт присутствует.
- [ ] `--strict-limits`: усечённый список НЕ в инлайне, `matches_file`/`--expand` дают полный.
- [ ] `cat` 500-строчного файла → окно 100 + omitted-метки + `next offset` в хинте.
- [ ] `sed -n '41,80p'` → view с маркером `of 412`, «read earlier»-повтор → (этап 6) dedup.
- [ ] Бинарный файл → metadata-only, без мусора в view.
