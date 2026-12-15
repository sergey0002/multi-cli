# Ранги токенизатора (cl100k_base)

`cl100k_base.tiktoken` — таблица рангов BPE для кодирования `cl100k_base`
(GPT-4 / GPT-4o / GPT-3.5-turbo). Используется только при установленном extra
основная зависимость `tiktoken>=0.7` (extra `multi-cli[tokens]` оставлен для
совместимости); без него работает эвристика `bytes // 4`.

Загрузка, кэш и fallback — `multi_cli/tokens.py` (`count`, `source`, `error`,
`truncate`): SHA256 проверяется при загрузке, при любой ошибке — warning и
эвристика. Переопределение словаря — env `MULTI_CLI_TOKENIZER` (путь к файлу
ранг или `heuristic`).

| Параметр | Значение |
|---|---|
| Формат | `base64(байты токена) <пробел> ранг`, одна пара на строку (формат tiktoken) |
| Рангов | 100 256 |
| Размер | 1 681 125 Б |
| SHA256 | `085dcea7fc301966830f245cb17c9702c63e7aa9d9409563578d567670ba869e` |
| Источник | npm `js-tiktoken@1.0.21`, `dist/ranks/cl100k_base.cjs` (поле `bpe_ranks`) |

## Проверка

```python
import base64, hashlib
from pathlib import Path
import tiktoken

path = Path("multi_cli/tokens/cl100k_base.tiktoken")
assert hashlib.sha256(path.read_bytes()).hexdigest() == (
    "085dcea7fc301966830f245cb17c9702c63e7aa9d9409563578d567670ba869e"
)
ranks = {}
for line in path.read_bytes().splitlines():
    if line.strip():
        tok, rank = line.split()
        ranks[base64.b64decode(tok)] = int(rank)

enc = tiktoken.Encoding(
    name="cl100k_base",
    pat_str=r"""(?i:'s|'t|'re|'ve|'m|'ll|'d)|[^\r\n\p{L}\p{N}]?\p{L}+|\p{N}{1,3}| ?[^\s\p{L}\p{N}]+[\r\n]*|\s*[\r\n]+|\s+(?!\S)|\s+""",
    mergeable_ranks=ranks,
    special_tokens={"<|endoftext|>": 100257},
)
assert enc.encode("hello world") == [15339, 1917]   # контрольная точка cl100k
```

## Почему не `tokenizers` (HuggingFace)

Конвертер рангов в `tokenizers`/`transformers` не воспроизводит мерджи tiktoken:
на Python-коде даёт 24 токена вместо 19 (расхождение 26%). Поэтому для точного
счёта используется `tiktoken` с локальными рангами — без сети и без `transformers`.

## Лицензия

Ранги получены из открытых данных OpenAI (`cl100k_base`) через пакет `js-tiktoken`
(MIT). Сам файл — данные словаря, не код; при использовании учитывайте условия
OpenAI на модели, для которых он предназначен.
