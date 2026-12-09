# Формат вывода, чтение результатов, хранилище

Источник: `README.md` (разделы «Вывод», «Чтение результатов», «Хранилище, дедуп, метрики») и `batch-calls.mdc`.

## Формат вывода multi-exec

Одна JSON-строка на элемент и последняя строка `_meta`.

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
| `stdout` / `stderr` / `read` | `{path, bytes, lines, sha256}`; `tail` — при ошибке/таймауте (stderr) или при `tail_lines_ok > 0` (stdout); `path` может быть `null` при дедупе |
| `processing` | `plugin`, `applied[]`, `defaults_used`, `ratio` (view/raw), `state` |
| `view` | сжатый текст: `{path, bytes, lines, sha256, based_on, plugin, format, applied}` |
| `errors` | `{count, file}` — sidecar критических строк (повторы как `строка ×N`) |
| `skipped_by`, `skipped_reason` | при `status=skipped`: блокирующие id (или `--stop-on-error`) и причина (`requirement` / `stop_on_error`) |
| `expect_failed` | при провале `--expect`/`--expect-re`: `[{kind: text\|regex, expr}]` |
| `output_incomplete` | неполный захват вывода при таймауте |
| `filter_expr`, `attrs`, `content_hash`, `source_error`, `filter_error`, `sidecar_error` | диагностика фильтра, атрибутов и целостности |
| `hint` | подсказка по конкретной строке (например, следующее окно чтения) |

Состояния `processing.state`: `applied`, `skipped_not_smaller`, `skipped_protected`, `skipped_duplicate`, `skipped_mtime`, `skipped_nul_stdout`, `skipped_requirement`, `binary_metadata`, `raw_bypass`, `failed_fail_open`.

`_meta` батча: `{total, failed, timeout, ms, hint, plugins, truncated}`; при пропусках — `skipped`; при `--raw` — `raw_bypass`, `raw_tokens`; при `--gain` — `gain:{raw_tokens, view_tokens, saved, pct, [usd]}`; при токен-бюджете — `truncated/total/omitted`. `_meta.plugins` — агрегат `{plugin: {count, tokens_est, tokens_saved}}`.

## Как проверять результат

- Коды: `0` — все позиции `ok`; `1` — есть error/timeout/skipped (JSON всё равно полный); `2` — ошибка аргументов или батча.
- `ok` для команды означает exit 0, а не доказанную корректность результата: текст может содержать диагностику, и её эвристическая классификация ошибается.
- Проверяй `status`, `exit`, `timeout`, `output_incomplete` каждой строки и `_meta.truncated`: при усечении сводки некоторые строки и пути могут отсутствовать.
- При ошибке начни со `stderr.tail`, затем проверь `stderr.path` и `stdout.path`: отчёты тестов часто в stdout, а tail может быть обрезан.
- При `status=skipped` позиция не запускалась — смотри `skipped_by`/`skipped_reason`. При `expect_failed` вывод не содержал ожидаемого признака, а `exit` остаётся реальным кодом процесса.
- Пустой вывод или `path: null` сам по себе не означает ни ошибку, ни успех.

## Чтение результатов

