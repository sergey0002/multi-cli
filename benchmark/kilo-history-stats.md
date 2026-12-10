# Статистика команд из истории Kilo

- БД: `/home/newuser/.local/share/kilo/kilo.db`
- Окно: 2026-12-01 — ... (UTC)
- Сессий: 34; вызовов с командой: 733; семейств: 39
- Отфильтровано шума (патчи/heredoc/inline-код): 249 из 982
- Токены вывода (оценка bytes//4): 353,005; символов: 1,282,243
- Ошибок: 1 (0.1%); пустых выводов: 1 (0.1%)

## Топ семейств по токенам вывода

| # | Семейство | Вызовов | Уник. команд | Уник. атр. наборов | Ошибки, % | Пустые, % | Токены | Доля, % | p50 | p95 | max |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | `cd` | 297 | 283 | 197 | 0.3 | 0.3 | 174,875 | 49.5 | 211 | 2694 | 7634 |
| 2 | `multi-exec.sh` | 267 | 262 | 37 | 0.0 | 0.0 | 77,299 | 21.9 | 171 | 762 | 5035 |
| 3 | `sed` | 26 | 26 | 7 | 0.0 | 0.0 | 39,165 | 11.1 | 1400 | 3020 | 3091 |
| 4 | `ls` | 39 | 35 | 22 | 0.0 | 0.0 | 24,577 | 7.0 | 233 | 1995 | 7163 |
| 5 | `grep` | 18 | 18 | 15 | 0.0 | 0.0 | 12,781 | 3.6 | 324 | 2158 | 2191 |
| 6 | `rg` | 9 | 9 | 8 | 0.0 | 0.0 | 4,250 | 1.2 | 356 | 1157 | 1157 |
| 7 | `git diff` | 7 | 5 | 5 | 0.0 | 0.0 | 3,779 | 1.1 | 32 | 3443 | 3443 |
| 8 | `head` | 2 | 2 | 2 | 0.0 | 0.0 | 2,804 | 0.8 | 750 | 2054 | 2054 |
| 9 | `git status` | 15 | 9 | 9 | 0.0 | 0.0 | 2,786 | 0.8 | 58 | 339 | 1157 |
| 10 | `git add` | 6 | 6 | 2 | 0.0 | 0.0 | 2,160 | 0.6 | 73 | 1208 | 1208 |
| 11 | `-d` | 6 | 5 | 5 | 0.0 | 0.0 | 1,806 | 0.5 | 194 | 526 | 526 |
| 12 | `crontab` | 1 | 1 | 1 | 0.0 | 0.0 | 1,210 | 0.3 | 1210 | 1210 | 1210 |
| 13 | `for f` | 1 | 1 | 1 | 0.0 | 0.0 | 772 | 0.2 | 772 | 772 | 772 |
| 14 | `cat` | 1 | 1 | 1 | 0.0 | 0.0 | 674 | 0.2 | 674 | 674 | 674 |
| 15 | `ls scripts` | 1 | 1 | 1 | 0.0 | 0.0 | 665 | 0.2 | 665 | 665 | 665 |
| 16 | `wc` | 3 | 3 | 1 | 0.0 | 0.0 | 506 | 0.1 | 36 | 437 | 437 |
| 17 | `ls research` | 1 | 1 | 1 | 0.0 | 0.0 | 489 | 0.1 | 489 | 489 | 489 |
| 18 | `git` | 3 | 3 | 3 | 0.0 | 0.0 | 282 | 0.1 | 52 | 216 | 216 |
| 19 | `ls; ls` | 1 | 1 | 1 | 0.0 | 0.0 | 254 | 0.1 | 254 | 254 | 254 |
| 20 | `ls plan` | 1 | 1 | 1 | 0.0 | 0.0 | 219 | 0.1 | 219 | 219 | 219 |
| 21 | `du` | 1 | 1 | 1 | 0.0 | 0.0 | 210 | 0.1 | 210 | 210 | 210 |
| 22 | `git log` | 2 | 2 | 2 | 0.0 | 0.0 | 208 | 0.1 | 80 | 128 | 128 |
| 23 | `ls tests` | 1 | 1 | 1 | 0.0 | 0.0 | 168 | 0.0 | 168 | 168 | 168 |
| 24 | `git init` | 1 | 1 | 1 | 0.0 | 0.0 | 165 | 0.0 | 165 | 165 | 165 |
| 25 | `git push` | 6 | 3 | 2 | 0.0 | 0.0 | 153 | 0.0 | 21 | 36 | 36 |

## Топ наборов атрибутов (крупные вызовы ≥ 1000 токенов)

| Семейство | Атрибуты | Вызовов | Уник. команд | Токены |
|---|---|---:|---:|---:|
| `cd` | `-n` | 55 | 55 | 39,759 |
| `sed` | `-n` | 20 | 20 | 32,188 |
| `multi-exec.sh` | `--cmd` | 117 | 117 | 28,912 |
| `cd` | `—` | 9 | 9 | 24,034 |
| `multi-exec.sh` | `--cmd --detail --timeout` | 15 | 15 | 17,936 |
| `ls` | `-la` | 9 | 7 | 13,133 |
| `multi-exec.sh` | `--cmd --timeout` | 49 | 44 | 10,509 |
| `ls` | `-n` | 3 | 3 | 4,082 |
| `multi-exec.sh` | `--cmd --detail` | 2 | 2 | 4,045 |
| `cd` | `-40 -n` | 3 | 3 | 3,768 |
| `grep` | `-n` | 2 | 2 | 3,142 |
| `git add` | `-A -m` | 5 | 5 | 2,087 |
| `git status` | `—` | 5 | 1 | 1,907 |
| `multi-exec.sh` | `--cmd --raw` | 12 | 12 | 1,800 |
| `cd` | `--no-cov -20 -m -q` | 5 | 4 | 1,618 |
| `multi-exec.sh` | `--cmd --raw --timeout` | 14 | 14 | 1,536 |
| `cd` | `-80 -n` | 2 | 2 | 1,473 |
| `cd` | `-20 -m -q` | 4 | 2 | 1,286 |
| `cd` | `-A -m` | 5 | 4 | 1,272 |
| `cd` | `-30 -n` | 2 | 2 | 1,032 |

## Топ команд по повторам

| Команда | Вызовов | Токены всего | Ошибок |
|---|---:|---:|---:|
| `git status` | 5 | 1,907 | 0 |
| `bash ./multi-exec.sh --timeout 600 --cmd 'id=tests :: python3 -m pytest tests/ -q'` | 4 | 907 | 0 |
| `cd /home/newuser/projects/multicall
python3 -m pytest tests/ 2>&1 \| tail -3` | 4 | 142 | 0 |
| `git push origin master` | 4 | 84 | 0 |
| `ls -la /home/newuser/projects/multicall` | 3 | 1,007 | 0 |
| `cd /home/newuser/projects/multicall
python3 -m pytest tests/ -q 2>&1 \| tail -20` | 3 | 915 | 0 |
| `cd /home/newuser/projects/multicall
python3 -m pytest tests/ -q --no-cov 2>&1 \| tail -8` | 3 | 240 | 0 |
| `cd /home/newuser/projects/multicall
python3 -m pytest tests/ -q --no-cov 2>&1 \| tail -15` | 3 | 200 | 0 |
| `git status --short --branch` | 3 | 157 | 0 |
| `ls -ld /tmp/kilo` | 3 | 42 | 0 |
| `git diff --check -- batch-calls.mdc` | 3 | 6 | 0 |
| `cd /home/newuser/projects/multicall
python3 -m pytest tests/ -q 2>&1 \| tail -25` | 2 | 652 | 0 |
| `cd /home/newuser/projects/multicall
python3 -m pytest tests/ -q --no-cov 2>&1 \| tail -20` | 2 | 500 | 0 |
| `cd /home/newuser/projects/multicall
python3 -m pytest tests/ 2>&1 \| grep -A 14 "Name "` | 2 | 456 | 0 |
| `bash ./multi-exec.sh --timeout 600 --cmd 'id=tests :: python3 -m pytest tests/ -q' --cmd 'id=ex :: bash ./m...` | 2 | 413 | 0 |
| `rule_pytest_tmp=$(mktemp -d /tmp/kilo/multi-cli-rule-tests.XXXXXX) && env PYTHONDONTWRITEBYTECODE=1 MULTI_C...` | 2 | 388 | 0 |
| `bash ./multi-exec.sh --timeout 300 --cmd 'id=store :: PYTHONPATH=$PWD python3 -m pytest tests/test_store.py...` | 2 | 195 | 0 |
| `cd /home/newuser/projects/multicall
python3 -m pytest tests/ 2>&1 \| tail -6` | 2 | 162 | 0 |
| `cd /home/newuser/projects/multicall
python3 -m pytest tests/ -q --no-cov 2>&1 \| tail -12` | 2 | 140 | 0 |
| `cd /home/newuser/projects/multicall && for f in multi_cli/hints.py multi_cli/hooks.py multi_cli/symbols.py ...` | 1 | 7,634 | 0 |
| `ls -la /home/newuser/projects/multicall/cli-results/2026-12-09/ 2>/dev/null; ls /home/newuser/projects/mult...` | 1 | 7,163 | 0 |
| `cd /home/newuser/projects/multicall && cat plan/04-tests-lint.md plan/05-build-ops.md plan/06-integration-m...` | 1 | 6,839 | 0 |
| `cd /home/newuser/projects/multicall && head -80 plan/07-implementation.md && echo "===CHECKLIST===" && head...` | 1 | 6,762 | 0 |
| `cd /home/newuser/projects/multicall && cat plan/01-engine-generic.md plan/02-git.md plan/03-search-read.md` | 1 | 6,473 | 0 |
| `cd /home/newuser/projects/multicall && head -120 README.md && echo "=====CHANGELOG=====" && head -60 CHANGE...` | 1 | 5,699 | 0 |
