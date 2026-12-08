# Tamp и Squeez — прокси-компрессия и evidence extraction

Два инструмента, упоминаемых вместе в обзорах, но с разным подходом.

---

## Tamp — прокси вокруг запросов/ответов

**Слой:** 2 (context). **Репо:** [sliday/tamp](https://github.com/sliday/tamp).

### Технологии
- Прокси между агентом и моделью: сжимает и вход (system/tools/история/tool results), и, опционально, выход.
- Конфигурируемые стратегии по слоям, «компактный режим» для tool-результатов.

### Плюсы
- Одна точка врезки без правки агента (проксируешь endpoint).
- Покрывает и prefix (схемы тулз), и содержимое.

### Минусы
- Потенциально ломает prompt cache при изменении префикса (тот же риск, что описан для context editing у Anthropic).
- Evidence: только own whitepaper.

### Доказательства (first-party)
- **≈52.6% сжатия входа**, больше в сумме с прочими слоями (по обзору [computalis](https://www.computalis.cc/p/token-saving-tools-for-coding-agents)).

### Сравнение с multi-cli
Не конкурент напрямую (другой слой), но делит с нами «прокси-идею»: наш `multi-exec` — прокси-команда для shell; Tamp — прокси-команда для LLM API. Урок: **не трогать префикс без нужды** (cache invalidation).

---

## Squeez — evidence extraction из tool output (самое сильное доказательство в нише)

**Слой:** 4 (evidence extraction). **Бумага:** [arXiv:2604.04979](https://arxiv.org/abs/2604.04979).

### Технологии
- Не «урезать», а **извлечь релевантные к задаче куски** tool output: модель/классификатор определяет, какие строки/фрагменты несут нагрузку для текущей задачи, остальное отбрасывается.
- Оценка на 11 000 примерах: recall **0.86**, F1 **0.80**, сжатие **~92%**.

### Плюсы
- **Сильнейший research-evidence** во всей нише (peer-reviewed) — в обзоре прямо указано: «Squeez currently has the strongest research evidence».
- Подход «под задачу», а не «под формат команды»: удаляет шум, сохраняя то, что нужно *данному* шагу.

### Минусы
- Метрики — про **извлечение из вывода**, не про end-to-end стоимость/успех сессии (оговорка автора обзора).
- Потенциально требует вызова модели (латентность/стоимость/детерминизм).
- Практическая интеграция в CLI-обвязки слабо документирована.

### Доказательства (research)
- 0.86 recall / 0.80 F1 / −92% на 11K примеров ([computalis](https://www.computalis.cc/p/token-saving-tools-for-coding-agents)).

### Сравнение с multi-cli
- Наш `multi-search` с BM25-реранком — **уже evidence extraction в миниатюре**: из всех совпадений в контекст идут только top-N по релевантности, остальное — в `matches_file`. Это ближайший к Squeez принцип в текущем коде.
- Разница: Squeez фильтрует *вывод произвольных команд*, мы — только результаты поиска.

**Что взять:** принцип «релевантность задаче, а не формату» как цель для v2-процессоров: ранжировать/оставлять строки вывода по их связи с текущим паттерном/командой, а не только по формату.

---

**Источники:** [computalis comparison](https://www.computalis.cc/p/token-saving-tools-for-coding-agents) · [Squeez arXiv](https://arxiv.org/abs/2604.04979) · [Tamp GitHub](https://github.com/sliday/tamp)

## Кодовый разбор (декабрь 2026, исходники `sliday/tamp`, Node)

Клон `.rivals-src/tamp`; разобраны README (стадии) + `compress.js` (1070 строк).

**20 стадий (10 по умолчанию в `balanced`/L5):** `cmd-strip` (ANSI/спиннеры/шум проходящих прогонов npm/pnpm/pip/cargo/docker/prisma/terraform/git/pytest/jest/vitest/go/wget), `minify` (JSON), `toon` (columnar arrays), `strip-lines` (префиксы номеров строк), `whitespace`, `llmlingua` (нейро, только prose), `dedup` (дубли → refs), `diff` (повторные чтения → диффы), `read-diff` (**session-scoped unified diff для перечитываний файла** — поставляется через Anthropic/OpenAI/Kimi протоколы), `prune` (метаданные npm/lockfile). Opt-in: `strip-comments` (с директивами/CSS-hex/JS private fields), `textpress` (LLM через Ollama/OpenRouter), `foundation-models` (Apple on-device), `graph` (session dedup across requests, −99% на повторах), `br-cache` (Brotli >8KB, cross-turn rehydration), `disclosure` (3-tier summary >32KB + `<tamp-ref:v1:...>` on-demand), `bm25-trim` (query-aware ранжирование строк >64KB), `px-render` (плотный вывод → PNG), `stale-inputs`/`stale-images` (вытеснение старых ходов).

**`hasVerbatimCriticalContent` — verbatim-guard:** нейросжатие пропускает блоки с путями/URL/JSON-разделителями/hex/semver. Их же честный вывод: **guard срабатывает на 92% текстовых блоков → вклад LLM-сжатия для код-агентов минимален** — независимое подтверждение, что rule-based (наш класс) выигрывает.

**Урок prompt-cache:** `stale-inputs/stale-images` **инвалидируют prompt cache** → opt-in + батчинг эпохами (`TAMP_STALE_BATCH_SIZE`) + мониторинг `cacheHitRate` в `tamp status`. → Для нас: view должен быть байт-детерминирован (уже в DoD), а любые «переписывания истории» — только opt-in.

**Прочее:** proxy на localhost:7778 с auto-detect API-формата; «error results skipped»; TEXTPRESS-промпт («Keep ALL names, versions, paths, function signatures, numbers»); `disclosure`-референсы = наш `--expand`.

**Что взяли в plan:** `read-diff`-паттерн → перечитывание после правки в dedup (06.1, P2), verbatim-guard как аргумент rule-based в README (06.7), cacheHitRate-идея для метрик (01.3).
