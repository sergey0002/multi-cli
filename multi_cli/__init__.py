"""multi-cli — CLI обёртка для пакетного запуска команд и поиска.

Принципы: минимальный inline-вывод + всегда ссылка на spill-файл.
"""
__version__ = "3.1.0"

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_ARGS = 2

CUT_MARKER = "...[cut]"
