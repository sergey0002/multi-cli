# Статистика команд из истории Kilo

- БД: `/home/newuser/.local/share/kilo/kilo.db`
- Окно: ... — ... (UTC)
- Сессий: 897; вызовов с командой: 47869; семейств: 701
- Отфильтровано шума (патчи/heredoc/inline-код): 15603 из 63472
- Токены вывода (оценка bytes//4): 28,381,705; символов: 101,534,056
- Ошибок: 242 (0.5%); пустых выводов: 271 (0.6%)

## Топ семейств по токенам вывода

| # | Семейство | Вызовов | Уник. команд | Уник. атр. наборов | Ошибки, % | Пустые, % | Токены | Доля, % | p50 | p95 | max |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | `cd` | 15771 | 14072 | 5961 | 0.3 | 0.3 | 9,022,002 | 31.8 | 257 | 2064 | 12876 |
| 2 | `sed` | 4130 | 3766 | 368 | 0.0 | 0.0 | 4,571,625 | 16.1 | 849 | 2805 | 12766 |
| 3 | `grep` | 5184 | 4762 | 1800 | 0.4 | 0.4 | 2,749,975 | 9.7 | 275 | 1727 | 12824 |
| 4 | `rg` | 2039 | 1880 | 799 | 0.2 | 0.2 | 1,503,081 | 5.3 | 339 | 2403 | 12823 |
| 5 | `multi-exec.sh` | 595 | 565 | 78 | 0.3 | 0.3 | 1,153,178 | 4.1 | 411 | 6445 | 12749 |
| 6 | `ls` | 2831 | 2491 | 1357 | 2.7 | 2.8 | 1,006,768 | 3.5 | 156 | 1248 | 12813 |
| 7 | `cat` | 823 | 750 | 253 | 0.1 | 0.1 | 901,409 | 3.2 | 673 | 3777 | 11750 |
| 8 | `git diff` | 652 | 463 | 205 | 0.6 | 0.6 | 801,260 | 2.8 | 307 | 4701 | 12830 |
| 9 | `git show` | 629 | 482 | 227 | 0.0 | 0.0 | 620,320 | 2.2 | 512 | 3291 | 12829 |
| 10 | `echo` | 631 | 584 | 486 | 0.2 | 0.2 | 401,742 | 1.4 | 336 | 2313 | 8010 |
| 11 | `git log` | 517 | 464 | 384 | 0.0 | 0.0 | 282,952 | 1.0 | 229 | 1761 | 12827 |
| 12 | `find` | 536 | 478 | 364 | 3.2 | 3.2 | 238,260 | 0.8 | 111 | 1485 | 12830 |
| 13 | `python3 harness_mirror.py` | 307 | 159 | 88 | 0.0 | 0.0 | 199,665 | 0.7 | 53 | 4330 | 12830 |
| 14 | `for f` | 186 | 169 | 92 | 0.0 | 0.0 | 190,000 | 0.7 | 214 | 4499 | 12020 |
| 15 | `php` | 480 | 389 | 222 | 1.2 | 1.2 | 178,989 | 0.6 | 83 | 1168 | 12815 |
| 16 | `python3 doc_script.py` | 124 | 59 | 27 | 0.0 | 0.0 | 170,152 | 0.6 | 864 | 8305 | 8706 |
| 17 | `git status` | 1031 | 440 | 370 | 0.2 | 0.2 | 169,456 | 0.6 | 60 | 580 | 9563 |
| 18 | `git` | 164 | 149 | 108 | 3.7 | 3.7 | 168,007 | 0.6 | 161 | 3625 | 12830 |
| 19 | `docker exec` | 790 | 717 | 296 | 0.0 | 0.0 | 165,450 | 0.6 | 71 | 804 | 11763 |
| 20 | `python3 -m unittest` | 247 | 137 | 68 | 0.8 | 0.8 | 164,324 | 0.6 | 237 | 3127 | 7351 |
| 21 | `git grep` | 235 | 165 | 65 | 1.7 | 1.7 | 163,960 | 0.6 | 347 | 2157 | 12812 |
| 22 | `wc` | 272 | 235 | 70 | 0.4 | 0.4 | 159,001 | 0.6 | 143 | 2409 | 5199 |
| 23 | `python3 jsondoc.py` | 590 | 489 | 286 | 0.2 | 0.2 | 151,562 | 0.5 | 139 | 824 | 5813 |
| 24 | `sync-agent-views.sh` | 239 | 118 | 82 | 0.0 | 0.0 | 136,706 | 0.5 | 264 | 3322 | 3543 |
| 25 | `head` | 188 | 167 | 112 | 0.0 | 0.0 | 130,604 | 0.5 | 416 | 2151 | 7500 |
| 26 | `task-test.sh` | 93 | 82 | 50 | 1.1 | 2.2 | 126,614 | 0.4 | 236 | 10732 | 12829 |
| 27 | `pwsh` | 337 | 285 | 164 | 0.0 | 0.0 | 107,924 | 0.4 | 187 | 914 | 6096 |
| 28 | `git blame` | 108 | 90 | 29 | 0.0 | 0.0 | 97,998 | 0.3 | 601 | 2857 | 5082 |
| 29 | `powershell` | 210 | 177 | 79 | 0.5 | 0.5 | 91,261 | 0.3 | 193 | 1091 | 7611 |
| 30 | `ps` | 83 | 79 | 67 | 0.0 | 0.0 | 91,062 | 0.3 | 167 | 8768 | 12783 |
| 31 | `curl` | 410 | 326 | 241 | 0.0 | 0.0 | 85,535 | 0.3 | 31 | 912 | 12830 |
| 32 | `node --test` | 87 | 58 | 25 | 1.1 | 1.1 | 84,804 | 0.3 | 317 | 5142 | 12818 |
| 33 | `tail` | 154 | 136 | 73 | 0.0 | 0.0 | 80,542 | 0.3 | 382 | 1485 | 5268 |
| 34 | `python3 __main__.py` | 229 | 178 | 105 | 0.0 | 0.0 | 74,557 | 0.3 | 157 | 940 | 12821 |
| 35 | `python3 validate_rules.py` | 37 | 13 | 8 | 0.0 | 0.0 | 63,326 | 0.2 | 1785 | 1941 | 2075 |
| 36 | `strings` | 27 | 27 | 21 | 0.0 | 0.0 | 60,626 | 0.2 | 688 | 8390 | 12521 |
| 37 | `timeout` | 299 | 276 | 214 | 0.7 | 1.7 | 59,269 | 0.2 | 84 | 668 | 2863 |
| 38 | `rm` | 171 | 145 | 88 | 1.2 | 1.2 | 59,115 | 0.2 | 24 | 659 | 12829 |
| 39 | `multi-search.sh` | 57 | 57 | 32 | 0.0 | 0.0 | 52,295 | 0.2 | 401 | 3144 | 6097 |
| 40 | `docker run` | 131 | 118 | 85 | 0.0 | 0.8 | 52,129 | 0.2 | 81 | 1570 | 9696 |
| 41 | `for n` | 50 | 42 | 26 | 0.0 | 0.0 | 50,674 | 0.2 | 422 | 4246 | 6289 |
| 42 | `python3 harness_cli.py` | 108 | 23 | 20 | 0.9 | 0.9 | 49,825 | 0.2 | 474 | 659 | 847 |
| 43 | `python3 -m json.tool` | 63 | 47 | 18 | 0.0 | 0.0 | 44,082 | 0.2 | 2 | 2527 | 12808 |
| 44 | `docker compose` | 53 | 37 | 32 | 0.0 | 0.0 | 43,245 | 0.2 | 91 | 3211 | 10725 |
| 45 | `python3 validate_docs.py` | 99 | 43 | 30 | 0.0 | 0.0 | 42,507 | 0.1 | 185 | 344 | 12817 |
| 46 | `diff` | 28 | 27 | 17 | 0.0 | 0.0 | 40,944 | 0.1 | 212 | 8952 | 12815 |
| 47 | `docker logs` | 44 | 38 | 25 | 0.0 | 0.0 | 40,790 | 0.1 | 476 | 2107 | 7496 |
| 48 | `python3 query_audits.py` | 54 | 44 | 31 | 0.0 | 0.0 | 39,416 | 0.1 | 166 | 810 | 12827 |
| 49 | `powershell.exe` | 158 | 118 | 37 | 0.0 | 3.2 | 34,076 | 0.1 | 82 | 838 | 2250 |
| 50 | `python3 check-docs.py` | 8 | 3 | 1 | 0.0 | 0.0 | 33,293 | 0.1 | 4595 | 7417 | 7417 |
| 51 | `for id` | 8 | 6 | 5 | 0.0 | 0.0 | 32,444 | 0.1 | 4773 | 12822 | 12822 |
| 52 | `docker ps` | 166 | 147 | 95 | 0.0 | 0.0 | 31,598 | 0.1 | 102 | 640 | 2060 |
| 53 | `python3 test_sync_views.py` | 32 | 11 | 8 | 0.0 | 0.0 | 27,023 | 0.1 | 874 | 1895 | 2122 |
| 54 | `export` | 93 | 85 | 63 | 0.0 | 0.0 | 26,196 | 0.1 | 131 | 818 | 1898 |
| 55 | `ss` | 89 | 83 | 53 | 0.0 | 0.0 | 24,904 | 0.1 | 64 | 2274 | 3360 |
| 56 | `git branch` | 129 | 115 | 104 | 0.0 | 0.0 | 24,714 | 0.1 | 95 | 591 | 2995 |
| 57 | `python3` | 78 | 54 | 32 | 1.3 | 1.3 | 24,255 | 0.1 | 92 | 1587 | 2192 |
| 58 | `todoc skills` | 3 | 3 | 3 | 0.0 | 0.0 | 23,162 | 0.1 | 9250 | 12761 | 12761 |
| 59 | `python3 verify_parity.py` | 54 | 35 | 30 | 0.0 | 0.0 | 22,075 | 0.1 | 100 | 569 | 12814 |
| 60 | `mkdir` | 141 | 139 | 58 | 2.1 | 2.1 | 21,420 | 0.1 | 11 | 386 | 8413 |
| 61 | `codebase-memory-mcp cli` | 31 | 28 | 24 | 3.2 | 3.2 | 20,793 | 0.1 | 345 | 1625 | 5176 |
| 62 | `systemctl` | 71 | 66 | 53 | 0.0 | 0.0 | 20,776 | 0.1 | 144 | 1061 | 2416 |
| 63 | `nl` | 15 | 15 | 4 | 0.0 | 0.0 | 20,396 | 0.1 | 720 | 4664 | 6338 |
| 64 | `sleep` | 143 | 131 | 92 | 1.4 | 1.4 | 19,381 | 0.1 | 46 | 509 | 2128 |
| 65 | `for c` | 39 | 33 | 31 | 0.0 | 0.0 | 19,270 | 0.1 | 278 | 1598 | 1841 |
| 66 | `docker image` | 19 | 18 | 13 | 0.0 | 0.0 | 18,917 | 0.1 | 92 | 2240 | 12735 |
| 67 | `for d` | 48 | 44 | 41 | 0.0 | 0.0 | 18,618 | 0.1 | 123 | 1741 | 4072 |
| 68 | `du` | 114 | 105 | 69 | 0.0 | 0.0 | 17,742 | 0.1 | 100 | 435 | 1478 |
| 69 | `git checkout` | 42 | 40 | 32 | 0.0 | 0.0 | 17,315 | 0.1 | 54 | 303 | 12818 |
| 70 | `git pull` | 8 | 7 | 3 | 0.0 | 0.0 | 17,159 | 0.1 | 211 | 12829 | 12829 |
| 71 | `python3 validate_registry.py` | 68 | 18 | 13 | 0.0 | 0.0 | 16,142 | 0.1 | 44 | 1398 | 2116 |
| 72 | `todoc docs` | 10 | 10 | 8 | 0.0 | 0.0 | 16,142 | 0.1 | 1149 | 5834 | 5834 |
| 73 | `check-tests.sh` | 18 | 15 | 12 | 0.0 | 0.0 | 14,924 | 0.1 | 556 | 4224 | 4335 |
| 74 | `bash` | 25 | 20 | 11 | 4.0 | 4.0 | 14,771 | 0.1 | 2 | 1249 | 12700 |
| 75 | `git add` | 85 | 82 | 27 | 0.0 | 0.0 | 14,180 | 0.0 | 79 | 687 | 3089 |
| 76 | `find tests` | 13 | 13 | 13 | 0.0 | 0.0 | 13,835 | 0.0 | 215 | 1287 | 10406 |
| 77 | `cp` | 70 | 62 | 37 | 0.0 | 0.0 | 13,821 | 0.0 | 26 | 813 | 2604 |
| 78 | `for s` | 19 | 18 | 13 | 0.0 | 0.0 | 13,691 | 0.0 | 190 | 2161 | 4527 |
| 79 | `python test_codeprism_serve.py` | 7 | 3 | 3 | 14.3 | 14.3 | 13,350 | 0.0 | 2676 | 2679 | 2679 |
| 80 | `docker inspect` | 91 | 89 | 52 | 0.0 | 0.0 | 13,213 | 0.0 | 66 | 584 | 1445 |
| 81 | `python3 gates.py` | 23 | 21 | 16 | 0.0 | 0.0 | 13,184 | 0.0 | 679 | 1081 | 1102 |
| 82 | `tar` | 2 | 2 | 2 | 0.0 | 0.0 | 12,843 | 0.0 | 17 | 12826 | 12826 |
| 83 | `ps auxww` | 1 | 1 | 1 | 0.0 | 0.0 | 12,824 | 0.0 | 12824 | 12824 | 12824 |
| 84 | `node .cursor/scripts/test-mcp-servers.mjs` | 45 | 21 | 18 | 0.0 | 0.0 | 12,496 | 0.0 | 240 | 556 | 572 |
| 85 | `python3 business_analyst.py` | 71 | 47 | 21 | 0.0 | 0.0 | 12,115 | 0.0 | 36 | 314 | 3629 |
| 86 | `python3 task-identity.py` | 56 | 28 | 10 | 0.0 | 0.0 | 11,979 | 0.0 | 231 | 303 | 303 |
| 87 | `python3 rebuild-routers.py` | 34 | 32 | 28 | 0.0 | 0.0 | 11,023 | 0.0 | 43 | 2022 | 2924 |
| 88 | `node -e` | 15 | 15 | 3 | 0.0 | 0.0 | 10,978 | 0.0 | 79 | 1785 | 6654 |
| 89 | `python3 workflow_contract.py` | 20 | 8 | 6 | 0.0 | 0.0 | 10,836 | 0.0 | 796 | 867 | 904 |
| 90 | `git ls-tree` | 33 | 24 | 20 | 0.0 | 0.0 | 10,354 | 0.0 | 271 | 994 | 1136 |
| 91 | `git ls-files` | 61 | 46 | 35 | 3.3 | 3.3 | 10,202 | 0.0 | 52 | 479 | 1087 |
| 92 | `node .agents/skills/harness-router/children/mcp-audit/scripts/test-mcp-servers.mjs` | 38 | 19 | 15 | 0.0 | 0.0 | 9,609 | 0.0 | 228 | 630 | 654 |
| 93 | `ps aux` | 24 | 21 | 21 | 0.0 | 0.0 | 9,447 | 0.0 | 156 | 1660 | 2775 |
| 94 | `python3 validate_model.py` | 26 | 13 | 12 | 0.0 | 0.0 | 9,314 | 0.0 | 199 | 2599 | 2620 |
| 95 | `sha256sum` | 59 | 53 | 7 | 0.0 | 0.0 | 9,218 | 0.0 | 121 | 474 | 929 |
| 96 | `-v pwsh` | 31 | 24 | 12 | 0.0 | 0.0 | 8,745 | 0.0 | 17 | 314 | 3853 |
| 97 | `pidstat` | 2 | 2 | 2 | 0.0 | 0.0 | 8,380 | 0.0 | 11 | 8369 | 8369 |
| 98 | `df` | 37 | 29 | 26 | 0.0 | 0.0 | 8,023 | 0.0 | 88 | 684 | 1274 |
| 99 | `python3 validate_skills.py` | 57 | 36 | 29 | 0.0 | 0.0 | 7,912 | 0.0 | 81 | 306 | 1771 |
| 100 | `run.sh` | 29 | 13 | 12 | 0.0 | 0.0 | 7,871 | 0.0 | 54 | 1429 | 1429 |
| 101 | `todoc types` | 6 | 6 | 4 | 0.0 | 0.0 | 7,807 | 0.0 | 872 | 2757 | 2757 |
| 102 | `git stash` | 10 | 10 | 10 | 0.0 | 0.0 | 7,716 | 0.0 | 107 | 6481 | 6481 |
| 103 | `git check-ignore` | 64 | 58 | 42 | 4.7 | 4.7 | 7,604 | 0.0 | 48 | 793 | 970 |
| 104 | `docker system` | 16 | 12 | 11 | 18.8 | 18.8 | 7,247 | 0.0 | 134 | 1169 | 2251 |
| 105 | `git fetch` | 69 | 60 | 54 | 0.0 | 0.0 | 7,048 | 0.0 | 56 | 326 | 708 |
| 106 | `for skill` | 1 | 1 | 1 | 0.0 | 0.0 | 6,992 | 0.0 | 6992 | 6992 | 6992 |
| 107 | `chown` | 4 | 3 | 1 | 0.0 | 0.0 | 6,912 | 0.0 | 11 | 6879 | 6879 |
| 108 | `chmod` | 31 | 28 | 20 | 0.0 | 0.0 | 6,794 | 0.0 | 36 | 1273 | 1440 |
| 109 | `python3 verify_final2.py` | 1 | 1 | 1 | 0.0 | 0.0 | 6,776 | 0.0 | 6776 | 6776 | 6776 |
| 110 | `python3 verify_final3.py` | 1 | 1 | 1 | 0.0 | 0.0 | 6,710 | 0.0 | 6710 | 6710 | 6710 |
| 111 | `docker build` | 15 | 14 | 11 | 0.0 | 0.0 | 6,694 | 0.0 | 341 | 1233 | 1233 |
| 112 | `phpunit` | 5 | 5 | 5 | 0.0 | 0.0 | 6,560 | 0.0 | 234 | 5624 | 5624 |
| 113 | `python3 generate_report.py` | 45 | 27 | 24 | 0.0 | 0.0 | 6,498 | 0.0 | 63 | 342 | 754 |
| 114 | `python3 static-on-diff.py` | 11 | 11 | 10 | 0.0 | 0.0 | 6,465 | 0.0 | 200 | 4606 | 4606 |
| 115 | `archive-v0` | 8 | 8 | 8 | 0.0 | 0.0 | 6,172 | 0.0 | 857 | 1836 | 1836 |
| 116 | `python3 doc_mcp.py` | 19 | 8 | 6 | 0.0 | 0.0 | 6,132 | 0.0 | 3 | 844 | 1005 |
| 117 | `for r` | 8 | 8 | 8 | 0.0 | 0.0 | 5,897 | 0.0 | 685 | 3232 | 3232 |
| 118 | `python3 debug-page.py` | 7 | 7 | 5 | 0.0 | 0.0 | 5,774 | 0.0 | 1162 | 1443 | 1443 |
| 119 | `for p` | 31 | 28 | 27 | 0.0 | 0.0 | 5,663 | 0.0 | 55 | 620 | 1713 |
| 120 | `node --check` | 31 | 28 | 11 | 0.0 | 0.0 | 5,566 | 0.0 | 4 | 742 | 1086 |
| 121 | `git push` | 72 | 53 | 26 | 0.0 | 0.0 | 5,552 | 0.0 | 91 | 140 | 329 |
| 122 | `todoc` | 10 | 10 | 10 | 0.0 | 0.0 | 5,434 | 0.0 | 242 | 1920 | 1920 |
| 123 | `git rev-parse` | 47 | 41 | 36 | 4.3 | 4.3 | 5,374 | 0.0 | 32 | 488 | 1164 |
| 124 | `git ls-remote` | 54 | 49 | 29 | 0.0 | 0.0 | 5,356 | 0.0 | 48 | 336 | 560 |
| 125 | `pgrep` | 12 | 11 | 10 | 0.0 | 0.0 | 5,173 | 0.0 | 235 | 706 | 2471 |
| 126 | `merge-tree` | 4 | 4 | 3 | 0.0 | 0.0 | 5,143 | 0.0 | 1617 | 3283 | 3283 |
| 127 | `git merge` | 7 | 7 | 7 | 0.0 | 0.0 | 4,998 | 0.0 | 246 | 2686 | 2686 |
| 128 | `omp` | 1 | 1 | 1 | 0.0 | 0.0 | 4,891 | 0.0 | 4891 | 4891 | 4891 |
| 129 | `codegraph` | 7 | 5 | 4 | 0.0 | 0.0 | 4,806 | 0.0 | 679 | 859 | 859 |
| 130 | `git commit` | 20 | 19 | 12 | 0.0 | 0.0 | 4,778 | 0.0 | 94 | 868 | 1780 |
| 131 | `journalctl` | 10 | 10 | 9 | 0.0 | 0.0 | 4,740 | 0.0 | 425 | 1334 | 1334 |
| 132 | `for q` | 5 | 3 | 3 | 0.0 | 0.0 | 4,685 | 0.0 | 398 | 1847 | 1847 |
| 133 | `раунд` | 2 | 2 | 1 | 0.0 | 0.0 | 4,424 | 0.0 | 1248 | 3176 | 3176 |
| 134 | `for i` | 24 | 23 | 21 | 0.0 | 0.0 | 4,417 | 0.0 | 36 | 559 | 2500 |
| 135 | `check-tests.sh;` | 1 | 1 | 1 | 0.0 | 0.0 | 4,226 | 0.0 | 4226 | 4226 | 4226 |
| 136 | `stat` | 32 | 31 | 16 | 0.0 | 0.0 | 4,182 | 0.0 | 120 | 250 | 341 |
| 137 | `echo newuser` | 55 | 50 | 34 | 0.0 | 0.0 | 4,159 | 0.0 | 27 | 285 | 675 |
| 138 | `php-docker.sh` | 15 | 13 | 5 | 0.0 | 0.0 | 4,022 | 0.0 | 194 | 207 | 1401 |
| 139 | `wsl.exe` | 35 | 25 | 24 | 0.0 | 17.1 | 4,011 | 0.0 | 34 | 472 | 793 |
| 140 | `python3 validate_plan.py` | 34 | 22 | 13 | 0.0 | 0.0 | 3,888 | 0.0 | 84 | 241 | 250 |
| 141 | `python silero_v5_test.py` | 1 | 1 | 1 | 0.0 | 0.0 | 3,874 | 0.0 | 3874 | 3874 | 3874 |
| 142 | `` | 6 | 6 | 6 | 0.0 | 0.0 | 3,853 | 0.0 | 676 | 1227 | 1227 |
| 143 | `-d` | 9 | 8 | 8 | 0.0 | 0.0 | 3,824 | 0.0 | 194 | 1935 | 1935 |
| 144 | `which` | 28 | 28 | 28 | 0.0 | 0.0 | 3,737 | 0.0 | 47 | 484 | 1165 |
| 145 | `docker images` | 36 | 31 | 25 | 0.0 | 0.0 | 3,720 | 0.0 | 59 | 344 | 575 |
| 146 | `-v` | 30 | 28 | 21 | 0.0 | 0.0 | 3,700 | 0.0 | 22 | 527 | 1057 |
| 147 | `systemctl status` | 6 | 6 | 5 | 0.0 | 0.0 | 3,674 | 0.0 | 297 | 1278 | 1278 |
| 148 | `set` | 43 | 37 | 29 | 0.0 | 0.0 | 3,576 | 0.0 | 36 | 301 | 922 |
| 149 | `phpstan-task.sh` | 19 | 16 | 10 | 0.0 | 0.0 | 3,572 | 0.0 | 162 | 432 | 440 |
| 150 | `todoc records` | 5 | 5 | 3 | 0.0 | 0.0 | 3,546 | 0.0 | 563 | 1189 | 1189 |
| 151 | `python3 hermes-i18n-analyze.py` | 1 | 1 | 1 | 0.0 | 0.0 | 3,540 | 0.0 | 3540 | 3540 | 3540 |
| 152 | `cmd.exe` | 19 | 14 | 10 | 0.0 | 0.0 | 3,536 | 0.0 | 158 | 450 | 450 |
| 153 | `which pwsh` | 39 | 37 | 16 | 0.0 | 0.0 | 3,495 | 0.0 | 25 | 319 | 951 |
| 154 | `git merge-base` | 23 | 20 | 17 | 8.7 | 8.7 | 3,469 | 0.0 | 39 | 451 | 1266 |
| 155 | `for u` | 40 | 36 | 20 | 0.0 | 0.0 | 3,397 | 0.0 | 61 | 163 | 760 |
| 156 | `audit` | 1 | 1 | 1 | 0.0 | 0.0 | 3,244 | 0.0 | 3244 | 3244 | 3244 |
| 157 | `printf` | 22 | 21 | 15 | 0.0 | 0.0 | 3,187 | 0.0 | 24 | 467 | 1485 |
| 158 | `setsid` | 7 | 7 | 6 | 0.0 | 0.0 | 3,185 | 0.0 | 379 | 1230 | 1230 |
| 159 | `python codeprism_isolation_check.py` | 4 | 1 | 1 | 0.0 | 0.0 | 3,154 | 0.0 | 696 | 2290 | 2290 |
| 160 | `python full_comparison.py` | 1 | 1 | 1 | 0.0 | 0.0 | 3,121 | 0.0 | 3121 | 3121 | 3121 |
| 161 | `for dir` | 1 | 1 | 1 | 0.0 | 0.0 | 3,057 | 0.0 | 3057 | 3057 | 3057 |
| 162 | `jdocmunch-mcp.sh` | 48 | 41 | 22 | 0.0 | 4.2 | 3,056 | 0.0 | 57 | 193 | 343 |
| 163 | `python3 collect-shots.py` | 28 | 26 | 12 | 0.0 | 0.0 | 3,034 | 0.0 | 46 | 308 | 623 |
| 164 | `-t` | 11 | 11 | 10 | 0.0 | 0.0 | 2,980 | 0.0 | 113 | 1104 | 1104 |
| 165 | `python -m todoc` | 10 | 10 | 10 | 0.0 | 0.0 | 2,965 | 0.0 | 221 | 812 | 812 |
| 166 | `python` | 6 | 6 | 4 | 0.0 | 0.0 | 2,965 | 0.0 | 64 | 2676 | 2676 |
| 167 | `find data` | 1 | 1 | 1 | 0.0 | 0.0 | 2,859 | 0.0 | 2859 | 2859 | 2859 |
| 168 | `free` | 14 | 11 | 11 | 0.0 | 0.0 | 2,841 | 0.0 | 88 | 430 | 1157 |
| 169 | `codegraph query` | 6 | 3 | 3 | 0.0 | 0.0 | 2,840 | 0.0 | 617 | 708 | 708 |
| 170 | `python3 run_hm_tests.py` | 14 | 9 | 8 | 0.0 | 0.0 | 2,836 | 0.0 | 48 | 604 | 604 |
| 171 | `git reflog` | 6 | 6 | 6 | 0.0 | 0.0 | 2,812 | 0.0 | 352 | 986 | 986 |
| 172 | `uvx` | 11 | 8 | 8 | 0.0 | 0.0 | 2,786 | 0.0 | 52 | 1397 | 1397 |
| 173 | `python3 business_store.py` | 11 | 9 | 6 | 0.0 | 0.0 | 2,752 | 0.0 | 382 | 402 | 402 |
| 174 | `python3 remove_skill.py` | 2 | 2 | 2 | 0.0 | 0.0 | 2,751 | 0.0 | 1355 | 1396 | 1396 |
| 175 | `python3 task-analytics.py` | 42 | 38 | 18 | 0.0 | 0.0 | 2,703 | 0.0 | 30 | 257 | 745 |
| 176 | `python3 run-phpunit.py` | 4 | 4 | 3 | 0.0 | 0.0 | 2,684 | 0.0 | 346 | 1816 | 1816 |
| 177 | `запускай` | 1 | 1 | 1 | 0.0 | 0.0 | 2,654 | 0.0 | 2654 | 2654 | 2654 |
| 178 | `for repo` | 2 | 1 | 1 | 0.0 | 0.0 | 2,620 | 0.0 | 1310 | 1310 | 1310 |
| 179 | `python3 qa-lint.py` | 2 | 2 | 2 | 0.0 | 0.0 | 2,560 | 0.0 | 1227 | 1333 | 1333 |
| 180 | `git rebase` | 5 | 4 | 2 | 0.0 | 0.0 | 2,547 | 0.0 | 101 | 1828 | 1828 |
| 181 | `python3 onboard-project.py` | 6 | 3 | 3 | 0.0 | 0.0 | 2,532 | 0.0 | 365 | 576 | 576 |
| 182 | `lsof` | 2 | 2 | 2 | 0.0 | 0.0 | 2,509 | 0.0 | 657 | 1852 | 1852 |
| 183 | `python3 check-doc-text.py` | 24 | 13 | 13 | 0.0 | 0.0 | 2,480 | 0.0 | 66 | 276 | 276 |
| 184 | `prettier` | 6 | 5 | 3 | 0.0 | 0.0 | 2,418 | 0.0 | 5 | 1360 | 1360 |
| 185 | `python3 check-links.py` | 40 | 31 | 27 | 0.0 | 0.0 | 2,351 | 0.0 | 12 | 298 | 495 |
| 186 | `start-chromedriver-wsl.sh` | 19 | 12 | 9 | 0.0 | 0.0 | 2,286 | 0.0 | 139 | 166 | 208 |
| 187 | `smoke.sh` | 8 | 4 | 4 | 0.0 | 0.0 | 2,284 | 0.0 | 373 | 411 | 411 |
| 188 | `serena project` | 2 | 2 | 2 | 0.0 | 0.0 | 2,207 | 0.0 | 47 | 2160 | 2160 |
| 189 | `git cat-file` | 3 | 2 | 2 | 0.0 | 0.0 | 2,198 | 0.0 | 973 | 973 | 973 |
| 190 | `python silero_test.py` | 7 | 2 | 1 | 0.0 | 0.0 | 2,180 | 0.0 | 247 | 1051 | 1051 |
| 191 | `$(find` | 3 | 3 | 3 | 0.0 | 0.0 | 2,168 | 0.0 | 225 | 1907 | 1907 |
| 192 | `uv pip` | 11 | 11 | 6 | 0.0 | 0.0 | 2,166 | 0.0 | 119 | 956 | 956 |
| 193 | `verify` | 2 | 2 | 1 | 50.0 | 50.0 | 2,081 | 0.0 | 0 | 2081 | 2081 |
| 194 | `for file` | 10 | 8 | 3 | 0.0 | 0.0 | 2,079 | 0.0 | 105 | 819 | 819 |
| 195 | `python3 hermes-i18n-proper.py` | 1 | 1 | 1 | 0.0 | 0.0 | 2,006 | 0.0 | 2006 | 2006 | 2006 |
| 196 | `vllm-sr serve` | 1 | 1 | 1 | 0.0 | 0.0 | 1,992 | 0.0 | 1992 | 1992 | 1992 |
| 197 | `jdocmunch-mcp` | 4 | 4 | 4 | 0.0 | 0.0 | 1,981 | 0.0 | 639 | 742 | 742 |
| 198 | `python3 generate-dsh-config.py` | 14 | 8 | 6 | 7.1 | 7.1 | 1,946 | 0.0 | 80 | 185 | 744 |
| 199 | `codebase-memory-mcp` | 5 | 5 | 5 | 0.0 | 0.0 | 1,924 | 0.0 | 361 | 741 | 741 |
| 200 | `test` | 28 | 26 | 20 | 3.6 | 3.6 | 1,920 | 0.0 | 9 | 342 | 620 |

## Топ наборов атрибутов (крупные вызовы ≥ 1000 токенов)

| Семейство | Атрибуты | Вызовов | Уник. команд | Токены |
|---|---|---:|---:|---:|
| `sed` | `-n` | 3265 | 2959 | 3,755,126 |
| `cd` | `-n` | 3732 | 3276 | 3,238,124 |
| `multi-exec.sh` | `--read --truncate` | 132 | 116 | 470,496 |
| `cat` | `—` | 323 | 295 | 459,496 |
| `cd` | `—` | 440 | 383 | 391,543 |
| `git diff` | `--` | 124 | 104 | 291,108 |
| `grep` | `-n` | 679 | 611 | 202,256 |
| `ls` | `-la` | 544 | 422 | 196,168 |
| `multi-exec.sh` | `--max-output --read --truncate` | 26 | 26 | 171,506 |
| `sed` | `---; -n` | 160 | 148 | 170,135 |
| `cd` | `-20 -n` | 326 | 294 | 147,463 |
| `cd` | `-40 -n` | 190 | 172 | 142,179 |
| `git show` | `—` | 35 | 31 | 118,165 |
| `cat` | `-n` | 70 | 65 | 114,531 |
| `python3 harness_mirror.py` | `--skill` | 11 | 8 | 111,497 |
| `python3 -m unittest` | `-m -s -v` | 60 | 18 | 108,781 |
| `cd` | `---; -n` | 114 | 107 | 103,101 |
| `multi-exec.sh` | `--read --truncate -c` | 33 | 33 | 102,790 |
| `git diff` | `-- --unified` | 11 | 6 | 92,020 |
| `grep` | `-A -n` | 155 | 126 | 88,417 |
| `cd` | `-30 -n` | 181 | 155 | 87,515 |
| `git show` | `-n` | 126 | 69 | 86,971 |
| `cd` | `-A -n` | 148 | 140 | 77,942 |
| `rg` | `-n` | 176 | 163 | 77,486 |
| `for f` | `—` | 27 | 24 | 76,664 |
| `sync-agent-views.sh` | `—` | 28 | 5 | 73,925 |
| `cd` | `-ba -n` | 45 | 45 | 73,027 |
| `grep` | `-60 -n` | 89 | 84 | 70,375 |
| `cd` | `-60 -n` | 74 | 62 | 69,928 |
| `cd` | `-80 -n` | 47 | 42 | 69,280 |
| `multi-exec.sh` | `--read` | 17 | 11 | 68,107 |
| `python3 doc_script.py` | `--audit` | 12 | 3 | 68,056 |
| `grep` | `-40 -n` | 161 | 150 | 66,269 |
| `git grep` | `-- -nE` | 37 | 25 | 66,196 |
| `multi-exec.sh` | `--cmd --max-output --read --truncate` | 11 | 11 | 63,955 |
| `echo` | `-n` | 41 | 36 | 63,052 |
| `rg` | `-40 -n` | 99 | 89 | 60,113 |
| `grep` | `--include -40 -rn -v` | 20 | 19 | 57,193 |
| `rg` | `-30 -n` | 98 | 82 | 55,976 |
| `grep` | `-20 -rn` | 103 | 99 | 55,901 |
| `grep` | `--include -40 -rn` | 29 | 27 | 55,005 |
| `wc` | `-l -n` | 36 | 31 | 54,626 |
| `git` | `-- -c` | 13 | 11 | 54,067 |
| `git show` | `--` | 24 | 22 | 53,916 |
| `cd` | `-l -n` | 57 | 46 | 53,430 |
| `cd` | `-20; -n` | 75 | 70 | 53,306 |
| `sed` | `-40 -n` | 37 | 31 | 51,936 |
| `grep` | `-30 -n` | 116 | 109 | 50,528 |
| `for f` | `-n` | 21 | 21 | 50,513 |
| `cd` | `--` | 24 | 23 | 49,934 |
| `python3 validate_rules.py` | `--rules-dir --skills-dir` | 27 | 4 | 47,904 |
| `git blame` | `-- -L` | 42 | 36 | 46,252 |
| `rg` | `-20 -n` | 105 | 97 | 46,208 |
| `grep` | `-20 -n` | 171 | 157 | 45,699 |
| `python3 harness_cli.py` | `—` | 88 | 4 | 44,646 |
| `cd` | `-40; -n` | 31 | 25 | 44,074 |
| `grep` | `-80 -n` | 43 | 41 | 44,023 |
| `grep` | `-40 -rn` | 55 | 49 | 42,132 |
| `ls` | `-n` | 64 | 62 | 41,836 |
| `sed` | `-30 -n` | 33 | 30 | 41,672 |
| `cd` | `-60` | 45 | 38 | 41,328 |
| `docker exec` | `-lc` | 158 | 156 | 40,890 |
| `php` | `-c -d` | 8 | 7 | 39,378 |
| `grep` | `-20; -n` | 66 | 57 | 39,260 |
| `git log` | `--date --format -L` | 12 | 12 | 39,098 |
| `sed` | `-20 -n` | 49 | 46 | 38,344 |
| `ps` | `--sort -eo` | 4 | 4 | 38,263 |
| `python3 -m json.tool` | `-m` | 41 | 26 | 36,360 |
| `multi-exec.sh` | `--cmd --max-output --truncate` | 9 | 9 | 36,280 |
| `node --test` | `--test --test-concurrency --test-reporter` | 18 | 11 | 35,888 |
| `cd` | `-40` | 82 | 47 | 34,999 |
| `python3 doc_script.py` | `--audit -20` | 30 | 1 | 34,910 |
| `git diff` | `—` | 25 | 13 | 34,648 |
| `find` | `-type` | 10 | 9 | 34,632 |
| `git show` | `-ba` | 22 | 19 | 34,371 |
| `wc` | `---; -l -n` | 14 | 11 | 34,181 |
| `grep` | `-30 -rn` | 59 | 56 | 34,033 |
| `python3 validate_docs.py` | `—` | 54 | 2 | 33,863 |
| `git diff` | `-- -n` | 16 | 16 | 33,638 |
| `python3 check-docs.py` | `--mode` | 8 | 3 | 33,293 |
| `docker exec` | `-c` | 81 | 81 | 31,745 |
| `node --test` | `--test --test-concurrency` | 15 | 8 | 31,723 |
| `multi-exec.sh` | `--cmd` | 130 | 128 | 31,631 |
| `rg` | `-40; -n` | 24 | 18 | 31,266 |
| `grep` | `--include -20 -rn` | 56 | 54 | 30,816 |
| `diff` | `--exclude -ru` | 4 | 4 | 30,424 |
| `cd` | `-30 -rn` | 38 | 31 | 29,472 |
| `rm` | `-rf` | 37 | 26 | 29,424 |
| `grep` | `--include -30 -rn -v` | 27 | 24 | 29,280 |
| `git show` | `-ba -n` | 31 | 22 | 29,042 |
| `cd` | `--glob -40 -n` | 16 | 16 | 28,186 |
| `cd` | `-200` | 10 | 10 | 27,838 |
| `git show` | `-- --format --no-ext-diff --unified` | 3 | 3 | 27,726 |
| `python3 harness_mirror.py` | `—` | 86 | 15 | 27,182 |
| `rg` | `--no-heading -40 -S -n` | 17 | 17 | 26,976 |
| `cd` | `-20 -rn` | 78 | 76 | 26,919 |
| `rg` | `-20; -n` | 44 | 38 | 26,628 |
| `rg` | `-80 -n` | 16 | 14 | 26,188 |
| `task-test.sh` | `--group` | 5 | 5 | 26,096 |
| `git diff` | `-- -U3` | 3 | 2 | 25,908 |
| `cd` | `-40 -rn` | 22 | 22 | 25,802 |
| `python3 query_audits.py` | `--component` | 2 | 2 | 25,654 |
| `task-test.sh` | `--filter` | 2 | 1 | 25,636 |
| `git log` | `--all --no-walk --oneline --stat` | 2 | 1 | 25,616 |
| `rg` | `-40 -i -n` | 19 | 18 | 25,564 |
| `sed` | `-60 -n` | 15 | 13 | 25,389 |
| `git diff` | `-- --stat` | 24 | 23 | 25,311 |
| `cd` | `-20` | 82 | 63 | 25,249 |
| `cd` | `-30; -n` | 22 | 21 | 25,192 |
| `task-test.sh` | `--phase --skip-neighbors` | 6 | 3 | 25,105 |
| `python3 test_sync_views.py` | `—` | 21 | 4 | 25,041 |
| `ls` | `-la -n` | 23 | 21 | 24,972 |
| `rg` | `--glob -30 -n` | 17 | 14 | 24,947 |
| `ls` | `—` | 140 | 122 | 24,848 |
| `git diff` | `-- -U2` | 6 | 3 | 24,766 |
| `rg` | `--no-heading -n` | 8 | 8 | 24,745 |
| `cd` | `--read --truncate` | 7 | 7 | 24,345 |
| `git status` | `--branch --short` | 287 | 3 | 24,258 |
| `rg` | `-A -n` | 43 | 40 | 24,063 |
| `find` | `-name -type` | 28 | 23 | 23,841 |
| `task-test.sh` | `--filter --phase --skip-neighbors` | 4 | 2 | 23,143 |
| `cd` | `--glob -60 -n` | 16 | 16 | 22,948 |
| `cd` | `-80` | 25 | 18 | 22,387 |
| `cd` | `-20; -n -rn` | 10 | 10 | 22,349 |
| `ps` | `-eo` | 4 | 3 | 22,111 |
| `git status` | `—` | 41 | 4 | 22,039 |
| `git grep` | `-- -E -n` | 56 | 48 | 21,928 |
| `grep` | `--include -30 -rn` | 31 | 31 | 21,813 |
| `cat` | `---; -n` | 19 | 17 | 21,592 |
| `python3 harness_mirror.py` | `--all` | 3 | 2 | 21,265 |
| `python3 doc_script.py` | `--audit -30` | 13 | 1 | 21,089 |
| `cd` | `--include -40 -rn` | 12 | 11 | 21,026 |
| `cd` | `--include -40 -rn -v` | 11 | 11 | 20,979 |
| `grep` | `-80 -A -n` | 21 | 17 | 20,953 |
| `php` | `--core --fail-on-empty-test-suite --filter -d` | 34 | 13 | 20,937 |
| `grep` | `--include -20 -rn -v` | 31 | 31 | 20,747 |
| `docker logs` | `--tail` | 11 | 10 | 20,535 |
| `cd` | `-d` | 18 | 13 | 20,431 |
| `cd` | `--limit --query --root --type -m` | 7 | 7 | 20,427 |
| `rg` | `-30; -n` | 19 | 16 | 20,345 |
| `grep` | `-40 -i -n` | 12 | 8 | 19,991 |
| `grep` | `-n -nE` | 17 | 15 | 19,452 |
| `python3 -m unittest` | `-m -p -s -v` | 35 | 13 | 19,322 |
| `git diff` | `-- -U1` | 7 | 4 | 19,305 |
| `rg` | `-60 -i -n` | 11 | 11 | 19,101 |
| `git blame` | `-- -L -w` | 14 | 14 | 19,079 |
| `python3 jsondoc.py` | `--root --select --task` | 16 | 13 | 19,049 |
| `cd` | `-d -ln -n` | 2 | 1 | 18,938 |
| `grep` | `---; -40; -n` | 15 | 12 | 18,539 |
| `rg` | `-60 -n` | 33 | 31 | 18,496 |
| `grep` | `---; -n` | 41 | 38 | 18,400 |
| `rg` | `-80 -i -n` | 7 | 6 | 18,353 |
| `grep` | `-rn` | 52 | 51 | 18,054 |
| `grep` | `-30; -n` | 16 | 16 | 18,054 |
| `multi-exec.sh` | `--cmd --detail --timeout` | 15 | 15 | 17,936 |
| `cd` | `-50 -n` | 20 | 18 | 17,869 |
| `grep` | `-20 -40; -A -E -n` | 2 | 1 | 17,592 |
| `cd` | `-60 -A -n` | 28 | 24 | 17,412 |
| `powershell` | `-Action -ExecutionPolicy -File -NoProfile -TaskNumber` | 51 | 38 | 17,338 |
| `rg` | `--hidden --no-ignore -g -i -n -v` | 2 | 2 | 17,057 |
| `rg` | `--hidden -g -n` | 4 | 4 | 17,034 |
| `git diff` | `--stat` | 46 | 15 | 16,860 |
| `nl` | `-ba -n` | 10 | 10 | 16,803 |
| `multi-exec.sh` | `--read --truncate -400` | 5 | 5 | 16,784 |
| `cd` | `-120 -60 -viE` | 3 | 1 | 16,644 |
| `echo` | `-n -s` | 8 | 4 | 16,622 |
| `cd` | `-50` | 13 | 9 | 16,509 |
| `cd` | `-m -q` | 9 | 5 | 16,424 |
| `cd` | `-lc` | 63 | 63 | 16,393 |
| `cd` | `-30 -i -n` | 16 | 12 | 16,212 |
| `grep` | `-100 -n` | 10 | 10 | 16,201 |
| `cd` | `-25; -300 -E` | 5 | 1 | 15,985 |
| `multi-exec.sh` | `--read --truncate -200` | 5 | 5 | 15,795 |
| `cd` | `-40 -i -n` | 15 | 13 | 15,663 |
| `git diff` | `-- --no-ext-diff` | 2 | 1 | 15,382 |
| `for id` | `-n` | 2 | 2 | 15,128 |
| `rg` | `-S -n` | 9 | 9 | 15,096 |
| `ls` | `---; -la` | 44 | 41 | 14,662 |
| `grep` | `-50 -n` | 24 | 21 | 14,610 |
| `ps` | `--cols --sort -eo` | 2 | 2 | 14,563 |
| `grep` | `---; -20; -n` | 22 | 20 | 14,536 |
| `grep` | `-n -rn` | 36 | 36 | 14,444 |
| `multi-exec.sh` | `--read --truncate -160` | 4 | 4 | 14,338 |
| `for id` | `-f -n` | 3 | 1 | 14,319 |
| `cd` | `-la` | 48 | 41 | 14,265 |
| `rg` | `--glob -40 -n` | 24 | 22 | 14,155 |
| `for n` | `-n` | 6 | 6 | 14,081 |
| `rg` | `-20 -20; -n` | 11 | 10 | 14,077 |
| `cd` | `-m` | 18 | 18 | 14,063 |
| `find` | `-name` | 16 | 14 | 14,058 |
| `grep` | `-60 -A -n` | 24 | 23 | 14,044 |
| `cat` | `-120` | 7 | 7 | 14,015 |
| `cd` | `-300` | 3 | 3 | 13,988 |
| `ls` | `---; -n` | 13 | 13 | 13,957 |
| `cd` | `--budget --id --output --root -m` | 7 | 7 | 13,915 |
| `grep` | `-60; -n` | 10 | 10 | 13,598 |
| `php` | `--error-format -c -d` | 3 | 3 | 13,523 |
| `multi-exec.sh` | `--read --truncate -60` | 3 | 3 | 13,322 |
| `cd` | `-30` | 47 | 43 | 13,303 |
| `grep` | `-r` | 4 | 3 | 13,199 |

## Топ команд по повторам

| Команда | Вызовов | Токены всего | Ошибок |
|---|---:|---:|---:|
| `git status --short --branch` | 284 | 24,200 | 0 |
| `git status --short` | 158 | 8,518 | 0 |
| `PYTHONDONTWRITEBYTECODE=1 python3 .agents/skills/harness-router/children/harness-core/scripts/harness_cli.p...` | 76 | 39,369 | 0 |
| `git diff --check` | 52 | 3,461 | 0 |
| `python3 .agents/skills/harness-router/children/improvement/scripts/validate_docs.py` | 46 | 32,339 | 0 |
| `curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8099/` | 45 | 45 | 0 |
| `git status` | 38 | 21,960 | 0 |
| `python3 .agents/skills/harness-router/children/improvement/scripts/validate_registry.py` | 36 | 1,605 | 0 |
| `git diff --stat` | 32 | 4,421 | 0 |
| `bash .agents/skills/harness-router/children/environment-sync/scripts/sync-agent-views.sh 2>&1 \| tail -10` | 31 | 10,943 | 0 |
| `python3 .agents/skills/harness-router/children/mirror/scripts/harness_mirror.py build && python3 .agents/sk...` | 31 | 1,877 | 0 |
| `PYTHONDONTWRITEBYTECODE=1 python3 .agents/skills/harness-router/children/doc-script/scripts/doc_script.py -...` | 30 | 34,910 | 0 |
| `python3 .agents/skills/harness-router/children/mirror/scripts/harness_mirror.py scan 2>&1` | 28 | 1,232 | 0 |
| `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s .agents/skills/business-analyst/tests -v` | 26 | 85,041 | 1 |
| `python3 -m http.server 8099` | 26 | 1,134 | 0 |
| `python3 .agents/skills/harness-router/children/improvement/scripts/validate_rules.py --rules-dir .cursor/ru...` | 22 | 39,408 | 0 |
| `git status --short --branch && git diff --stat` | 18 | 2,827 | 0 |
| `bash .agents/skills/harness-router/children/environment-sync/scripts/sync-agent-views.sh` | 17 | 49,041 | 0 |
| `python3 .agents/skills/documentation-router/children/task-doc/scripts/jsondoc.py --root . plan verify --tas...` | 17 | 3,188 | 0 |
| `PYTHONDONTWRITEBYTECODE=1 python3 .agents/skills/harness-router/children/environment-sync/tests/test_sync_v...` | 16 | 20,196 | 0 |
| `node .agents/skills/harness-router/children/mcp-audit/scripts/test-mcp-servers.mjs 2>&1 \| tail -40` | 15 | 3,453 | 0 |
| `git diff` | 13 | 28,445 | 0 |
| `PYTHONDONTWRITEBYTECODE=1 python3 .agents/skills/harness-router/children/doc-script/scripts/doc_script.py -...` | 13 | 21,089 | 0 |
| `python3 .agents/skills/task-router/children/reporting-router/children/task-change-report/scripts/workflow_c...` | 13 | 9,227 | 0 |
| `python3 .agents/skills/documentation-router/children/project-doc/scripts/task-identity.py 2070` | 13 | 2,756 | 0 |
| `python3 -m unittest discover -s .agents/skills/business-analyst/tests -p 'test_*.py'` | 13 | 951 | 0 |
| `node .cursor/scripts/test-mcp-servers.mjs 2>&1 \| tail -40` | 12 | 3,012 | 0 |
| `git status --short --branch && git diff --check` | 12 | 2,178 | 0 |
| `code=$(curl -s -o /dev/null -w "%{http_code}" "http://localhost:20128/login"); echo "login -> $code"; code2...` | 12 | 138 | 0 |
| `python3 .agents/skills/documentation-router/children/project-doc/scripts/task-identity.py 2633` | 11 | 3,333 | 0 |
| `php -d short_open_tag=0 tools/phpunit.php --module=objectx --filter 'RecordEditorTest\|EditorPayloadTest\|E...` | 11 | 1,078 | 0 |
| `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s .agents/skills/documentation-router/children/task...` | 10 | 6,044 | 0 |
| `node .cursor/scripts/test-mcp-servers.mjs` | 10 | 4,991 | 0 |
| `python3 .agents/skills/harness-router/children/doc-mcp/scripts/doc_mcp.py --audit` | 10 | 1,770 | 0 |
| `python3 -m unittest discover -s .agents/skills/business-analyst/tests -q` | 10 | 842 | 0 |
| `python3 .agents/skills/harness-router/children/improvement/scripts/runtime_registration.py --component harn...` | 10 | 680 | 0 |
| `python3 .cursor/skills/harness-mirror/scripts/harness_mirror.py serve --host 127.0.0.1 --port 8090` | 10 | 600 | 0 |
| `python3 .agents/skills/documentation-router/children/project-doc/scripts/check-doc-text.py --file .doc/plan...` | 10 | 590 | 0 |
| `PYTHONDONTWRITEBYTECODE=1 python3 .agents/skills/harness-router/children/improvement/scripts/validate_regis...` | 10 | 440 | 0 |
| `git status --short --untracked-files=all` | 10 | 41 | 0 |
| `python3 .agents/skills/prepare-plan/scripts/validate_plan.py .doc/tasks/2077/stage6/plan.md` | 9 | 2,027 | 0 |
| `php -d short_open_tag=0 tools/phpunit.php --core --filter 'AdminbarPageEditorTest::testEditSave' --fail-on-...` | 9 | 1,929 | 0 |
| `python3 .agents/skills/harness-router/children/mirror/scripts/harness_mirror.py --root . visibility --summary` | 9 | 351 | 0 |
| `python3 .agents/skills/harness-router/children/doc-script/scripts/doc_script.py --audit` | 8 | 34,269 | 0 |
| `bash .agents/skills/harness-router/children/environment-sync/scripts/sync-agent-views.sh 2>&1 \| tail -30` | 8 | 5,653 | 0 |
| `ls -la /home/newuser/projects/copytrust/testdeploydocker/.doc/` | 8 | 4,734 | 0 |
| `git ls-files --others --exclude-standard` | 8 | 2,596 | 0 |
| `PYTHONDONTWRITEBYTECODE=1 python3 .agents/skills/harness-router/children/improvement/scripts/validate_docs.py` | 8 | 1,524 | 0 |
| `ls -la /home/newuser/projects/sefw` | 8 | 1,044 | 6 |
| `python3 doc/tools/arch/__main__.py task diagnose TEST-0001 --json 2>&1` | 8 | 946 | 0 |
| `python3 .agents/skills/harness-router/children/mirror/scripts/harness_mirror.py check 2>&1` | 8 | 936 | 0 |
| `python3 .agents/skills/documentation-router/children/task-doc/scripts/jsondoc.py --root . plan write --task...` | 8 | 723 | 0 |
| `bash doc/tests/run.sh --gate` | 8 | 447 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; grep -n "Возвраты в return.json" .doc/hp/index.html` | 8 | 304 | 0 |
| `ls -ld /tmp/kilo` | 8 | 111 | 0 |
| `ls -la /home/newuser/projects/copytrust/testdeploydocker/` | 7 | 11,257 | 0 |
| `cd /home/newuser/projects/sf && python3 -m unittest discover -s doc/tests -p 'test_*.py' -q` | 7 | 6,764 | 0 |
| `ls -la` | 7 | 3,136 | 0 |
| `bash .doc/synh_harnes/sync-agent-views.sh 2>&1 \| tail -40` | 7 | 2,833 | 0 |
| `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s .agents/skills/business-analyst/tests -p test_pub...` | 7 | 2,706 | 0 |
| `cd /home/newuser/projects/sf && python3 -m unittest discover -s doc/tools/tests -q` | 7 | 1,697 | 0 |
| `ls -la /home/newuser/projects/copytrust/testdeploydocker/.tools/` | 7 | 1,156 | 0 |
| `git status --short --branch && git log -3 --oneline` | 7 | 974 | 0 |
| `php -d short_open_tag=0 tools/phpunit.php --core --filter 'AdminbarPageEditorTest::testEditSave\|AreaPlacem...` | 7 | 504 | 0 |
| `bash .doc/synh_harnes/sync-agent-views.sh 2>&1 \| grep -E "PASS\|FAIL" \| tail -8; python3 .doc/synh_harnes...` | 7 | 418 | 0 |
| `python3 .agents/skills/harness-router/children/environment-sync/scripts/generate-agent-configs.py /home/new...` | 7 | 322 | 0 |
| `python3 .agents/skills/harness-router/children/environment-sync/scripts/generate-qoder-config.py --root /ho...` | 7 | 245 | 0 |
| `git push` | 7 | 147 | 0 |
| `true` | 7 | 4 | 5 |
| `sed -n '1,200p' .doc/harnes/doc_rules.md` | 6 | 17,163 | 0 |
| `HARNESS_SYNC_NO_PROMPT=1 bash .agents/skills/harness-router/children/environment-sync/scripts/sync-agent-vi...` | 6 | 14,525 | 0 |
| `sed -n '1,120p' .doc/harnes/doc_rules.md` | 6 | 11,503 | 0 |
| `docker compose up -d` | 6 | 10,961 | 0 |
| `cat .cursor/mcp.json 2>/dev/null \| head -200` | 6 | 7,566 | 0 |
| `python3 .agents/skills/business-analyst/scripts/business_analyst.py --root . analysis-check --task 2077` | 6 | 7,342 | 0 |
| `PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s .agents/skills/prepare-plan/tests -v` | 6 | 5,512 | 0 |
| `cd /home/newuser/projects/sf && bash doc/tests/run.sh --brief; echo "EXIT:$?"` | 6 | 4,226 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker && cat .agents/skills/harness-router/children/environm...` | 6 | 3,894 | 0 |
| `/home/newuser/projects/.tools/supertonic/.venv/bin/python /home/newuser/projects/.tools/supertonic/silero_t...` | 6 | 1,933 | 0 |
| `php -d short_open_tag=0 tools/phpunit.php --core --filter 'AdminbarPageEditorTest\|AreaPlacementLockedTest'...` | 6 | 1,470 | 0 |
| `python3 .cursor/skills/dialog-audit/scripts/validate_model.py --template 2>&1 \| head -120` | 6 | 1,194 | 0 |
| `git status --short --branch && git log -4 --oneline` | 6 | 1,024 | 0 |
| `python3 -B .agents/skills/harness-router/children/new-project/tests/test_codeprism_rebase.py` | 6 | 918 | 0 |
| `python3 .agents/skills/documentation-router/children/task-doc/scripts/jsondoc.py --root . apply --task 2633...` | 6 | 691 | 0 |
| `bash .doc/codeception/scripts/start-chromedriver-wsl.sh` | 6 | 520 | 0 |
| `cd .doc/web && ./verify.sh; echo "verify_exit=$?"` | 6 | 462 | 0 |
| `python3 .agents/skills/harness-router/children/improvement/scripts/validate_skills.py` | 6 | 446 | 0 |
| `python3 .agents/skills/harness-router/children/environment-sync/tests/test_dsh_config.py` | 6 | 440 | 0 |
| `bash doc/tests/run.sh --brief` | 6 | 387 | 0 |
| `PORT=20128 /home/newuser/.nvm/versions/node/v22.23.5/bin/node .next/standalone/server.js 2>&1` | 6 | 384 | 0 |
| `python3 .cursor/skills/harness-mirror/scripts/harness_mirror.py build && python3 .cursor/skills/harness-mir...` | 6 | 336 | 0 |
| `php .doc/tasks/2633/stage2/check-r2-prepare.php lib/Objects/Register/RegisterService.php` | 6 | 332 | 0 |
| `php .doc/tasks/2633/stage2/check-r1a.php lib/Objects/Cron/Cron.php` | 6 | 228 | 0 |
| `python3 doc/tools/arch/__main__.py task close TEST-0001 --json 2>&1` | 6 | 169 | 0 |
| `git push origin master` | 6 | 168 | 0 |
| `cd /home/newuser/projects/sf && python3 doc/tools/arch/__main__.py docs paths --check` | 6 | 148 | 0 |
| `python3 .doc/agents/plan-package.py check .doc/plan/edit-api-unification/plan.md` | 6 | 84 | 0 |
| `docker compose ps --format '{{.Name}} {{.State}} {{.Status}}'` | 6 | 69 | 0 |
| `command -v pwsh` | 6 | 18 | 0 |
| `python3 .agents/skills/harness-router/children/doc-skill/scripts/doc_skill.py --audit` | 6 | 18 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; sed -n '1,80p' .serena/project.yml; echo '=== logs ==...` | 5 | 18,090 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; echo '=== skill headings ==='; for f in .cursor/skill...` | 5 | 15,985 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; sed -n '1,120p' .doc/architecture/index.md` | 5 | 13,610 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; echo '=== task 2548 stages ==='; ls -d .doc/tasks/254...` | 5 | 12,725 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; echo '=== launch ==='; cat .cursor/scripts/codebase-m...` | 5 | 12,535 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; sed -n '90,320p' .doc/jsondoc_scripts/jsondoc/plan_ve...` | 5 | 12,415 | 0 |
| `ls -la /home/newuser/projects/copytrust/testdeploydocker/.doc/architecture/` | 5 | 11,636 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; echo '=== jira export fields ==='; rg -n -i "assignee...` | 5 | 11,425 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; sed -n '1,210p' .doc/jsondoc_scripts/jsondoc/plan_wri...` | 5 | 11,110 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; sed -n '1,200p' .cursor/codebase-memory-mcp.md` | 5 | 11,005 | 0 |
| `.cursor/tools/codeprism-ai/venv/bin/python .cursor/scripts/test_codeprism_serve.py -v` | 5 | 10,761 | 0 |
| `grep -i -E "index_repository\|indexing\|parse\|files=\|nodes=" /home/newuser/.local/share/mcp-stack/codebas...` | 5 | 10,040 | 0 |
| `sed -n '115,165p' /home/newuser/.local/share/uv/tools/serena-agent/lib/python3.12/site-packages/serena/proj...` | 5 | 9,770 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; grep -n -i -B3 -A6 "serena" .cursor/recommendations.m...` | 5 | 9,225 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; sed -n '1531,1625p' .doc/harnesrewew.md` | 5 | 8,785 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; sed -n '1,120p' .doc/harnes/state/01-canon-envs.md` | 5 | 8,400 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; sed -n '1,170p' .doc/recomendations/audit-a17965d2290...` | 5 | 7,890 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; grep -rn "serena" .doc/recomendations/*.md 2>/dev/nul...` | 5 | 7,785 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; sed -n '160,325p' .doc/tasks/2548/stage3/plan.md` | 5 | 7,650 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; sed -n '270,300p' .doc/tasks/2548/task.md; echo '---'...` | 5 | 7,490 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; sed -n '1,120p' ~/.cache/uv/archive-v0/d2lWzhaKonIPHo...` | 5 | 7,275 | 0 |
| `P=/home/newuser/.cache/uv/archive-v0/d2lWzhaKonIPHouv/lib/python3.12/site-packages/graphify; ls "$P" \| hea...` | 5 | 7,145 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; for s in vendor lib templates scripts/plugins; do ech...` | 5 | 7,085 | 0 |
| `sed -n '25,120p' /home/newuser/.local/share/uv/tools/serena-agent/lib/python3.12/site-packages/solidlsp/lan...` | 5 | 6,715 | 0 |
| `grep -rn "ignore_all_files_in_gitignore\\|is_ignored_path\\|GitignoreSpec" /home/newuser/.local/share/uv/to...` | 5 | 6,080 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; python3 /tmp/kilo/cbm_call.py http://127.0.0.1:9131/m...` | 5 | 6,025 | 0 |
| `rg -n "sources_of_truth\|AC-\|business\|литерал\|комментар\|user-extra\|OUT" .cursor/skills/prepare-plan/SK...` | 5 | 5,975 | 0 |
| `L=/home/newuser/.local/share/mcp-stack/codebase-memory/logs/home-newuser-projects-copytrust-testdeploydocke...` | 5 | 5,845 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; python3 /tmp/kilo/cbm_call.py http://127.0.0.1:9131/m...` | 5 | 5,550 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; rg -n -i "tool\|mcp\|serena\|graphify\|codebase\|call...` | 5 | 5,460 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; cat .cursor/graphify-mcp.md` | 5 | 5,385 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; python3 /tmp/kilo/cbm_call.py http://127.0.0.1:9131/m...` | 5 | 5,385 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; systemctl --user show mcp-serena-testdeploydocker -p ...` | 5 | 5,355 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; sed -n '1,120p' .cursor/skills/dialog-audit/scripts/w...` | 5 | 5,245 | 0 |
| `sed -n '720,790p' /home/newuser/.local/share/uv/tools/serena-agent/lib/python3.12/site-packages/serena/symb...` | 5 | 5,230 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; python3 /tmp/kilo/cbm_call.py http://127.0.0.1:9131/m...` | 5 | 5,220 | 0 |
| `grep -i -E "index\|elapsed\|duration\|took\|ms\|sec" /home/newuser/.local/share/mcp-stack/codebase-memory/l...` | 5 | 5,190 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; python3 /tmp/kilo/cbm_call.py http://127.0.0.1:9131/m...` | 5 | 5,185 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; grep -rn -i "serena" .cursor/rules .cursor/skills/*/S...` | 5 | 5,080 | 0 |
| `grep -n "def is_ignored_path" -A80 /home/newuser/.local/share/uv/tools/serena-agent/lib/python3.12/site-pac...` | 5 | 5,050 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; grep -rn "serena" .doc/harnes/state/09-transfer.md \|...` | 5 | 4,950 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; grep -n "summary_metrics\\|def.*metric\\|tool" .curso...` | 5 | 4,550 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; sed -n '70,165p' .doc/tasks/2548/stage4/plan.md` | 5 | 4,205 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; sed -n '1736,1790p' .doc/harnesrewew.md` | 5 | 4,185 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; sed -n '140,235p' .doc/tasks/2548/stage5/plan.md` | 5 | 4,175 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; sed -n '1,90p' .doc/jsondoc_scripts/jsondoc/plan_veri...` | 5 | 4,135 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; ls .doc/recomendations 2>/dev/null \| head; python3 ....` | 5 | 4,020 | 0 |
| `find .doc/tasks -name "*.json" -type f \| head -10 \| while read f; do echo "=== $f ==="; head -20 "$f" 2>/...` | 5 | 4,010 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; echo '=== unit ==='; cat ~/.config/systemd/user/mcp-g...` | 5 | 3,975 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; rg -n "plan-summary\|merge-stages\|verify-plan-after\...` | 5 | 3,975 | 0 |
| `rg -n "^## \|^### G[0-9]\|бизнес\|AC-\|литерал\|комментар" .doc/harnes/tests.md \| head -80; echo '--- gate...` | 5 | 3,970 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; sed -n '15,40p' .doc/harnesrewew.md` | 5 | 3,735 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; sed -n '60,140p' .doc/recomendations/audit-0230448393...` | 5 | 3,675 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; echo '=== reverse-engineering ==='; find docs/reverse...` | 5 | 3,660 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; echo '=== send-to-git phpstan/semgrep ==='; rg -n -i ...` | 5 | 3,555 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; sed -n '2960,3015p' .doc/harnesrewew.md` | 5 | 3,535 | 0 |
| `ls -la .doc/recomendations/*.json 2>/dev/null \| head -5; echo "---"; cat .doc/recomendations/audit-*.json ...` | 5 | 3,525 | 0 |
| `PYTHONDONTWRITEBYTECODE=1 python3 .agents/skills/harness-router/children/doc-script/scripts/doc_script.py -...` | 5 | 3,375 | 0 |
| `sed -n '2300,2350p' /home/newuser/.local/share/uv/tools/serena-agent/lib/python3.12/site-packages/solidlsp/...` | 5 | 3,300 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; echo "== mentions by file =="; grep -ril "serena" .cu...` | 5 | 3,260 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; sed -n '80,220p' .doc/qa/scripts/branch-audit.py` | 5 | 3,240 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; sed -n '145,215p' .doc/.jira/export_task.py` | 5 | 3,210 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; echo '=== CBM store ==='; du -sh ~/.local/share/mcp-s...` | 5 | 3,190 | 0 |
| `cat .doc/tasks/2548/ac-matrix.json 2>/dev/null \| head -50` | 5 | 3,175 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; python3 /tmp/kilo/cbm_call.py http://127.0.0.1:9131/m...` | 5 | 3,035 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; python3 /tmp/kilo/mcp_probe.py http://127.0.0.1:9130/...` | 5 | 3,000 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; python3 /tmp/kilo/cbm_call.py http://127.0.0.1:9131/m...` | 5 | 2,905 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; python3 .cursor/skills/dialog-audit/scripts/query_aud...` | 5 | 2,895 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; head -60 .cursor/scripts/test-mcp-servers.mjs; grep -...` | 5 | 2,880 | 0 |
| `PYTHONDONTWRITEBYTECODE=1 python3 .agents/skills/harness-router/children/harness-core/scripts/harness_cli.p...` | 5 | 2,659 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; rg -n "def .*plan\|plan.*store\|acceptance_criteria\|...` | 5 | 2,600 | 0 |
| `bash .agents/skills/harness-router/children/environment-sync/scripts/sync-agent-views.sh 2>&1 \| tail -20` | 5 | 2,560 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; systemctl --user show mcp-graphify -p NRestarts -p Ac...` | 5 | 2,540 | 0 |
| `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s .agents/skills/harness-router/children/environmen...` | 5 | 2,441 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; grep -n "2\. Код не нарушает\\|22 скила\\|16 правил\\...` | 5 | 2,435 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; python3 .doc/jsondoc_scripts/jsondoc.py --help 2>&1 \...` | 5 | 2,365 | 0 |
| `ls -la /home/newuser/projects/copytrust/testdeploydocker/.doc/harnes/` | 5 | 2,359 | 0 |
| `ls -la /home/newuser/projects/copytrust/testdeploydocker/.agents/skills/` | 5 | 2,345 | 0 |
| `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s .agents/skills/harness-router/children/doc-script...` | 5 | 2,326 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; echo '=== stage4 patches ==='; sed -n '/## Patches/,/...` | 5 | 2,325 | 0 |
| `ls -la /home/newuser/.local/share/mcp-stack/codebase-memory/logs 2>/dev/null \| head; tail -40 /home/newuse...` | 5 | 2,240 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; grep -n "G15\\|gate:brief\\|post-apply" .doc/hp/index...` | 5 | 2,180 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; ps -eo pid,ppid,rss,args \| grep -E '[c]odebase-memor...` | 5 | 2,110 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; python3 /tmp/kilo/cbm_call.py http://127.0.0.1:9131/m...` | 5 | 2,100 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; systemctl --user is-active mcp-serena-testdeploydocke...` | 5 | 1,915 | 0 |
| `python3 .cursor/scripts/harness/verify_parity.py --help 2>&1 \| head -30` | 5 | 1,911 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; ls -la .serena/memories; for f in .serena/memories/*;...` | 5 | 1,685 | 0 |
| `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s .agents/skills/harness-router/children/environmen...` | 5 | 1,657 | 0 |
| `bash .dsh/scripts/smoke.sh` | 5 | 1,620 | 0 |
| `find .doc/tasks -name "plan.md" -o -name "*.json" \| head -20; echo "---"; ls .doc/tasks/2606/ 2>/dev/null;...` | 5 | 1,615 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; grep -n "^## Связи" -A20 .doc/harnesrewew.md \| head -30` | 5 | 1,595 | 0 |
| `ls -lh ~/.cache/ms-playwright 2>/dev/null \| head; ps -eo pid,args \| grep -E '[c]hrom\|[p]laywright' \| head` | 5 | 1,575 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; echo '=== mysql proxy ==='; grep -n "readOnly\\|reado...` | 5 | 1,570 | 0 |
| `grep -n -A20 "ls_specific_settings" ~/.serena/serena_config.yml 2>/dev/null \| head -40; grep -n "maxMemory...` | 5 | 1,570 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; grep -n 'Gate("G' .doc/qa/scripts/gates.py` | 5 | 1,515 | 0 |
| `python3 .cursor/skills/dialog-audit/scripts/query_audits.py .doc/recomendations --view aggregate --componen...` | 5 | 1,410 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; sed -n '292,310p' .doc/harnesrewew.md` | 5 | 1,350 | 0 |
| `grep -rn "while the path is ignored\\|is ignored" /home/newuser/.local/share/uv/tools/serena-agent/lib/pyth...` | 5 | 1,350 | 0 |
| `cd /home/newuser/projects/copytrust/testdeploydocker; rg -n "vendor\|node_modules\|gitignore\|ignored_paths...` | 5 | 1,345 | 0 |
| `grep -n "^## " .doc/harnesrewew.md` | 5 | 1,345 | 0 |