- `--detail meta` (по умолчанию) — только метаданные; `--detail preview` — inline head+tail по каналу (при наличии stderr доля `stderr_floor`); `--detail full` — полный текст каналов inline (`stdout_text`/`stderr_text`/`read_text`) и заметно увеличивает контекст.
- `view.path` — обработанная сводка, а не полный оригинал: плагин может группировать, сокращать или менять текст; view может отсутствовать. Критические ошибки распознаются эвристически, а не гарантированно. Для полноты обращайся к `stdout.path`, `stderr.path`, `read.path`.
- Чтение — это выбранный срез, не обязательно весь файл: проверяй `offset`, `limit`, `total_lines`, `eof` и при необходимости запрашивай следующее окно с новым ID.
- `--expand ID` — точные сохранённые байты; `--expand ID --view` — текст view; `--expand ID --text` — текст с заменой невалидного UTF-8; `--expand ID --group N` — байты узла `treegroup` из `<id>.groups` (сверяет `source.sha256`). Работает под тем же advisory-локом, что и запись. `--expand` — отдельный вызов, выводит **байты**, не JSON; stderr читай по `stderr.path` — expand его не переключает.
- Expand ищет ID в каталоге **текущего локального дня**, а не по всем предыдущим дням; для старого результата используй ранее выданный путь, если он ещё доступен. Legacy-ссылка может не поддерживать раскрытие view.
- Файлы результатов читаются обычными средствами: `tail -n 20 F`, `head -n 20 F`, `grep -i KEY F`, `grep -v KEY F`, `grep -c KEY F`, `sed -n 'A,Bp' F`.
- Бинарные чтения сохраняются побайтно в `<id>.binary`; окна и `signatures` для них отклоняются. Используй `binary.path` или `--expand ID`. Вывод команды с NUL без явного фильтра не обрабатывается построчно — используй `stdout.path` или `--expand --bytes`.
- Если `_meta.truncated` — проверяй отсутствующие ID через expand, но не делай из отсутствующей строки вывод о статусе: expand не восстанавливает статус, а ошибки и пропущенные чтения могут не иметь spill. Не доверяй старому содержимому после неуспешного повторного чтения с тем же ID.
- `--lossless` отключает lossy-операции плагинов, но не отменяет явно заданный фильтр и не гарантирует побайтную идентичность view. `--raw` обходит обработку и rewrite, сохраняя raw-каналы; используй его заранее, если нужна неизменённая команда. Сверяй `cmd`, `cmd_executed` и `processing`, когда важна точная команда.

## Хранилище

- Корень spill: `MULTI_CLI_RESULTS` или `./cli-results/`; структура `<root>/YYYY-MM-DD/<id>.<channel>`.
- Каналы: `stdout`, `stderr`, `read`, `binary`, `view`, `errors`, `ref`.
- Запись атомарна (mkstemp + `os.replace`), без следования symlink; возвращается `{path, bytes, lines, sha256}` (терминальный LF не считается отдельной строкой).
- Локи: `<root>/.locks/<sha256(id)>.lock`, `flock(LOCK_EX|LOCK_NB)`; занятый id → отказ (в том числе для `--expand`). Локи не защищают от посторонних процессов и зависят от поддержки ФС. Файл удаляется при освобождении под удерживаемым flock, а после `flock` сверяется inode; `cleanup` подчищает свободные локи.
- Снапшоты дедупа: content-addressed `<day>/.objects/<sha256>`.
- Приватные журналы (`<day>/errors.log`, `<day>/_dedup.jsonl`, `_metrics/YYYY-MM-DD.jsonl`) создаются с правами 0600, не следуют symlink, отклоняют hardlink/FIFO; advisory-блокировка ждёт до 0,25 с, после чего запись пропускается.
- `cleanup(keep_days)` в начале `multi-exec` удаляет датированные каталоги старше `keep_days` и свободные лок-файлы (best-effort, symlink пропускаются).

## Дедуп

Идентичный stdout дня при совпадении команды и настроек и пустом stderr → `{dup_of, sha256, bytes, path: null}`, `state="skipped_duplicate"`, подсказка «same output as id=…». Повторный срез `--read` → `{dup_of, lines:[from,to], path: null}`. Индекс — `<day>/_dedup.jsonl`, TTL `dedup.ttl_hours` (0.5 ч; 0 — бессрочно). Не индексируются и не переиспользуются: секреты, `--raw`, активные фильтры/атрибуты/даты. Целостность снапшотов проверяется при раскрытии; внешнее изменение/удаление объектов и повторное использование id дубля не защищены.

## Метрики и токен-бюджет

- `tokens_est = bytes // 4`; `_meta.plugins` — агрегат по плагинам; `--gain` — `{raw_tokens, view_tokens, saved, pct}` и `usd` при `economics.tiers.default > 0`. Записи метрик не содержат текста вывода. Оценка приблизительна, не точный подсчёт токенов или стоимости.
- `max_output_tokens` = 0 (выключено) или ≥ 8: вывод ограничивается `min(max_output, max_output_tokens × 4)` байт через `emit_budget_jsonl` — целые head/tail строки, при нехватке места компактные `{id, status, exit}` и превью с маркером `… [omitted ~N tokens]`; полный вывод остаётся в spill. `--expand`, `--symbols` и сообщения об ошибках аргументов бюджетом не ограничены.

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
