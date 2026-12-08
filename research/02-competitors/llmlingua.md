# LLMLingua / LongLLMLingua — академическая компрессия промптов по perplexity

**Слой:** 2 (context/prompt). **Бумаги:** EMNLP 2023 ([LLMLingua](https://www.microsoft.com/en-us/research/blog/llmlingua-innovating-llm-efficiency-with-prompt-compression/)), [LongLLMLingua arXiv:2310.06839](https://arxiv.org/pdf/2310.06839v2), LLMLingua-2 arXiv:2403.12968.

## Технологии

1. **Budget controller**: маленькая LM (GPT2-small/LLaMA-7B) оценивает perplexity сегментов промпта (инструкция, примеры, вопрос) и распределяет бюджеты сжатия.
2. **Iterative token-level compression**: внутри сегмента токены удаляются по возрастанию perplexity (наименее информативные первыми), итеративно с учётом уже сжатого префикса.
3. **Distribution alignment**: файнтюн малой LM под стиль целевой LLM.
4. **LongLLMLingua** для длинного контекста: реверсивная релевантность `p(вопрос|документ)`, **contrastive perplexity** (сдвиг от условия на вопрос), бюджеты по релевантности, релевантные документы — в начало/конец («lost in the middle»), **subsequence recovery** сущностей в ответе (2009 → 209 → восстановление).

## Результаты (research)

| Метрика | Значение |
|---------|----------|
| Компрессия | до **20×** при потере **1.5 п.п.** качества (GSM8K/BBH) |
| NaturalQuestions | +21.4% качества при **~4× меньше** токенов (GPT-3.5) |
| Стоимость (LongLLMLingua) | −71.7% NQ, −90.5% LongBench, −94.0% LooGLE |
| Латентность | ускорение 1.4–3.8× при 2–10× компрессии |

## Плюсы

- Доказательная база: бенчмарки, peer-review, открытые реализации (`microsoft/LLMLingua`).
- Работает без доступа к внутренностям целевой модели (через API perplexity).
- Для нас — источник идей: **protected-токены** (не сжимать идентификаторы/числа), бюджеты по типам сегментов.

## Минусы

- Итеративная компрессия O(n²); на 32K+ токенах дорого.
- **Не проверено на structured prompts**: код, tool-use, function-call — токен-удаление может сломать синтаксис (важно для CLI-вывода!).
- Нужна вторая модель (хотя бы малая) — уходит от детерминизма.
- Question-aware → нужна рекомпрессия под каждый вопрос, ломает кэширование.
- Для «сырого» shell-вывода формат-фильтры (rtk/Token-Saver) в разы уместнее: структура известна, perplexity не нужна.

## Сравнение с multi-cli

Мы на противоположном конце спектра: **детерминированные правила вместо вероятностной компрессии**. Для CLI-вывода это правильно (формат известен). LLMLingua-идеи применимы к слою 2 (саммаризация истории) — но вне нашего scope.

**Что взять:** protected-токены (sha256, id, пути, номера строк — никогда не сжимать), «budget by segment» как концепт `tail_lines` по типам контента.

**Источники:** [Microsoft Research blog](https://www.microsoft.com/en-us/research/blog/llmlingua-innovating-llm-efficiency-with-prompt-compression/) · [LongLLMLingua](https://arxiv.org/pdf/2310.06839v2) · [разбор агендата](https://pantheon-org.github.io/agentic-context/references/jiang-llmlingua/)

## Кодовый разбор (декабрь 2026, исходники `microsoft/llmlingua`, Python)

Клон `.rivals-src/llmlingua`; разобран `llmlingua/prompt_compressor.py` (2 488 строк) и структура экспериментов.

- **`PromptCompressor`** — единственный класс: `compress_prompt()` (LLMLingua-1, GPT-2 small как оценщик перплексии токенов) и `compress_prompt_llmlingua2()` (LLMLingua-2, **RoBERTa-based alignment-модель** обучена на дистиллированных метках; data_collection в `experiments/llmlingua2/` — GPT4-компрессор для генерации эталонов + `label_word.py`).
- `compress_json()` — отдельный режим для JSON.
- Требует **HuggingFace Transformers + модель** — это и есть причина, по которой мы не берём ML-слой: тянет ~100М+ параметров, не детерминирован в том же смысле, что regex-пайплайн, и не zero-deps.
- Их оценки (60–80% на prose) переносимы на **документацию/веб**, но не на код — что подтверждают verbatim-guard tamp (92% блоков с путями) и rule-based выигрыш конкурентов в нашем классе.

**Что в multi-cli:** вывод research/02 сохраняется; дополнение — «гибридный» путь уже занят headroom (rule-based слои + опциональная модель); мы берём их **rule-based** фильтры, не модель.
