# Формат вывода, чтение результатов, хранилище

Источник: `README.md` (разделы «Вывод», «Чтение результатов», «Хранилище, дедуп, метрики») и `batch-calls.mdc`.

## Формат вывода multi-exec

Одна JSON-строка на показанный элемент и последняя строка `_meta`. Ниже пример полей в режиме `--row full`. По умолчанию `compact` скрывает часть метаданных, в том числе `exit: 0` и неизменённый `cmd_executed`, подставляет относительные пути и может отдавать малые каналы как `{"text":"…"}` без пути.

```json
{"id":"lint2","cmd":"php -l lib/Bar.php","cmd_executed":"php -l lib/Bar.php",
 "status":"error","exit":255,"ms":8,"timeout":false,
 "stdout":{"path":"/abs/cli-results/2026-12-07/lint2.stdout","bytes":0,"lines":0,"sha256":"…"},
 "stderr":{"path":"…/lint2.stderr","bytes":187,"lines":3,"sha256":"…","tail":"Parse error: …"},
 "processing":{"plugin":"generic","applied":["ansi_strip"],"defaults_used":false,"ratio":0.42,"state":"applied"},
 "errors":{"count":1,"file":"…/lint2.errors"},
 "view":{"path":"…/lint2.view","bytes":42,"lines":2,"sha256":"…","based_on":"…","plugin":"generic","format":"lines","applied":["…"]},
 "hint":"captured stderr: …"}
```

| Поле | Смысл |
|------|-------|
| `status` | `ok` (exit 0), `error` (exit ≠ 0 или провал `--expect`), `timeout` (убита по таймауту, exit 124), `skipped` (не запускалась: `--require`/`--stop-on-error`) |
| `cmd` / `cmd_executed` | исходная команда и фактически исполненная (после rewrite плагина) |
| `stdout` / `stderr` / `read` | `{path, bytes, lines, sha256}`. `tail` возможен у stderr при ошибке/таймауте и у stdout/stderr на успехе в зависимости от `tail_lines_ok` и порога. В compact возможны `text`, `dup_of` и отсутствие пустого канала |
| `processing` | `plugin`, `applied[]`, `defaults_used`, `ratio` (view/raw), `state`, `verdict`/`counts` (ответ билдера; в т.ч. в dedup-строке), `caption` (метаданные плагина, только полный row) |
| `view` | сжатый текст: `{path, bytes, lines, sha256, based_on, plugin, format, applied}` |
| `errors` | `{count, file}` — sidecar критических строк (повторы как `строка ×N`) |
| `skipped_by`, `skipped_reason` | при `status=skipped`: блокирующие id (или `--stop-on-error`) и причина (`requirement` / `stop_on_error`) |
| `expect_failed` | при провале `--expect`/`--expect-re`: `[{kind: text\|regex, expr}]` |
| `output_incomplete` | неполный захват вывода при таймауте |
| `filter_expr`, `attrs`, `content_hash`, `source_error`, `filter_error`, `sidecar_error` | диагностика фильтра, атрибутов и целостности |
| `hint` | подсказка по конкретной строке (например, следующее окно чтения) |

Состояния `processing.state`: `applied`, `passthrough_inline`, `skipped_not_smaller`, `skipped_protected`, `skipped_duplicate`, `skipped_mtime`, `skipped_nul_stdout`, `skipped_requirement`, `skipped_no_answer`, `empty_error`, `binary_metadata`, `raw_bypass`, `failed_fail_open`, `original_only`.

Ответ плагина (`view.format: "answer"`) — плоский текст с ключами `verdict`, `counts`, `items`/`item`, `omitted` (при усечении), `where` (`none` если источник не больше `answer.where_max_bytes` и items не усечены; иначе `full` и при failed `errors`; строка `where` не усекается). Лимиты — `answer.max_items`/`answer.max_lines`; при публикации digest вместо ответа `verdict`/`counts` всё равно есть в `processing`.

`_meta` батча: `{total, failed, timeout, ms, hint, plugins, truncated}`; при пропусках — `skipped`; при `--raw` — `raw_bypass`, `raw_tokens`; при `--gain` — `gain:{raw_tokens, view_tokens, saved, pct, [usd]}`; при токен-бюджете — `truncated/total/omitted`. `_meta.plugins` — агрегат `{plugin: {count, tokens_est, tokens_count, tokens_saved}}`.

## Как проверять результат

