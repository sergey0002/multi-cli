#!/usr/bin/env python3
"""Inventory ratchet fixture coverage. This audit cannot prove plugin quality."""
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from multi_cli import store  # noqa: E402
from multi_cli.plugins import _critical, _pyplugin, process  # noqa: E402

def format_sample(item: dict) -> str:
    """Expose declared and missing fact counts and the actual gate outcome."""
    saving = item['saving_pct'] if item['saving_pct'] is not None else 'н/д'
    gate = 'PASS' if item['qualifies'] else 'FAIL'
    return (f"{item['name']}: {saving}%, missing critical={item['critical_missing']}, "
            f"declared facts={item['facts_declared']}, missing facts={item['facts_missing']}, "
            f"gate={gate}")


def main() -> int:
    os.environ.pop('MULTI_CLI_PLUGINS', None)
    with tempfile.TemporaryDirectory(prefix='multi-ratchet-') as directory:
        os.environ['MULTI_CLI_RESULTS'] = str(Path(directory)/'results')
        os.environ['MULTI_CLI_CONFIG'] = str(Path(directory)/'missing.json')
        _pyplugin.reset()
        _pyplugin._ensure_loaded()
        stats = {getattr(cls, 'name', ''): {'golden': 0, 'samples': []}
                 for cls in _pyplugin.PLUGINS.values()}
        stats['generic'] = {'golden':0, 'samples':[]}
        # Golden-фикстры лежат в tests/golden/manifests/<plugin>.json (D6).
        for path in sorted((ROOT/'tests/golden/manifests').glob('*.json')):
            try:
                manifest = json.loads(path.read_text()).get('manifest')
            except (OSError, json.JSONDecodeError):
                continue
            if isinstance(manifest, str) and manifest in stats:
                stats[manifest]['golden'] += 1
        for sample in sorted((ROOT/'tests/samples').iterdir()):
            if not sample.is_dir():
                continue
            base=json.loads((sample/'baseline.json').read_text())
            text=(sample/'input.txt').read_text()
            err=base.get('stderr','')
            ident='ratchet-inventory-'+sample.name
            exit_code=base.get('exit',0)
            row={'id':ident,'cmd':base.get('cmd','echo '+sample.name),
                 'status':'ok' if exit_code == 0 else 'error','exit':exit_code,
                 'stdout':store.spill(ident,'stdout',text),'stderr':store.spill(ident,'stderr',err)}
            if base.get('attrs'):
                row['attrs']=dict(base['attrs'])
            result=process(row,dict(base.get('cfg') or {}))
            plugin=result['processing']['plugin'].split('->')[0]
            view=result.get('view')
            shown=Path(view['path']).read_text() if view else text
            raw_bytes=len(text.encode())+len(err.encode())
            shown_bytes=len(shown.encode()) if view else raw_bytes
            sidecar = Path(result['errors']['file']).read_text() if result.get('errors') else ''
            missing=_critical.missing_critical_with_sidecar(shown,text,err,sidecar,exit_code == 0)
            facts=base.get('must_contain') or []
            missing_facts=[fact for fact in facts if fact not in shown and fact not in sidecar]
            forbidden=[fact for fact in base.get('must_not_contain', []) if fact in shown]
            item={'name':sample.name,'raw_bytes':raw_bytes,'shown_bytes':shown_bytes,
                  'saving_pct':round(100*(raw_bytes-shown_bytes)/raw_bytes,1) if raw_bytes else None,
                  'critical_missing':len(missing), 'facts_declared':len(facts),
                  'facts_missing':len(missing_facts),
                  'qualifies': bool(view and raw_bytes and shown_bytes * 5 <= raw_bytes * 4
                                    and facts and all(isinstance(f, str) and f.strip() for f in facts)
                                    and not missing and not missing_facts and not forbidden)}
            stats.setdefault(plugin, {'golden':0,'samples':[]})['samples'].append(item)

    lines=['# 16. Инвентаризация ratchet-фикстур','',
           'Запуск: `.venv/bin/python scripts/audit_ratchet.py`. Это инвентаризация встроенных манифестов, а не доказательство качества; input синтетический, status и exit берутся из baseline (по умолчанию ok/0), критические строки проверяются целиком через view или sidecar с учётом точных ×N и неоднозначных коллизий.',
           'Экономия относится только к конкретной фикстуре и не является итоговой приёмкой плагина. «Проходных» — с непустыми фактами во view/sidecar, сохранёнными critical и экономией ≥20%; пустые raw, отсутствие golden и прочие пробелы не считаются приёмкой.', '',
           '| Плагин | Golden | Ratchet sample: saving %, critical, facts, gate |', '|---|---:|---|']
    for name,item in sorted(stats.items()):
        samples=', '.join(format_sample(x) for x in item['samples']) or 'нет'
        lines.append(f"| {name} | {item['golden']} | {samples} |")
    concrete=[name for name in stats if name!='generic' and not name.endswith('/_parent')]
    covered=sum(bool(stats[name]['samples']) for name in concrete)
    golden=sum(bool(stats[name]['golden']) for name in concrete)
    qualified=sum(any(sample['qualifies'] for sample in stats[name]['samples']) for name in concrete)
    lines += ['',f'Плагинов: {len(concrete)}; с ratchet sample: {covered}; с golden: {golden}; с проходным sample: {qualified}.',
              'Возврат 0 требует наличия golden и проходного sample у каждого плагина, но и это не доказывает качество на других входах.','']
    (ROOT/'benchmark/16-ratchet-inventory.md').write_text('\n'.join(lines))
    print(f'plugins={len(concrete)} with_samples={covered} with_golden={golden} qualifying={qualified}')
    return 0 if golden == len(concrete) and qualified == len(concrete) else 1


if __name__ == '__main__':
    sys.exit(main())
