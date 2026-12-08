# Gemini CLI — пороги обрезки и distillation-саммаризация

**Слой:** харнесс. **Репо:** [google-gemini/gemini-cli](https://github.com/google-gemini/gemini-cli).

## Технологии

- **Порог обрезки** tool output: `tools.truncateToolOutputThreshold` — исторически **4 000 000 символов** (DEFAULT), 0/отрицательное — выключить; ниже (в отдельных настройках) **40 000 символов**. Обрезка применяется к shell-выводу и MCP text; полный вывод → **temp-файл проекта**, в контекст — усечённый текст + путь (агент уведомлён).
- **Distillation-путь** (`contextManagement.tools.distillation`): `maxOutputTokens = 10 000`, `summarizationThresholdTokens = 20 000` — результат крупнее порога **саммаризируется моделью** перед показом агенту (`model.summarizeToolOutput`, сейчас поддерживается shell tool). Саммаризация — перефраз без маркера обрезки (ничего «не пропало» по определению).
- Обсуждение понижения порогов под Gemini 3 (модели лучше работают с компактным контекстом) — [issue #17037](https://github.com/google-gemini/gemini-cli/issues/17037).

## Плюсы

- **Единственная из харнессов делает lossy-саммаризацию вывода на лету** (не только truncation) — прямой аналог «LLM-компрессора» в конкурентах, но встроенный.
- Spill + путь — та же модель, что у multi-cli/Claude Code.
- Пороги настраиваются (включая отключение).

## Минусы

- Дефолт в **4M символов** — фактически без ограничения для типовых логов (issue признаёт «choking» на больших MCP-выводах до порога).
- Саммаризация не детерминирована и не маркируется (агент не знает, что видит пересказ).
- Обрезка только shell/MCP-text — прочие тулзы без лимита.

## Доказательства

- Документация/конфиг Gemini CLI; issue-обсуждения; сводка лимитов [latenteval](https://latenteval.ai/research/tool-output-truncation).

## Сравнение с multi-cli

| | Gemini CLI | multi-exec |
|---|------------|------------|
| Порог | 4M символов (по умолчанию) | всегда spill, инлайн только метаданные |
| Саммаризация LLM | ✅ (distillation) | ❌ (детерминизм — наше преимущество; можно опционально) |
| Путь к файлу | ✅ temp | ✅ + sha256 |

**Что взять:** концепт «саммаризация как опция» для очень больших логов (`--summarize` с явным маркером «summary, не оригинал»); маркированность — обязательна (в отличие от Gemini).

**Источники:** [issue #17037](https://github.com/google-gemini/gemini-cli/issues/17037) · [latenteval](https://latenteval.ai/research/tool-output-truncation)

## Кодовый разбор (декабрь 2026, исходники `google-gemini/gemini-cli`, TypeScript)

Клон `.rivals-src/gemini-cli`; `packages/core/src/utils/constants.ts`:
- `DEFAULT_MAX_LINES_TEXT_FILE = 2000`, `MAX_LINE_LENGTH_TEXT_FILE = 2000`, `MAX_FILE_SIZE_MB = 20` — лимиты чтения файла.
- **`MAX_STORED_TOOL_OUTPUT_BYTES = 64 KB`** — потолок на вывод тулзы **в истории диалога**: сверху обрезается «to conserve memory and avoid RSS explosion» (лимит памяти процесса, не только токенов).
- Подсказки при компакции: `EMPTY_RESPONSE_COMPRESS_SUGGESTION`, `MAX_TOKENS_EXCEEDED_SUGGESTION` («truncated because it exceeded the token limit. Try /compress»), `SAFETY_BLOCKED_MESSAGE` — **явные состояния для модели**.
- `truncateFastAckInput` → суффикс `...[truncated]` (детерминированный маркер).

**Что в multi-cli:** отдельный **байтовый cap истории** (64KB) как класс лимита рядом с нашими cap-классами; явные error-состояния с подсказкой下一步 → наши `processing.state` + hints.
