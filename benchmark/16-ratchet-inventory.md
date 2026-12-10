# 16. Инвентаризация ratchet-фикстур

Запуск: `.venv/bin/python scripts/audit_ratchet.py`. Это инвентаризация встроенных манифестов, а не доказательство качества; input синтетический, status и exit берутся из baseline (по умолчанию ok/0), критические строки проверяются целиком через view или sidecar с учётом точных ×N и неоднозначных коллизий.
Экономия относится только к конкретной фикстуре и не является итоговой приёмкой плагина. «Проходных» — с непустыми фактами во view/sidecar, сохранёнными critical и экономией ≥20%; пустые raw, отсутствие golden и прочие пробелы не считаются приёмкой.

| Плагин | Golden | Ratchet sample: saving %, critical, facts, gate |
|---|---:|---|
| build/cargo | 1 | cargo-check-stderr: 60.0%, missing critical=0, declared facts=0, missing facts=0, gate=FAIL |
| build/cargo-build | 1 | cargo-build-error: 14.4%, missing critical=0, declared facts=2, missing facts=0, gate=FAIL, cargo-build-many-deps: 91.1%, missing critical=0, declared facts=4, missing facts=0, gate=PASS |
| build/curl | 1 | curl-json: 35.5%, missing critical=0, declared facts=2, missing facts=0, gate=PASS |
| build/docker-build | 1 | docker-build-success: 97.6%, missing critical=0, declared facts=2, missing facts=0, gate=PASS |
| build/npm-i | 1 | npm-i-install: 99.6%, missing critical=0, declared facts=1, missing facts=0, gate=PASS |
| build/npm-install | 1 | npm-install: 99.6%, missing critical=0, declared facts=1, missing facts=0, gate=PASS |
| build/npm-run | 1 | npm-run-build: 97.0%, missing critical=0, declared facts=1, missing facts=0, gate=PASS |
| docker/kubectl | 1 | kubectl-client-output: 0.0%, missing critical=0, declared facts=3, missing facts=0, gate=FAIL |
| docker/logs | 1 | container-logs: 0.0%, missing critical=0, declared facts=2, missing facts=0, gate=FAIL |
| docker/ps | 1 | docker-ps-list: 0.0%, missing critical=0, declared facts=3, missing facts=0, gate=FAIL |
| generic | 0 | ansi: 68.1%, missing critical=0, declared facts=1, missing facts=0, gate=PASS, build-log-tree: -27.1%, missing critical=0, declared facts=3, missing facts=0, gate=FAIL, critical: 22.3%, missing critical=0, declared facts=1, missing facts=0, gate=PASS, noise: 99.8%, missing critical=0, declared facts=1, missing facts=0, gate=PASS |
| gh/api | 1 | gh-api-json: 24.4%, missing critical=0, declared facts=2, missing facts=0, gate=PASS |
| gh/pr | 1 | gh-pr-json: 33.6%, missing critical=0, declared facts=2, missing facts=0, gate=PASS |
| gh/run | 1 | gh-run: 0.0%, missing critical=0, declared facts=3, missing facts=0, gate=FAIL |
| gh/run-view | 1 | run-detail-gh: 0.0%, missing critical=0, declared facts=3, missing facts=0, gate=FAIL |
| git/add | 1 | add-empty: н/д%, missing critical=0, declared facts=1, missing facts=0, gate=FAIL |
| git/blame | 1 | blame-short: 0.0%, missing critical=0, declared facts=3, missing facts=0, gate=FAIL |
| git/branch | 1 | branch-list: 11.1%, missing critical=0, declared facts=3, missing facts=0, gate=FAIL |
| git/commit | 1 | commit-summary: 0.0%, missing critical=0, declared facts=2, missing facts=0, gate=FAIL |
| git/diff | 1 | git-diff: 95.8%, missing critical=0, declared facts=2, missing facts=0, gate=PASS |
| git/log | 1 | git-log: 46.7%, missing critical=0, declared facts=2, missing facts=0, gate=PASS |
| git/push | 1 | git-push: 90.3%, missing critical=0, declared facts=1, missing facts=0, gate=PASS |
| git/remote | 1 | remote-list: 0.0%, missing critical=0, declared facts=3, missing facts=0, gate=FAIL |
| git/show | 1 | show-short: 26.5%, missing critical=0, declared facts=2, missing facts=0, gate=PASS |
| git/stash | 1 | stash-list: 0.0%, missing critical=0, declared facts=3, missing facts=0, gate=FAIL |
| git/status | 1 | git-status: -0.8%, missing critical=0, declared facts=3, missing facts=0, gate=FAIL |
| lint/clippy | 1 | clippy-failure: -37.9%, missing critical=0, declared facts=2, missing facts=0, gate=FAIL, clippy-many-deps: 85.9%, missing critical=0, declared facts=4, missing facts=0, gate=PASS |
| lint/eslint | 1 | eslint-failure: -1.0%, missing critical=0, declared facts=3, missing facts=0, gate=FAIL |
| lint/mypy | 1 | mypy-failure: -30.8%, missing critical=0, declared facts=3, missing facts=0, gate=FAIL |
| lint/prettier | 1 | prettier-check: 24.7%, missing critical=0, declared facts=2, missing facts=0, gate=PASS |
| lint/ruff | 1 | ruff-hits: 95.7%, missing critical=0, declared facts=2, missing facts=0, gate=PASS |
| lint/tsc | 1 | tsc-failure: -21.6%, missing critical=0, declared facts=2, missing facts=0, gate=FAIL |
| pkg/npm-ls | 1 | npm-ls-short: 27.8%, missing critical=0, declared facts=3, missing facts=0, gate=PASS |
| pkg/pip-install | 1 | pip-install-success: 97.3%, missing critical=0, declared facts=1, missing facts=0, gate=PASS |
| pkg/pip3-install | 1 | pip3-install-success: 97.3%, missing critical=0, declared facts=1, missing facts=0, gate=PASS |
| read/cat | 1 | access-log-tree: 40.5%, missing critical=0, declared facts=3, missing facts=0, gate=PASS, cat-long: 75.4%, missing critical=0, declared facts=2, missing facts=0, gate=PASS, syslog-tree: 5.8%, missing critical=0, declared facts=2, missing facts=0, gate=FAIL |
| read/head | 1 | head-long: 78.9%, missing critical=0, declared facts=2, missing facts=0, gate=PASS, head-window: 0.0%, missing critical=0, declared facts=3, missing facts=0, gate=FAIL |
| read/nl | 1 | nl-long: 69.2%, missing critical=0, declared facts=3, missing facts=0, gate=PASS, nl-window: 0.0%, missing critical=0, declared facts=2, missing facts=0, gate=FAIL |
| read/sed | 1 | sed-long: 68.9%, missing critical=0, declared facts=3, missing facts=0, gate=PASS, sed-window: 0.0%, missing critical=0, declared facts=2, missing facts=0, gate=FAIL |
| read/tail | 1 | tail-long: 68.9%, missing critical=0, declared facts=3, missing facts=0, gate=PASS, tail-window: 0.0%, missing critical=0, declared facts=3, missing facts=0, gate=FAIL |
| search/find | 1 | find-long: 68.6%, missing critical=0, declared facts=3, missing facts=0, gate=PASS, find-short: 0.0%, missing critical=0, declared facts=2, missing facts=0, gate=FAIL |
| search/grep | 1 | grep-hits: 70.8%, missing critical=0, declared facts=2, missing facts=0, gate=PASS |
| search/ls | 1 | ls-long: 68.2%, missing critical=0, declared facts=3, missing facts=0, gate=PASS, ls-short: 0.0%, missing critical=0, declared facts=2, missing facts=0, gate=FAIL |
| search/ls-la | 1 | ls-la-long: 90.4%, missing critical=0, declared facts=3, missing facts=0, gate=PASS |
| search/rg | 1 | rg-hits-short: 0.0%, missing critical=0, declared facts=2, missing facts=0, gate=FAIL |
| search/tree | 1 | tree-long: 69.2%, missing critical=0, declared facts=4, missing facts=0, gate=PASS, tree-short: 0.0%, missing critical=0, declared facts=3, missing facts=0, gate=FAIL |
| test/cargo-test | 1 | cargo-test-fail: 86.8%, missing critical=0, declared facts=4, missing facts=0, gate=PASS |
| test/go-test | 1 | go-test-fail: 94.8%, missing critical=0, declared facts=4, missing facts=0, gate=PASS |
| test/jest | 1 | jest-fail: 90.7%, missing critical=0, declared facts=4, missing facts=0, gate=PASS |
| test/jest-npx | 1 | jest-npx-fail: 89.9%, missing critical=0, declared facts=4, missing facts=0, gate=PASS |
| test/pytest | 1 | pytest-fail: 41.3%, missing critical=0, declared facts=2, missing facts=0, gate=PASS, pytest-long-fail: 88.6%, missing critical=0, declared facts=4, missing facts=0, gate=PASS |
| test/pytest-module | 1 | pytest-module-fail: 41.3%, missing critical=0, declared facts=2, missing facts=0, gate=PASS, pytest-module-long-fail: 88.6%, missing critical=0, declared facts=4, missing facts=0, gate=PASS |

Плагинов: 51; с ratchet sample: 51; с golden: 51; с проходным sample: 34.
Возврат 0 требует наличия golden и проходного sample у каждого плагина, но и это не доказывает качество на других входах.
