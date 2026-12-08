# Paritok — production-шлюз: schema filtering + ML-компрессор + history summarization

**Слой:** 2 (context). **Бумага:** [arXiv:2609.22114](https://arxiv.org/pdf/2609.22114) — «An Empirical Cost Attribution of Context-Compression Gateways in Multi-Turn Coding Agents».

## Технологии

Три независимых «рычага» на прокси между Claude Code/Codex и моделями:

1. **Tool-schema filtering** — выброска неиспользуемых определений тулз из каждого турна (фиксированная экономия, линейная по N);
2. **Content compression** — каждое чтение файла/tool result сжимается **4B кодовой моделью** (LoRA-адаптер поверх Qwen3-4B, «Paritok-4B») до **~26% размера**, помечается `[REF:id]`;
3. **History summarization** — саммаризация устаревшей истории при заполнении окна.

Важные находки из A/B:

- Schema filtering: **−21K…−57K токенов/турн** — единственный «однозначно положительный» рычаг;
- Content compression: **~2%/турн** от cache-priced префикса, но накопительно **≈3 350·N²** токенов (сжатое копируется в истории на каждом следующем турне) — обгоняет schema filtering примерно к 6-му турну;
- Компрессор на SWE-bench Lite: **86.5% solve-rate** при сжатии до 25.7% (сравнимо с gpt-4.1-mini-компрессором 85.6% при 50.2%, но вдвое дешевле);
- Фильтрация схем **не должна трогать core-тулзы** (shell/exec/apply_patch): вырезка их из top-k парализует агента — он перестаёт запускать команды.

## Плюсы

- Качайшая количественная модель «откуда берётся экономия»: разделение фиксированной (schema) и квадратичной (content) составляющих.
- Оценка качества через solve-rate, а не через % сжатия.
- Честный негативный результат: контент-сжатие в турн-выравненном сравнении мало заметно, потому что префикс — это в основном нечитаемая история+схемы.

## Минусы

- Нужен свой inference для 4B-модели (GPU/сервер) — тяжёлый стек для CLI-обвязки.
- Изменение контента ломает prompt cache (та же болезнь всех lossy-подходов).
- Схемы/данные — про gateway, не про per-command фильтры.

## Доказательства (research)

См. цифры выше; плюс независимый вывод-контекст: [Token Reduction Is Not Cost Reduction](https://arxiv.org/html/2607.12161) — доступные к сокращению компоненты ≈6% стоимости, потолок ≈5%.

## Сравнение с multi-cli

| | Paritok | multi-cli |
|---|---------|-----------|
| Точка | LLM-прокси (всё сообщение) | shell-обёртка (вывод команд) |
| Технология | 4B ML-модель | детерминизм |
| Фокус-вывод | исторические чтения | свежий вывод команд |

**Что взять:** методологию **турн-выравненных A/B и cost attribution** для замера нашего влияния; идею `[REF:id]`-пометок; осторожность «не вырезать core».

**Источники:** [arXiv 2609.22114](https://arxiv.org/pdf/2609.22114) · [arXiv 2607.12161](https://arxiv.org/html/2607.12161)

## Кодовый разбор (декабрь 2026, PyPI `paritok` 1.3.16)

Установлен в `.venv-rivals`; разобраны `paritok/{pipelines,strategies,storage,tool_topk}` (CLI `paritok = paritok.cli:main`).

**Пайплайн сжатия** (`pipelines/compress.py`) — 6 шагов до/после модели: (1) **`[REF:id]` already-compressed check** — не сжимать дважды; (2) token-threshold gating min/max; (3) **SHA256 cache dedup**; (4) вызов Ollama-модели; (5) **`refusal_threshold` / effectiveness check** — неэффективное сжатие откатывается (независимо изобретённый ratio-gate); (6) **shadow storage** — оригинал всегда рядом, `[REF]` ведёт к нему. Плюс `_intent_budget`/`_truncate_intent` — бюджет под query в системном промпте (pathologically large query → HTTP 400 → честный fallback без сжатия).

**Стратегии:** `chunking.py` — структурные границы по верхнеуровневым `class/def` (tolerant к cat -n префиксам), `CHUNK_SIZE=3000` токенов (обученческая гранулярность → нет структурных галлюцинаций); `tagger.py` — **rule-based** классификатор `kind` (file_read/log_output/file_operation/…) + `level` L0-L3 **до** модели (модель не угадывает сама); `PROTECTED_KINDS` (`system_prompt`, `user_turn_*`) **никогда** не сжимаются; content-based reclassify (`cat -n` → file_read); `local_model.py` (bge-small ONNX 33M) и `gpu_server.py` — ML-слой.

**`tool_topk.py`** — frozen top-8 tool-селекция на сессию (KV-cache friendly, детерминизм против MCP-джиттера), adaptive drop/stub, **recovery**: агент жалуется «нет инструмента» → `looks_like_missing_tool_help()` → recall нужных MCP-тулов обратно в промпт (замер: 3/3 сигнала, 5/5 recall). Coding-head whitelist + `_CODE_HINT` regex.

**`storage.ShadowStorage`**: `store/retrieve/has`, `cache_compressed`, `path↔shadow` маппинги, `pin_source` — теневое хранилище оригиналов.

**Что взяли в plan:** `[REF]`-reuse view без пересчёта (06.1), sha256-dedup (06.1), refusal/ratio-gate как подтверждение (01), «kind/level до обработки» → content-based generic (01).
