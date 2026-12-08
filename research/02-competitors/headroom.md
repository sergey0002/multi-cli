# Headroom — библиотека/прокси типизированного сжатия контекста

**Слой:** 2 (context). **Репо:** [headroomlabs-ai/headroom](https://github.com/headroomlabs-ai/headroom) (в обзорах также [chopratejas/headroom](https://github.com/chopratejas/headroom)). **PyPI/npm:** `headroom`.

## Технологии

- Три способа применения: **Python-библиотека** (`from headroom import compress`), **прокси**, **MCP-сервер**.
- **Типизированное сжатие**: отдельные роутеры для code / JSON / prose / tool-outputs / RAG-чанков / истории диалога.
- **ML-компрессор** (ONNX, ~261MB) + эвристики; **обратимые референсы** — усечённый блок помечается, оригинальный контент можно вернуть.
- Не трогает user-сообщения по умолчанию; считает `tokens_saved` / `compression_ratio`.
- Локально: промпты/файлы никуда не отправляются на сжатие.

## Плюсы

- Покрывает слои, которые CLI-фильтры не трогают: RAG-чанки, история, JSON-ответы API.
- Обратимость (как у sqz) — агент может восстановить оригинал.
- Скорость: 0.21 ms p50 на 10K-токенном JSON — не добавляет латентности.
- Библиотека + прокси + MCP — гибкая точка врезки.

## Минусы

- **Средняя экономия на coding-агент сценариях скромная (21–57%)**; 90%+ даёт только на повторяющемся JSON/логах; на прозе почти нет (честно заявлено).
- Тяжёлый ML-компонент (261MB) vs полностью детерминированные конкуренты.
- Evidence: в основном first-party; обзоры отмечают workload-зависимость.
- Слой 2 не заменяет CLI-процессоры: не понимает `git status`/`pytest` семантически.

## Доказательства (first-party)

| Сценарий | До | После | Saved |
|----------|----|-------|-------|
| Code search (100 результатов) | 17 199 | 13 597 | 21% |
| SRE incident debugging | 55 957 | 24 340 | **57%** |
| Codebase exploration | 58 801 | 33 895 | 42% |
| GitHub issue triage | 46 067 | 32 429 | 30% |
| Повторяющиеся JSON-массивы/логи | — | — | **90%+** |

## Сравнение с multi-cli

Headroom атакует *содержимое контекста целиком* (слой 2), multi-cli — *вывод команд* (слой 1) + поиск (слой 4). Они **комплементарны**: в обзорах прямо рекомендуют стакать rtk (CLI) + Code Context Engine (reads) + Headroom (context).

**Что взять:** учёт типов контента при сжатии (JSON ≠ prose ≠ code), метрику `tokens_saved` в ответе, обратимые референсы.

**Источники:** [GitHub headroom](https://github.com/headroomlabs-ai/headroom) · [computalis](https://www.computalis.cc/p/token-saving-tools-for-coding-agents)

## Кодовый разбор (декабрь 2026, исходники `headroomlabs-ai/headroom`, Rust workspace + pyo3)

Клон `.rivals-src/headroom` (бывший `computalis/headroom` → org **headroomlabs-ai**; PyPI `headroom` — чужой пакет; сборка через cargo/maturin). Разобраны `crates/headroom-core/src`.

**Архитектура:** `CacheAligner → ContentRouter → {SmartCrusher (JSON) | CodeCompressor (AST) | Kompress-v2 (text, HF)}` + **CCR** (оригиналы локально, retrieval-инструмент `headroom_retrieve`).

**Transforms** (`transforms/`): `log_compressor`, `diff_compressor`, `search_compressor`, `smart_crusher/` (анализатор, anchors, classifier, error_keywords, field_detect, outliers, planning, statistics — статистическое сжатие JSON с **byte-equal parity-фикстурами Python↔Rust**), `text_crusher`, `tag_protector`, `adaptive_sizer`, `unidiff_detector`, `content_detector`, `recommendations`.

**Log/build-компрессор** (pytest/npm/cargo/jest/make) — 6-шаговый пайплайн: детект формата → классификация строк (level + stack-trace + summary membership) → **скоринг** (level base + boost'ы) → **адаптивный бюджет** `adaptive_sizer::compute_optimal_k` (bigram-coverage knee/Kneedle + simhash-уникальность + diversity-ratio `keep=0.3+0.7·diversity`) → выборка категорий (errors first/last/top, fails, warnings dedup, stacks, summaries) + контекстное окно → CCR-сохранение при ratio<0.5. Их задокументированные фиксы: **traceback state machine** (blank не обрывает chained exceptions; JS — по строке без `at `), **консервативный дедуп** (нормализовать только trailing region после `:`/`=`, prefix сохранять), громкие ошибки хранилища.

**`tag_protector`** — однопроходный tag-stack walker: XML-маркеры воркфлоу (`<system-reminder>`, `<tool_call>` и т.п.) заменяются на opaque-плейсхолдеры перед ML-компрессором и восстанавливаются после — **иначе структура ломается**; HTML5-теги не защищаются.

**`compression_policy.rs`** — единый policy-struct per auth-mode (`Payg/OAuth/Subscription`): все пороги в одном месте, pure `for_mode()` под property-тестами; поля: `live_zone_only`, `cache_aligner_enabled`, `volatile_token_threshold` — **стабильность KV-cache prefix** (CacheAligner не мутирует закэшированный префикс).

**Интеграции:** `headroom wrap claude`, proxy, `doctor` (health-check), dashboard, `learn`; в README — независимое сравнение: на 500 реальных результатах headroom 18.1% vs trimhook 24.6%, ~840 мс/результат на CPU.

**Что взяли в plan:** scoring+adaptive budget+context window и traceback state machine (04), детерминизм view как DoD (01), единый policy-struct = `load_settings` (01), parity-фикстуры как приём тестирования (01 ratchet).
