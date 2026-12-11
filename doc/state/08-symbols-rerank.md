# 08. Символы файла и BM25-реранкер

Домен: `multi_cli/symbols.py` (оглавление символов, `--symbols` и
`--read ... signatures`; реализация — `multi_cli/tools/scan.py`) и
`multi_cli/rerank.py` (тонкая обёртка над `multi_cli/tools/rank.py` — BM25 для
`multi-search --flat`).

## 1. Символы (`symbols.py`)

### 1.1 Назначение

Детерминированное оглавление символов через regex — **без** tree-sitter/LSP
(вне scope). Поддерживаются сигнатуры: `def`, `class`, `fn`, `function`, `const`,
`method` (`PATTERNS`, `multi_cli/tools/scan.py:91`):

| kind | regex (начало строки) |
|------|-----------------------|
| `def` | `^\s*(?:async\s+)?def\s+(\w+)` |
| `class` | `^\s*class\s+(\w+)` |
| `fn` | `^\s*(?:pub\s+)?(?:async\s+)?fn\s+(\w+)` |
| `function` | `^\s*(?:export\s+)?function\s+(\w+)` |
| `const` | `^\s*(?:export\s+)?const\s+(\w+)\s*[=:]` |
| `method` | `^\s{2,}(?:(?:public|private|protected)\s+)?(?:async\s+)?(\w+)\s*\([^)]*\)\s*(?:->[^{]+)?\{` |

`MAX_ROWS = 5000` (`multi_cli/tools/scan.py:102`).

### 1.2 `scan(path)` (`symbols.py:24`; реализация — `multi_cli/tools/scan.py:105`)

Читает файл (UTF-8, `errors="replace"`); при ошибке чтения → `(None, {})`.
Иначе `scan_text`.

### 1.3 `scan_text(path, text, offset=1, limit=None)` (`symbols.py:12`; реализация — `multi_cli/tools/scan.py:105`)

- Универсальные переводы строк (`\r\n`,`\r` → `\n`).
- `offset` — 1-based **порядковый номер символа** (счётчик найденных сигнатур),
  а не номер строки; возвращается не более `min(MAX_ROWS, limit)` символов от
  этого номера. `multi-exec --read "... signatures"` передаёт сюда `offset`
  окна чтения (`exec.py:678`), поэтому это же значение трактуется как номер
  символа.
- `meta`: `{total, shown, truncated, file, hint}`, где `total` — все найденные
  символы, `truncated` — `total > shown`, `hint` — подсказка на контекст
  (`--read FILE +<line> 40`).

### 1.4 Использование

- `multi-exec --symbols FILE` → `_symbols_cmd` (`exec.py:933`): строки JSON +
  `_meta`; `fail` при нечитаемом файле.
- `multi-exec --read "id=X :: path signatures"` → `_run_read_locked`
  (`exec.py:678`): `lim = min(lim, MAX_ROWS)`, `rows+meta`, текст = строки
  `"<line>: <kind> <name>"`, row с `symbols:meta`, `eof`.
- Модуль также исполним: `python -m multi_cli.symbols FILE` (`main`,
  `symbols.py:34`).

## 2. BM25-реранкер (`tools/rank.py`; `rerank.py` — реэкспорт)

### 2.1 Модель

- Документ — одно совпадение `{file, line, match}`.
- Корпус — все совпадения за прогон (stateless).
- Запрос — токены паттернов `--pattern`.
- Формула: BM25, `K1=1.5`, `B=0.75` (`multi_cli/tools/rank.py:9-10`).

### 2.2 Токенизация (`tokenize`, `multi_cli/tools/rank.py:18`)

- `word` (по умолчанию): split по `\W+`, lowercase, токены длиной ≥ 2.
- `code`: split по `\W+`, затем camel/snake-границы (`_CAMEL_SPLIT`), lowercase.
- Возвращаются только токены длиной ≥ 2.

### 2.3 `bm25_rank(matches, patterns, tokenizer="word")` (`multi_cli/tools/rank.py:44`)

- Если `≤1` документа или нет паттернов/запрос-токенов — возвращает вход без
  `score`.
- `idf(t) = log((N - n_t + 0.5)/(n_t + 0.5) + 1)`.
- Для каждого документа `score = Σ idf(qt) * f*(K1+1)/(f + K1*(1-B + B*dl/avgdl))`.
- Добавляет `score` (округление до 4 знаков) и сортирует по убыванию.
- Не мутирует вход (копирует каждый match).

### 2.4 `score_stats(ranked)` (`multi_cli/tools/rank.py:98`)

`{min, mean, max}` по присутствующим `score` (mean округлён до 4 знаков) или
`None`, если score нет. Используется `multi-search --top-score` в `_meta.scores`.

### 2.5 Где применяется

- `search._main`: `rank_mode = "none" if filter else --rank`; при `bm25` —
  `rerank.bm25_rank(matches, patterns, tokenizer)` (`search.py:1154-1156`).
- Дерево использует `best_score` файла для сортировки (`_build_tree`).

## Как проверить по коду

```bash
PYTHONPATH=$PWD python3 - <<'PY'
from multi_cli import symbols, rerank
rows,meta=symbols.scan('multi_cli/cli.py'); print(len(rows), meta['total'])
ms=[{'file':'a','line':1,'match':'def get_order'},{'file':'b','line':2,'match':'x = 1'}]
print([m.get('score') for m in rerank.bm25_rank(ms,['order'])])
print(rerank.tokenize('getOrderValue','code'))
PY
bash ./multi-exec.sh --symbols multi_cli/rerank.py | head -3
grep -n "PATTERNS\|MAX_ROWS\|def scan_text" multi_cli/tools/scan.py
grep -n "K1\|B =\|def tokenize\|def bm25_rank\|def score_stats" multi_cli/tools/rank.py
```