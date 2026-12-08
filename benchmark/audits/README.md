# audits — отчёты аудитов и текущий статус

Отчёты сохранены как исторические доказательства. Итоговые кодовые выводы
перенесены в [../../doc/plan/](../../doc/plan/README.md) (нереализованное) и
[../../doc/bugreports/](../../doc/bugreports/README.md) (дефекты).

| Отчёт | Итог | Что осталось открытым |
|-------|------|-----------------------|
| [09-reference-report.md](09-reference-report.md) | 138 пунктов: PASS 133, FAIL 2, SKIP 3 | A13 (даты для произвольной команды — fail-closed, фича не сделана), G3 (секреты → [BUG-06](../../doc/bugreports/BUG-06-secrets-not-masked.md)) |
| [10-command-audit.md](10-command-audit.md) | PASS 126, FAIL 0, PARTIAL 4, SKIP 11, N/A 1 | проверка реальных gh/cargo/go/docker/kubectl |
| [12-deep-audit.md](12-deep-audit.md) | PASS 51, FAIL 0 | нет |
| [13-grep-matrix.md](13-grep-matrix.md) | каждый backend PASS 62, FAIL 2 (исторический срез) | закрыто: эталон аудита исправлен, сейчас PASS 64/64 → [BUG-GREP-wxo](../../doc/bugreports/BUG-GREP-wxo.md) |
| [14-integration-audit.md](14-integration-audit.md) | PASS 9, FAIL 0, SKIP 9 | внешняя среда (docker/cargo/go/kubectl); K8s-кластер не требуется |
| [14-integration-setup.md](14-integration-setup.md) | подготовка инструментов | — |
| [bug-audit-summary.md](bug-audit-summary.md) | 169 записей: 156 закрыто, 13 открыто; по коду фактически не решены 2 | см. сводку |
| [18-treegroup-audit.md](18-treegroup-audit.md) | аудит плана treegroup (F1–F12), правки внесены в [doc/plan/18](../../doc/plan/18-treegroup.md) | — |

## Воспроизведение

```bash
python3 scripts/smoke_reference.py
python3 scripts/audit_commands.py
python3 scripts/audit_deep.py
python3 scripts/audit_grep_matrix.py
python3 scripts/audit_integrations.py          # без --github не ходит в сеть
python3 scripts/audit_ratchet.py
```