- Код `0` означает все позиции `ok`, `1` означает error/timeout/skipped, `2` означает ошибку аргументов или батча. Количество показанных строк зависит от лимитов.
- `ok` для команды означает exit 0, а не доказанную корректность результата: текст может содержать диагностику, и её эвристическая классификация ошибается.
- Проверяй `status`, `exit`, `timeout`, `output_incomplete` каждой строки и `_meta.truncated`: при усечении сводки некоторые строки и пути могут отсутствовать.
- При ошибке начни со `stderr.tail`, затем проверь `stderr.path` и `stdout.path`: отчёты тестов часто в stdout, а tail может быть обрезан.
- При `status=skipped` позиция не запускалась — смотри `skipped_by`/`skipped_reason`. При `expect_failed` вывод не содержал ожидаемого признака, а `exit` остаётся реальным кодом процесса.
- Пустой вывод или `path: null` сам по себе не означает ни ошибку, ни успех.

## Чтение результатов

- При `--row compact --detail meta` малые текстовые каналы и `view` по умолчанию могут быть встроены до `row.inline_max_tokens` (50 токенов) на канал. `--row full` раскрывает метаданные без такой подстановки. `--detail preview` встраивает ограниченные по строкам начало и конец, предпочитая `view`. Если в обычном превью есть stderr, ему выделяется `stderr_floor`. `--detail full` возвращает `stdout_text`/`stderr_text`/`read_text` для доступных путей, включая нефильтрованный текст. Ссылки `dup_of` сами не раскрываются.
- `view.path` — обработанная сводка, а не полный оригинал: плагин может группировать, сокращать или менять текст; view может отсутствовать. Критические ошибки распознаются эвристически, а не гарантированно. Для полноты обращайся к `stdout.path`, `stderr.path`, `read.path`.
- Чтение — это выбранный срез, не обязательно весь файл: проверяй `offset`, `limit`, `total_lines`, `eof` и при необходимости запрашивай следующее окно с новым ID.
- `--expand ID` — точные сохранённые байты; `--expand ID --view` — текст view; `--expand ID --text` — текст с заменой невалидного UTF-8; `--expand ID --group N` — байты узла `treegroup` из `<id>.groups` (сверяет `source.sha256`). Работает под тем же advisory-локом, что и запись. `--expand` — отдельный вызов, выводит **байты**, не JSON; stderr читай по `stderr.path` — expand его не переключает.
- Expand ищет ID в каталоге **текущего локального дня**, а не по всем предыдущим дням; для старого результата используй ранее выданный путь, если он ещё доступен. Legacy-ссылка может не поддерживать раскрытие view.
- Если нужен фрагмент сохранённого результата, задай окно штатного `Read` или найди точный признак в конкретном файле подходящим инструментом. Сравни размер и пригодность `view` и исходника перед раскрытием.
- Бинарные чтения сохраняются побайтно в `<id>.binary`; окна и `signatures` для них отклоняются. Используй `binary.path` или `--expand ID`. Вывод команды с NUL без явного фильтра не обрабатывается построчно — используй `stdout.path` или `--expand --bytes`.
- Если `_meta.truncated` — проверяй отсутствующие ID через expand, но не делай из отсутствующей строки вывод о статусе: expand не восстанавливает статус, а ошибки и пропущенные чтения могут не иметь spill. Не доверяй старому содержимому после неуспешного повторного чтения с тем же ID.
- `--lossless` отключает lossy-операции плагинов, сохраняет явно заданный фильтр и допускает нормализацию в view. `--raw` отключает rewrite и дедуп, по умолчанию также обработку. Для диагностики реально запущенной команды сверяй `cmd` и `cmd_executed`.

## Хранилище

- Корень spill: `MULTI_CLI_RESULTS` или `./cli-results/`; структура `<root>/YYYY-MM-DD/<id>.<channel>`.
- Каналы: `stdout`, `stderr`, `read`, `binary`, `view`, `errors`, `ref`.
- Запись атомарна (mkstemp + `os.replace`), без следования symlink; возвращается `{path, bytes, lines, sha256}` (терминальный LF не считается отдельной строкой).
- Локи: `<root>/.locks/<sha256(id)>.lock`, `flock(LOCK_EX|LOCK_NB)`; занятый id → отказ (в том числе для `--expand`). Локи не защищают от посторонних процессов и зависят от поддержки ФС. Файл удаляется при освобождении под удерживаемым flock, а после `flock` сверяется inode; `cleanup` подчищает свободные локи.
- Снапшоты дедупа: content-addressed `<day>/.objects/<sha256>`.
- Приватные журналы (`<day>/errors.log`, `<day>/_dedup.jsonl`, `_metrics/YYYY-MM-DD.jsonl`) создаются с правами 0600, не следуют symlink, отклоняют hardlink/FIFO; advisory-блокировка ждёт до 0,25 с, после чего запись пропускается.
- `cleanup(keep_days)` в начале `multi-exec` удаляет датированные каталоги старше `keep_days` и свободные лок-файлы (best-effort, symlink пропускаются).

