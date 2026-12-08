# ENV-python314-json-nesting · P2 · тест `is_json` падает на Python 3.14

**Статус:** ОТКРЫТ на текущем окружении (`Python 3.14.4`). Не входит в реестр
169; выявлено прогоном `pytest`.

## Ожидание
`tests/test_plugins.py::test_json_detection_rejects_excessive_parser_nesting_without_crashing`
ожидает, что `_generic.is_json("["*3000 + "0" + "]"*3000)` вернёт `False`
(чрезмерная вложенность отвергается без падения).

## Факт
На Python 3.14 `json.loads` успешно разбирает такую вложенность, поэтому
`is_json` возвращает `True`, и тест падает:
```
1 failed, 2727 passed, 3 warnings
FAILED tests/test_plugins.py::test_json_detection_rejects_excessive_parser_nesting_without_crashing
```

## Воспроизведение
```bash
PYTHONPATH=$PWD python3 -m pytest -q --no-cov \
  tests/test_plugins.py -k excessive_parser_nesting
PYTHONPATH=$PWD python3 -c "from multi_cli.plugins import _generic; \
  print(_generic.is_json('['*3000+'0'+']'*3000))"   # True на 3.14
```

## Код
- `multi_cli/plugins/_generic.py:75` `is_json` ловит `json.JSONDecodeError`,
  `ValueError` и `RecursionError`; на 3.14 `RecursionError` не поднимается для
  глубины 3000.
- Тест `tests/test_plugins.py` (поиск `excessive_parser_nesting`) задаёт глубину
  3000 как ожидаемо «слишком глубокую».

## Влияние
Красный тест на поддерживаемой версии Python (`requires-python >=3.10`);
`coverage --cov-fail-under=100` в этом окружении не достигается, блокируя DoD
релиза (см. [../plan/08-release.md](../plan/08-release.md)).

## Варианты решения
1. Добавить в `is_json` явный предел глубины/длины (например, подсчёт вложенности
   до `json.loads`) — поведение станет стабильным на всех версиях.
2. Признать проверку версионно-зависимой и скорректировать тест/маркер.

## Проверка
См. команды воспроизведения.