# 13. Матрица совместимости с GNU grep

Запуск: `.venv/bin/python scripts/audit_grep_matrix.py`. Сравнивает реальный GNU grep и multi-search на одном локальном файле для обоих backend.
Проверяются все 16 сочетаний `-i/-w/-F/-x` с режимами строки, `-v`, `-o`, `-c` (64 случая на backend).
Вход `Alpha` специально содержит заглавный символ, чтобы smart-case без `-i` совпадал с регистрозависимым grep. Лимит предварительной выборки повышен; проверяются код возврата и содержимое.
Эти 128 случаев не покрывают все regex, контексты, длинные формы и версии программ. См. также [реестр багов](11-bug-reports.md).

| Backend | Аргументы | Режим | Статус | Расхождение |
|---|---|---|---|---|
| rg | `(без флагов)` | lines | PASS |  |
| rg | `-v` | invert | PASS |  |
| rg | `-o` | only | PASS |  |
| rg | `-c` | count | PASS |  |
| rg | `-i` | lines | PASS |  |
| rg | `-i -v` | invert | PASS |  |
| rg | `-i -o` | only | PASS |  |
| rg | `-i -c` | count | PASS |  |
| rg | `-w` | lines | PASS |  |
| rg | `-w -v` | invert | PASS |  |
| rg | `-w -o` | only | PASS |  |
| rg | `-w -c` | count | PASS |  |
| rg | `-F` | lines | PASS |  |
| rg | `-F -v` | invert | PASS |  |
| rg | `-F -o` | only | PASS |  |
| rg | `-F -c` | count | PASS |  |
| rg | `-x` | lines | PASS |  |
| rg | `-x -v` | invert | PASS |  |
| rg | `-x -o` | only | PASS |  |
| rg | `-x -c` | count | PASS |  |
| rg | `-i -w` | lines | PASS |  |
| rg | `-i -w -v` | invert | PASS |  |
| rg | `-i -w -o` | only | PASS |  |
| rg | `-i -w -c` | count | PASS |  |
| rg | `-i -F` | lines | PASS |  |
| rg | `-i -F -v` | invert | PASS |  |
| rg | `-i -F -o` | only | PASS |  |
| rg | `-i -F -c` | count | PASS |  |
| rg | `-i -x` | lines | PASS |  |
| rg | `-i -x -v` | invert | PASS |  |
| rg | `-i -x -o` | only | PASS |  |
| rg | `-i -x -c` | count | PASS |  |
| rg | `-w -F` | lines | PASS |  |
| rg | `-w -F -v` | invert | PASS |  |
| rg | `-w -F -o` | only | PASS |  |
| rg | `-w -F -c` | count | PASS |  |
| rg | `-w -x` | lines | PASS |  |
| rg | `-w -x -v` | invert | PASS |  |
| rg | `-w -x -o` | only | FAIL | grep rc=0, result=[(1, 'Alpha'), (None, '')]; multi rc=0, result=[(1, 'Alpha')] |
| rg | `-w -x -c` | count | PASS |  |
| rg | `-F -x` | lines | PASS |  |
| rg | `-F -x -v` | invert | PASS |  |
| rg | `-F -x -o` | only | PASS |  |
| rg | `-F -x -c` | count | PASS |  |
| rg | `-i -w -F` | lines | PASS |  |
| rg | `-i -w -F -v` | invert | PASS |  |
| rg | `-i -w -F -o` | only | PASS |  |
| rg | `-i -w -F -c` | count | PASS |  |
| rg | `-i -w -x` | lines | PASS |  |
| rg | `-i -w -x -v` | invert | PASS |  |
| rg | `-i -w -x -o` | only | FAIL | grep rc=0, result=[(1, 'Alpha'), (None, ''), (2, 'ALPHA'), (None, ''), (3, 'alpha'), (None, '')]; multi rc=0, result=[(1, 'Alpha'), (2, 'ALPHA'), (3, 'alpha')] |
| rg | `-i -w -x -c` | count | PASS |  |
| rg | `-i -F -x` | lines | PASS |  |
| rg | `-i -F -x -v` | invert | PASS |  |
| rg | `-i -F -x -o` | only | PASS |  |
| rg | `-i -F -x -c` | count | PASS |  |
| rg | `-w -F -x` | lines | PASS |  |
| rg | `-w -F -x -v` | invert | PASS |  |
| rg | `-w -F -x -o` | only | PASS |  |
| rg | `-w -F -x -c` | count | PASS |  |
| rg | `-i -w -F -x` | lines | PASS |  |
| rg | `-i -w -F -x -v` | invert | PASS |  |
| rg | `-i -w -F -x -o` | only | PASS |  |
| rg | `-i -w -F -x -c` | count | PASS |  |
| grep-fallback | `(без флагов)` | lines | PASS |  |
| grep-fallback | `-v` | invert | PASS |  |
| grep-fallback | `-o` | only | PASS |  |
| grep-fallback | `-c` | count | PASS |  |
| grep-fallback | `-i` | lines | PASS |  |
| grep-fallback | `-i -v` | invert | PASS |  |
| grep-fallback | `-i -o` | only | PASS |  |
| grep-fallback | `-i -c` | count | PASS |  |
| grep-fallback | `-w` | lines | PASS |  |
| grep-fallback | `-w -v` | invert | PASS |  |
| grep-fallback | `-w -o` | only | PASS |  |
| grep-fallback | `-w -c` | count | PASS |  |
| grep-fallback | `-F` | lines | PASS |  |
| grep-fallback | `-F -v` | invert | PASS |  |
| grep-fallback | `-F -o` | only | PASS |  |
| grep-fallback | `-F -c` | count | PASS |  |
| grep-fallback | `-x` | lines | PASS |  |
| grep-fallback | `-x -v` | invert | PASS |  |
| grep-fallback | `-x -o` | only | PASS |  |
| grep-fallback | `-x -c` | count | PASS |  |
| grep-fallback | `-i -w` | lines | PASS |  |
| grep-fallback | `-i -w -v` | invert | PASS |  |
| grep-fallback | `-i -w -o` | only | PASS |  |
| grep-fallback | `-i -w -c` | count | PASS |  |
| grep-fallback | `-i -F` | lines | PASS |  |
| grep-fallback | `-i -F -v` | invert | PASS |  |
| grep-fallback | `-i -F -o` | only | PASS |  |
| grep-fallback | `-i -F -c` | count | PASS |  |
| grep-fallback | `-i -x` | lines | PASS |  |
| grep-fallback | `-i -x -v` | invert | PASS |  |
| grep-fallback | `-i -x -o` | only | PASS |  |
| grep-fallback | `-i -x -c` | count | PASS |  |
| grep-fallback | `-w -F` | lines | PASS |  |
| grep-fallback | `-w -F -v` | invert | PASS |  |
| grep-fallback | `-w -F -o` | only | PASS |  |
| grep-fallback | `-w -F -c` | count | PASS |  |
| grep-fallback | `-w -x` | lines | PASS |  |
| grep-fallback | `-w -x -v` | invert | PASS |  |
| grep-fallback | `-w -x -o` | only | FAIL | grep rc=0, result=[(1, 'Alpha'), (None, '')]; multi rc=0, result=[(1, 'Alpha')] |
| grep-fallback | `-w -x -c` | count | PASS |  |
| grep-fallback | `-F -x` | lines | PASS |  |
| grep-fallback | `-F -x -v` | invert | PASS |  |
| grep-fallback | `-F -x -o` | only | PASS |  |
| grep-fallback | `-F -x -c` | count | PASS |  |
| grep-fallback | `-i -w -F` | lines | PASS |  |
| grep-fallback | `-i -w -F -v` | invert | PASS |  |
| grep-fallback | `-i -w -F -o` | only | PASS |  |
| grep-fallback | `-i -w -F -c` | count | PASS |  |
| grep-fallback | `-i -w -x` | lines | PASS |  |
| grep-fallback | `-i -w -x -v` | invert | PASS |  |
| grep-fallback | `-i -w -x -o` | only | FAIL | grep rc=0, result=[(1, 'Alpha'), (None, ''), (2, 'ALPHA'), (None, ''), (3, 'alpha'), (None, '')]; multi rc=0, result=[(1, 'Alpha'), (2, 'ALPHA'), (3, 'alpha')] |
| grep-fallback | `-i -w -x -c` | count | PASS |  |
| grep-fallback | `-i -F -x` | lines | PASS |  |
| grep-fallback | `-i -F -x -v` | invert | PASS |  |
| grep-fallback | `-i -F -x -o` | only | PASS |  |
| grep-fallback | `-i -F -x -c` | count | PASS |  |
| grep-fallback | `-w -F -x` | lines | PASS |  |
| grep-fallback | `-w -F -x -v` | invert | PASS |  |
| grep-fallback | `-w -F -x -o` | only | PASS |  |
| grep-fallback | `-w -F -x -c` | count | PASS |  |
| grep-fallback | `-i -w -F -x` | lines | PASS |  |
| grep-fallback | `-i -w -F -x -v` | invert | PASS |  |
| grep-fallback | `-i -w -F -x -o` | only | PASS |  |
| grep-fallback | `-i -w -F -x -c` | count | PASS |  |

**rg:** PASS 62, FAIL 2, всего 64.

**grep-fallback:** PASS 62, FAIL 2, всего 64.
