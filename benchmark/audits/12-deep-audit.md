# 12. Проверка границ и комбинаций CLI

Запуск: `.venv/bin/python scripts/audit_deep.py`. Все операции выполняются во временном каталоге; никакой сети.
FAIL — расхождение с указанным ожидаемым контрактом (для запланированных возможностей — с планом).

| ID | Проверка | Статус | Детали |
|---|---|---|---|
| D01 | --raw: сохранение произвольных байтов stdout | PASS |  |
| D02 | --detail full --raw: NUL | PASS |  |
| D03 | --filter без совпадений: пустой view | PASS |  |
| D04 | strict filter и полный errors sidecar | PASS | strict filter пуст; все ошибки доступны в sidecar (summary во view нарушила бы фильтр) |
| D05 | --input: JSON cmd+read с offset и limit | PASS |  |
| D06 | --timeout 0: фактическое поведение | PASS | 0 отключает ограничение времени |
| D07 | --timeout отрицательный отклоняется | PASS |  |
| D08 | --attr без = отклоняется | PASS |  |
| D09 | --cmd с пустым id отклоняется | PASS |  |
| D10 | --detail full для --read | PASS |  |
| D11 | --detail preview для --read | PASS |  |
| D12 | --symbols для файла без символов | PASS |  |
| D13 | --symbols методы public/private | PASS |  |
| D14 | ограничение symbols 5000 отмечено явно | PASS |  |
| D15 | max_output_tokens: жёсткий размер stdout | PASS |  |
| D16 | _metrics: нет экономии если view отсутствует | PASS |  |
| D17 | parallel: порядок и содержимое | PASS |  |
| D18 | --input невалидные offset/limit | PASS |  |
| D19 | parallel_workers: отрицательное значение | PASS |  |
| D20 | -v и smart-case с несколькими паттернами | PASS |  |
| D21 | -o не выдаёт пустые совпадения | PASS |  |
| D22 | -w на границах слова | PASS |  |
| D23 | повтор -e: OR и smart-case | PASS |  |
| D24 | контекст отрицательный отклоняется | PASS |  |
| D25 | truncate отрицательный отклоняется | PASS |  |
| D26 | max-total отрицательный отклоняется | PASS |  |
| D27 | --output соответствует inline | PASS |  |
| D28 | повторный --root: проверка фактического поведения | PASS | повторяемый --root: последний wins |
| D29 | -i + --fixed-strings + --include | PASS |  |
| D30 | --count не ограничен max-total | PASS |  |
| D31 | несуществующий --root | PASS |  |
| D32 | --after-context=1 | PASS |  |
| D33 | --exclude=*.txt | PASS |  |
| D34 | bench не принимает неизвестный флаг | PASS |  |
| D35 | bench валидирует тип must_preserve | PASS |  |
| D36 | post fail-open с tool_input=list | PASS |  |
| D37 | pre fail-open с tool_input=str | PASS |  |
| D38 | pytest: лимит 10 ошибок inline | PASS |  |
| D39 | --filter строгий: только совпавшие строки | PASS |  |
| D40 | --detail preview использует отфильтрованный view | PASS |  |
| D41 | multi-exec.sh реальный запуск | PASS |  |
| D42 | multi-search.sh реальный запуск | PASS |  |
| D43 | multi-search --filter из плана | PASS |  |
| D44 | multi-search --since из плана | PASS |  |
| D45 | --expand выдаёт полный stdout | PASS |  |
| D46 | --expand разрешает dup_of | PASS |  |
| D47 | --filter для --read | PASS |  |
| D48 | --raw bypass для --read | PASS |  |
| D49 | --expand --view из плана | PASS |  |
| D50 | multi-search --until из плана | PASS |  |
| D51 | sequential: порядок чередования --read и --cmd | PASS |  |

Итого: 51; PASS 51, FAIL 0.

Прежнее ожидание D04 требовало маркер «ещё» во view при фильтре без совпадений, что противоречит строгому фильтру formats §11. Теперь D04 проверяет пустой view и полноту sidecar; D38 проверяет отдельный лимит, а I07 — лимит без фильтра. Это изменение ожидания, а не доказательство общего лимита для всех сочетаний.

Результаты не означают, что все комбинации флагов, среды и версии внешних инструментов исчерпаны.