## Дедуп

Идентичный stdout дня при совпадении команды и настроек и пустом stderr → `{dup_of, sha256, bytes, path: null}`, `state="skipped_duplicate"` (+ `verdict`/`counts` источника в `processing`, если ответ был построен), подсказка «same output as id=…». Повторный срез `--read` → `{dup_of, lines:[from,to], path: null}`. Индекс — `<day>/_dedup.jsonl`, TTL `dedup.ttl_hours` (0.5 ч; 0 — бессрочно). Не индексируются и не переиспользуются: секреты, `--raw`, активные фильтры/атрибуты/даты. Целостность снапшотов проверяется при раскрытии; внешнее изменение/удаление объектов и повторное использование id дубля не защищены.

## Метрики и токен-бюджет

- Токены (план 19): `multi_cli/tokens.py` считает через `cl100k_base` (основная зависимость `tiktoken>=0.7`; extra `multi-cli[tokens]` — совместимость; без `tiktoken` — `bytes // 4`); в записях `tokens_count` (точно), `tokens_est` (`bytes // 4`, для истории), `tokens_source`. `_meta.plugins` — агрегат по плагинам (`count`, `tokens_est`, `tokens_count`, `tokens_saved`); `--gain` — `{raw_tokens, view_tokens, saved, pct, source}` и `usd` при `economics.tiers.default > 0`. Записи метрик не содержат текста вывода.
- `max_output_tokens` = 0 (выключено) или ≥ 8: вывод режется по **точному** числу токенов через `emit_budget_jsonl` (байтовый `max_output` остаётся внешним физическим cap'ом) — целые head/tail строки, при нехватке места компактные `{id, status, exit}` и превью с маркером `… [omitted ~N tokens]`; полный вывод остаётся в spill. `--expand`, `--symbols` и сообщения об ошибках аргументов бюджетом не ограничены.

## Целостность и ошибки обработки

- При `source_error`, `filter_error` или `sidecar_error` не считай обработанный результат полным или проверенным: изучи ошибку и при необходимости повтори безопасную операцию с новым ID.
- При `source_error` исходный файл мог измениться или исчезнуть: просмотр по пути и обычный `--expand` сами по себе **не проверяют** его достоверность. `source_error` не обязан менять статус команды.
- Хеши помогают обнаружить некоторые повреждения, но не аутентифицируют файлы; повторное использование ID, cleanup и внешние процессы могут изменить или удалить spill.
- Строгий фильтр fail-closed, движок fail-open; при невозможности собрать фильтрованный fallback сообщается `filter_error`, а raw остаётся нефильтрованным.
- Ошибки обёртки пишутся best-effort в `cli-results/YYYY-MM-DD/errors.log` (JSON-Lines, удаляется вместе с каталогом дня; `MULTI_CLI_ERROR_LOG` задаёт явный путь без ротации): `usage_error`, `timeout`, `read_error`, `no_matches`, `pre_deny`, `fail_open`. Журнал может содержать команды и секреты — записи не редактируются. Не используй журналы как единственное доказательство выполнения.

## Если что-то пошло не так

| Ситуация | Действие |
| --- | --- |
| Код `2` или объект `error`/`hint` | Исправь аргументы или backend. Не утверждай, что поиск не нашёл совпадений и что команды выполнились. |
| Код `1` у exec | Проверь каждый `status`, `exit`, `timeout` и оба канала; другие позиции могли успешно выполниться. |
| Код `1` у search | Совпадений в выбранной области и после фильтров нет; проверь root, glob, регистр и исключения, прежде чем делать общий вывод. |
| `timeout` или `output_incomplete` | Считай результат частичным, проверь процессы и побочные эффекты; безопасный повтор запускай с новым ID и достаточным таймаутом. |
| Нет `view` или путь `null` | Проверь состояние, `dup_of`, `binary` и доступные каналы; при необходимости раскрой ID. Не подменяй результат догадкой. |
| Файл результата недоступен или есть ошибка обработки | Укажи ограничение; если допустимо, безопасно повтори операцию с новым ID. Не считай изменённый spill достоверным. |
