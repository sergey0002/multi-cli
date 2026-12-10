# Подсказки и краткие факты

Хорошая подсказка сообщает конкретный проверенный факт и одно действие, если оно требуется. Не объявляй задачу завершённой только на основании имени команды, green `status`, отсутствия совпадений в sidecar или эвристической сводки.

## Текущий контракт

- По умолчанию compact публикует batch `_meta.hint` и row-level manifest hint. Настройки `row.success_hint: false` и `row.row_hint_only_on_failure: true` позволяют провести отдельный канареечный эксперимент по successful prose. `info_messages: true` включает подсказки обратно. Не меняй их глобально без измерения сохранения результата и дочитываний.
- `MULTI_CLI_HINTS` загружает первый найденный файл как полный словарь шаблонов, а не как дополнение. Manifest `hint`/`hint_ok` attachment является отдельным источником.
- `errors.count` — эвристически найденные диагностические строки, а не единица измерения неуспешных тестов.
- Pytest `hint_ok`/row inline в существующей версии может говорить «tests passed». Успешный shell-pipeline всё ещё может скрыть тестовый exit. Вытаскивай итог тестов из собственно результата pytest; не выводи его по коду `tail` или пустому error sidecar.
- Большой `.view` остаётся на диске; inline доступна короткая версия по лимиту `row.inline_max_tokens` (устаревший `row.inline_max_bytes` пересчитывается в токены). Подсказка должна указывать полезный существующий файл/окно, если факт не помещается.

## Проверяй suggestions на версии CLI

| Потребность | Фактическое направление |
| --- | --- |
| Status | Проверь row status/exit и отсутствие output truncation |
| Тесты успешны/упали | Сверь итоговую строку pytest и shell row status |
| Нужна конкретная ошибка | Один подходящий stderr/errors/view/source slice |
| Несколько искомых patterns | `multi-search` c узким root/include; несколько pattern объединяются OR |
| Нужен code edit | Открой source file в точных координатах |
| Tree/list результатов search | Default `multi-search` выдаёт tree; `--flat`, `--count`, `--files-with-matches` — поддерживаемые режимы |

Не предлагай выдуманные флаги. Сверяй hints с текущим `--help`, manifest и настоящим parser. Например, используемый в исходной версии подстроки `multi-search --tree` не является CLI-флагом. Hint `ls` уже исправлен в текущем working tree: дерево поиска default.

## Кандидаты разработки

1. Приоритет — добавить typed pytest summary в уже имеющийся `test/pytest`/`test/pytest-module` pipeline, только после строгого доказательства одного финального summary, полного захвата и shell status.
2. Не обещать «passed» для compound/pipeline-команд без независимой проверки pytest exit. Не суммировать несколько pytest отчётов или повторные перезапуски молча.
3. Следующий кандидат — подтверждённые краткие Git status/diff facts; точный diff для review должен оставаться доступным.
4. Для grep/rg использовать текущий multi-search, где хватает tree/count/files/flat. Не сжимать точные строки, нужные для изменения кода.
5. Не добавлять общий Python plugin только потому, что встречается `python3`: интерпретатор запускает arbitrary script, `-c`, heredoc, import и программы с разными контрактами. Сначала стандартизируй вывод своего повторяемого script.

До изменения parser/hints протестируй empty/unknown output, failure, timeout, truncation, filter, binary, compound pipeline, dedup, long lines, Unicode byte bounds и сохранность original channels. A/B проводи на одной зафиксированной детерминированной задаче и считай и первый ответ, и необходимые дочитывания.
