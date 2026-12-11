"""Grep-совместимость multi-search (benchmark/audits/13-grep-matrix.md): флаги, паттерны, режимы."""
import json
import pytest
from pathlib import Path

from multi_cli import search as search_mod


def run(capsys, argv):
    code = search_mod.main(argv)
    out = capsys.readouterr().out
    rows, meta = [], {}
    for line in out.splitlines():
        obj = json.loads(line)
        if "_meta" in obj:
            meta = obj["_meta"]
        else:
            rows.append(obj)
    return code, rows, meta


def make_tree(tmp_path: Path) -> Path:
    d = tmp_path / "g"
    d.mkdir()
    (d / "a.txt").write_text(
        "hello world\nconcatenate cat dog\nCAT upper\nfoo.bar here\n")
    (d / "b.txt").write_text("hello again\nnothing\n")
    (d / "sub").mkdir()
    (d / "sub" / "c.txt").write_text("hello sub\n")
    return d


class TestPositional:
    def test_positional_patterns_with_root(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--root", str(d), "--flat", "hello", "nothing"])
        assert code == 0
        assert len(rows) == 4          # 3 hello + nothing

    def test_positional_file_path_mode(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--flat", "hello", str(d / "a.txt")])
        assert code == 0
        files = {r["file"] for r in rows}
        assert files == {str(d / "a.txt")}   # только указанный файл

    def test_positional_dir_path_mode(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--flat", "hello", str(d / "sub")])
        assert code == 0
        assert {r["file"] for r in rows} == {str(d / "sub" / "c.txt")}

    def test_positional_files_same_dir(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--flat", "hello", str(d / "a.txt"),
                                     str(d / "b.txt")])
        assert code == 0
        assert {r["file"] for r in rows} == {str(d / "a.txt"),
                                             str(d / "b.txt")}

    def test_root_conflict_with_paths(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code = search_mod.main(["-r", "--root", str(d), "hello",
                                str(d / "sub")])
        assert code == 2

    def test_multiple_dirs_error(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code = search_mod.main(["hello", str(d / "sub"), str(d)])
        assert code == 2

    def test_recursive_cwd(self, capsys, tmp_path, monkeypatch):
        d = make_tree(tmp_path)
        monkeypatch.chdir(d)
        code, rows, _ = run(capsys, ["-r", "--flat", "hello"])
        assert code == 0
        assert len(rows) == 3

    def test_recursive_with_dir(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["-r", "--flat", "hello", str(d / "sub")])
        assert code == 0
        assert {r["file"] for r in rows} == {str(d / "sub" / "c.txt")}

    def test_recursive_root_explicit_kept(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["-r", "--root", str(d / "sub"), "--flat",
                                     "hello"])
        assert code == 0
        assert {r["file"] for r in rows} == {str(d / "sub" / "c.txt")}


class TestGrepFlags:
    def test_e_multi(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, meta = run(capsys, ["--root", str(d), "--flat", "-e", "CAT",
                                        "-e", "foo.bar"])
        assert code == 0
        assert meta["patterns"] == 2
        assert len(rows) == 2

    def test_e_attached(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--root", str(d), "--flat", "-eCAT"])
        assert code == 0
        assert len(rows) == 1

    def test_i_uppercase_pattern(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--root", str(d), "--flat", "-i", "CAT"])
        assert code == 0
        assert len(rows) == 2          # cat + CAT (без -i было бы 1)

    def test_w_word(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--root", str(d), "--flat", "-w", "dog"])
        assert code == 0
        # "concatenate cat dog" — dog словом; других dog нет
        assert len(rows) == 1

    def test_F_fixed_string(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--root", str(d), "--flat", "-F", "foo.bar"])
        assert code == 0
        # fixed: точка литеральна → и fooXbar не совпал бы; здесь 1 строка
        assert len(rows) == 1

    def test_x_whole_line(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--root", str(d), "--flat", "-x", "hello world"])
        assert code == 0
        assert len(rows) == 1
        assert rows[0]["match"] == "hello world"

    def test_n_noop(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--root", str(d), "--flat", "-n", "hello"])
        assert code == 0
        assert len(rows) == 3

    def test_H_noop(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--root", str(d), "--flat", "-H", "hello"])
        assert code == 0
        assert len(rows) == 3

    def test_cluster_iw(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--root", str(d), "--flat", "-iw", "DOG"])
        assert code == 0
        assert len(rows) == 1          # -i + -w: dog в строке

    def test_count_mode(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, meta = run(capsys, ["--root", str(d), "-c", "hello"])
        assert code == 0
        assert meta["mode"] == "count"
        total = sum(r["count"] for r in rows)
        assert total == meta["total"] == 3

    def test_files_with_matches(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, meta = run(capsys, ["--root", str(d), "-l", "hello"])
        assert code == 0
        assert meta["mode"] == "files-with-matches"
        assert len(rows) == meta["files"] == 3

    def test_only_matching(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--root", str(d), "--flat", "-o", "cat"])
        assert code == 0
        # только токен cat (с учётом smart-case: cat/CAT)
        assert all(r["match"].lower() == "cat" for r in rows)
        assert len(rows) >= 1

    def test_invert(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--root", str(d), "--flat", "-v", "hello"])
        assert code == 0
        # a: 3 не-hello, b: nothing; c (hello sub) исключён
        assert len(rows) == 4

    def test_invert_empty_result(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code = search_mod.main(["--root", str(d), "-v", "hello",
                                "--include", "sub/*"])
        # sub/c.txt содержит hello → после -v пусто → exit 1
        assert code == 1

    def test_exclude_dir(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--root", str(d), "--flat", "--exclude", "sub",
                                     "hello"])
        assert code == 0
        assert all("sub" not in r["file"] for r in rows)

    def test_exclude_glob_eq(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code = search_mod.main(["--root", str(d), "--exclude=*.txt",
                              "hello"])
        # все *.txt исключены → совпадений нет → exit 1
        assert code == 1

    def test_long_regexp_eq(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--root", str(d), "--flat", "--regexp=hello"])
        assert code == 0
        assert len(rows) == 3

    def test_long_boolean_flags(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--root", str(d), "--flat", "--ignore-case",
                                     "--word-regexp", "DOG"])
        assert code == 0
        assert len(rows) == 1

    def test_pattern_starting_dash(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code = search_mod.main(["--root", str(d), "--pattern", "-x"])
        assert code == 1               # паттерн "-x" принят, совпадений нет


class TestContext:
    def test_after_before_context(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--root", str(d), "-A1", "-B1",
                                     "--flat", "CAT"])
        assert code == 0
        r = next(x for x in rows if "CAT" in x["match"])
        assert r["ctx_before"][0]["text"] == "concatenate cat dog"
        assert r["ctx_after"][0]["text"] == "foo.bar here"

    def test_context_short_flag_attached(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--root", str(d), "-C1", "--flat",
                                     "nothing"])
        assert code == 0
        r = rows[0]
        assert r["ctx_before"][0]["text"] == "hello again"

    def test_negative_context_rejected(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--root", str(d), "--context", "-2",
                                     "--flat", "hello"])
        assert code == 2
        assert "nonnegative" in rows[0]["error"]

    def test_bad_int_context(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code = search_mod.main(["--root", str(d), "--context", "abc",
                                "hello"])
        assert code == 2


class TestErrors:
    def test_unknown_short(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code = search_mod.main(["--root", str(d), "-z", "hello"])
        assert code == 2
        assert "unknown flag" in capsys.readouterr().out

    def test_missing_value_e(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code = search_mod.main(["--root", str(d), "-e"])
        assert code == 2
        assert "missing value" in capsys.readouterr().out

    def test_missing_value_long(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code = search_mod.main(["--root", str(d), "--pattern"])
        assert code == 2

    def test_double_dash(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--root", str(d), "--flat", "--", "hello"])
        assert code == 0
        assert len(rows) == 3

    def test_help_short_h(self, capsys, tmp_path):
        assert search_mod.main(["-h"]) == 0
        assert "Usage" in capsys.readouterr().out

    def test_unknown_long_with_eq(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code = search_mod.main(["--root", str(d), "--bogus=1", "hello"])
        assert code == 2

    def test_bad_regex_pattern(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        # Некорректная регулярка — ошибка backend, а не "0 hits".
        code = search_mod.main(["--root", str(d), "-o", "("])
        assert code == 2


class TestGrepFallback:
    """Ветка grep (rg не найден): флаги уходят в GNU grep."""

    def _fallback(self, monkeypatch):
        monkeypatch.setattr(search_mod, "_find_rg", lambda: False)

    def test_fallback_flags(self, capsys, tmp_path, monkeypatch):
        self._fallback(monkeypatch)
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--root", str(d), "--flat", "-i", "-w", "-x",
                                     "CAT UPPER"])
        assert code == 0
        assert len(rows) == 1

    def test_fallback_invert_exclude(self, capsys, tmp_path, monkeypatch):
        self._fallback(monkeypatch)
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--root", str(d), "--flat", "-v", "--exclude",
                                     "sub", "hello"])
        assert code == 0
        assert all("sub" not in r["file"] for r in rows)
        assert len(rows) == 4          # a: 3, b: 1, sub исключён

    def test_fallback_fixed(self, capsys, tmp_path, monkeypatch):
        self._fallback(monkeypatch)
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--root", str(d), "--flat", "-F", "foo.bar"])
        assert code == 0
        assert len(rows) == 1

    def test_fallback_results_mode(self, capsys, tmp_path, monkeypatch):
        self._fallback(monkeypatch)
        from multi_cli import store
        store.spill("fb1", "stdout", "fb_needle here\n")
        code, rows, _ = run(capsys, ["--results", "--pattern", "fb_needle",
                                     "--flat"])
        assert code == 0
        assert any("fb1.stdout" in r["file"] for r in rows)


class TestLimitsCtx:
    def test_apply_limits_truncates_ctx(self):
        ranked = [
            {"file": "f", "line": 1, "match": "m",
             "ctx_before": [{"line": 0, "text": "x" * 100}],
             "ctx_after": [{"line": 2, "text": "short"}]},
        ]
        shown, skipped = search_mod._apply_limits(ranked, 5, 10, 20)
        assert skipped == 0
        assert len(shown[0]["ctx_before"][0]["text"]) <= 20
        assert shown[0]["ctx_after"][0]["text"] == "short"


class TestCoverageEdges:
    """Тонкие ветки: контекст только в одну сторону, fallback-детали."""

    def test_context_after_only(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--root", str(d), "-A1", "--flat",
                                     "hello"])
        assert code == 0
        r = next(x for x in rows if x["file"].endswith("a.txt"))
        assert r["ctx_after"][0]["line"] == 2
        assert "ctx_before" not in r

    def test_context_before_only(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--root", str(d), "-B1", "--flat",
                                     "foo.bar"])
        assert code == 0
        r = rows[0]
        assert r["ctx_before"][0]["line"] == 3     # CAT upper
        assert "ctx_after" not in r

    def test_fallback_uppercase_no_i(self, capsys, tmp_path, monkeypatch):
        monkeypatch.setattr(search_mod, "_find_rg", lambda: False)
        d = make_tree(tmp_path)
        code, rows, _ = run(capsys, ["--root", str(d), "--flat", "CAT"])
        assert code == 0
        # без -i: только CAT (регистрозависимо), умный кейс fallback-а
        assert len(rows) == 1

    def test_fallback_glob_exclude(self, capsys, tmp_path, monkeypatch):
        monkeypatch.setattr(search_mod, "_find_rg", lambda: False)
        d = make_tree(tmp_path)
        code = search_mod.main(["--root", str(d), "--exclude=*.txt",
                                "hello"])
        assert code == 1               # все txt исключены

    def test_only_matching_unmappable_regex(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        # \p{L} понимает rg, но не Python re → reg None → continue
        code, rows, _ = run(capsys, ["--root", str(d), "--flat", "-o",
                                     r"\p{L}+"])
        assert code == 0
        # Rust regex extracts words using rg's own submatches.
        assert all(r["match"].isalpha() for r in rows)

    def test_only_matching_second_reg(self, capsys, tmp_path):
        d = make_tree(tmp_path)
        # первый паттерн не ищет ничего → извлекает второй
        code, rows, _ = run(capsys, ["--root", str(d), "--flat", "-o",
                                     "zzz", "hello"])
        assert code == 0
        assert all(r["match"] == "hello" for r in rows)


def test_double_dash_accepts_dash_and_help_literals(capsys, tmp_path):
    d=tmp_path/'src'; d.mkdir(); (d/'file.txt').write_text('-needle\n--help\n')
    for pattern in ('-needle','--help'):
        code, rows, _ = run(capsys, ['--root',str(d),'--flat','--',pattern])
        assert code==0 and any(pattern in row['match'] for row in rows)
    code, rows, _ = run(capsys, ['--root',str(d),'--flat','--','-missing'])
    assert code==1 and not rows


@pytest.mark.parametrize('flag', ['--ignore-case=false','--flat=true','--count=0'])
def test_boolean_option_with_equals_is_rejected(capsys,tmp_path,flag):
    d=tmp_path/'src'; d.mkdir(); (d/'file').write_text('match\n')
    assert search_mod.main(['--root',str(d),flag,'match'])==2
    assert 'does not accept a value' in capsys.readouterr().out


def test_files_with_matches_wins_over_count(capsys,tmp_path):
    d=tmp_path/'src'; d.mkdir(); (d/'file').write_text('match\n')
    code, rows, meta=run(capsys,['--root',str(d),'-cl','match'])
    assert code==0 and len(rows)==1 and set(rows[0])=={'file'}
    assert meta['mode']=='files-with-matches'


@pytest.mark.parametrize('fallback', [False, True])
def test_backend_regex_error_is_not_no_hits(capsys,monkeypatch,tmp_path,fallback):
    d=tmp_path/'src'; d.mkdir(); (d/'file').write_text('abc\n')
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    assert search_mod.main(['--root',str(d),'--flat','('])==2
    assert 'search backend:' in capsys.readouterr().out


@pytest.mark.parametrize('fallback', [False, True])
def test_backend_errors_do_not_silently_return_partial_results(capsys,monkeypatch,tmp_path,fallback):
    import subprocess
    d=tmp_path/'src'; d.mkdir()
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    monkeypatch.setattr(search_mod.subprocess,'run',lambda *a,**k: subprocess.CompletedProcess(a,2,'some partial output','permission denied'))
    assert search_mod.main(['--root',str(d),'--flat','needle'])==2
    assert 'permission denied' in capsys.readouterr().out


@pytest.mark.parametrize('fallback', [False, True])
def test_backend_errors_without_stderr_have_fallback_message(capsys,monkeypatch,tmp_path,fallback):
    import subprocess
    d=tmp_path/'src'; d.mkdir()
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    monkeypatch.setattr(search_mod.subprocess,'run',lambda *a,**k: subprocess.CompletedProcess(a,2,'',''))
    assert search_mod.main(['--root',str(d),'--flat','needle'])==2
    assert 'exited 2' in capsys.readouterr().out


def test_invert_checks_later_lines_not_first_matching_prefix(capsys,tmp_path):
    d=tmp_path/'src'; d.mkdir(); (d/'f').write_text('hit\n'*25+'keep\n')
    code, rows, _=run(capsys,['--root',str(d),'--flat','-v','hit'])
    assert code==0 and [x['match'] for x in rows]==['keep']


def test_invert_uses_backend_smartcase_for_multiple_patterns(capsys,tmp_path):
    d=tmp_path/'src'; d.mkdir(); (d/'f').write_text('ALPHA\n')
    code, rows, _=run(capsys,['--root',str(d),'--flat','-v','-e','alpha','-e','NOMATCH'])
    assert code==0 and rows[0]['match']=='ALPHA'


def test_invert_rejects_bad_regex(capsys,tmp_path):
    d=tmp_path/'src'; d.mkdir(); (d/'f').write_text('abc\n')
    assert search_mod.main(['--root',str(d),'--flat','-v','('])==2
    assert 'search backend' in capsys.readouterr().out


def test_count_ignores_view_limit(capsys,tmp_path):
    d=tmp_path/'src'; d.mkdir(); (d/'f').write_text('hit\n'*40)
    code,rows,meta=run(capsys,['--root',str(d),'-c','hit'])
    assert code==0 and rows[0]['count']==40 and meta['total']==40


def test_fallback_handles_colons_in_paths_and_matching_text(capsys, monkeypatch,tmp_path):
    monkeypatch.setattr(search_mod,'_find_rg', lambda:False)
    d=tmp_path/'colon:dir'; d.mkdir(); (d/'a:1:file').write_text('prefix:needle:23:tail\n')
    code,rows,_=run(capsys,['--root',str(d),'--flat','needle'])
    assert code==0 and rows[0]['match']=='prefix:needle:23:tail'
    assert rows[0]['file'].endswith('a:1:file') and rows[0]['line']==1


def test_rg_context_includes_other_matching_lines(capsys,tmp_path):
    if not search_mod._find_rg():
        import pytest
        pytest.skip('rg required')
    d=tmp_path/'src'; d.mkdir(); (d/'f').write_text('alpha one\nalpha two\n')
    code,rows,_=run(capsys,['--root',str(d),'--flat','--rank','none','-C1','alpha'])
    assert code==0
    assert rows[0]['ctx_after'][0]['text']=='alpha two'
    assert rows[1]['ctx_before'][0]['text']=='alpha one'


def test_output_write_failure_is_reported(capsys,tmp_path):
    d=tmp_path/'src'; d.mkdir(); (d/'f').write_text('needle\n')
    blocked=tmp_path/'file'; blocked.write_text('x')
    assert search_mod.main(['--root',str(d),'--flat','--output',str(blocked/'out'),'needle'])==2
    captured=capsys.readouterr()
    assert 'search I/O' in captured.out and 'Traceback' not in captured.err


@pytest.mark.parametrize('fallback', [False, True])
def test_invert_reports_invalid_regex_for_each_backend(capsys, monkeypatch, tmp_path, fallback):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    d = tmp_path / 'src'; d.mkdir(); (d / 'f').write_text('abc\n')
    assert search_mod.main(['--root', str(d), '--flat', '-v', '(']) == 2
    assert 'search backend' in capsys.readouterr().out


def test_invert_uses_rg_unicode_regex(capsys, tmp_path):
    if not search_mod._find_rg():
        pytest.skip('rg required')
    d = tmp_path / 'src'; d.mkdir(); (d / 'f').write_text('éclair\n123\n')
    code, rows, _ = run(capsys, ['--root', str(d), '--flat', '-v', r'\p{L}+'])
    assert code == 0 and [r['match'] for r in rows] == ['123']


@pytest.mark.parametrize('fallback', [False, True])
def test_only_matching_all_nonempty_substrings_and_invert(capsys, monkeypatch, tmp_path, fallback):
    if fallback: monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    d=tmp_path/'src'; d.mkdir(); (d/'f').write_text('hit hit hit\nno\n')
    rc,rows,_=run(capsys,['--root',str(d),'--flat','--rank','none','-o','hit'])
    assert rc==0 and [r['match'] for r in rows]==['hit','hit','hit']
    rc,rows,_=run(capsys,['--root',str(d),'--flat','-v','-o','hit'])
    assert rc==0 and rows==[]
    rc,rows,_=run(capsys,['--root',str(d),'--flat','-o','z*'])
    assert rc==0 and rows==[]
    rc,rows,_=run(capsys,['--root',str(d),'--flat','-o','-c','hit'])
    assert rc==0 and rows[0]['count']==1


def test_rg_binary_encoded_submatch_is_decoded(monkeypatch, tmp_path):
    import base64, subprocess
    data={'type':'match','data':{'path':{'text':'file'},'line_number':1,
          'lines':{'text':'a'},'submatches':[{'match':{'bytes':base64.b64encode(b'abc').decode()}},
                                               {'match':{'text':''}}]}}
    monkeypatch.setattr(search_mod.subprocess,'run',lambda *a,**k: subprocess.CompletedProcess(a,0,json.dumps(data),'') )
    matches=search_mod._rg_run(str(tmp_path),['x'],[],5,0,submatches=True)
    assert matches[0]['_submatches']==['abc']


def test_fallback_only_matching_second_backend_failure(capsys,monkeypatch,tmp_path):
    monkeypatch.setattr(search_mod,'_find_rg',lambda:False)
    def fake(*args,**kwargs):
        if kwargs.get('only_matching'): raise search_mod.SearchBackendError('permission denied')
        return [{'file':str(tmp_path/'f'),'line':1,'match':'hit'}]
    monkeypatch.setattr(search_mod,'_grep_run',fake)
    assert search_mod.main(['--root',str(tmp_path),'--flat','-o','hit'])==2
    assert 'permission denied' in capsys.readouterr().out


@pytest.mark.parametrize('fallback',[False,True])
def test_search_excludes_configured_spill_but_results_can_include_it(capsys,monkeypatch,tmp_path,fallback):
    if fallback: monkeypatch.setattr(search_mod,'_find_rg',lambda:False)
    d=tmp_path/'root'; d.mkdir(); spill=d/'custom'; spill.mkdir()
    monkeypatch.setenv('MULTI_CLI_RESULTS',str(spill))
    (spill/'stored.stdout').write_text('unique_needle\n')
    code,rows,_=run(capsys,['--root',str(d),'--flat','unique_needle'])
    assert code==1 and rows==[]
    code,rows,_=run(capsys,['--root',str(d),'--flat','--results','unique_needle'])
    assert code==0 and any(r['match']=='unique_needle' for r in rows)


def test_grep_fallback_excludes_vendor(capsys,monkeypatch,tmp_path):
    monkeypatch.setattr(search_mod,'_find_rg',lambda:False)
    d=tmp_path/'src'; (d/'vendor').mkdir(parents=True)
    (d/'vendor'/'x').write_text('unique_needle\n')
    assert run(capsys,['--root',str(d),'--flat','unique_needle'])[0]==1


def test_search_does_not_drop_unresolvable_path(monkeypatch):
    from pathlib import Path
    monkeypatch.setattr(Path,'resolve',lambda self: (_ for _ in ()).throw(OSError('broken')))
    assert search_mod._outside_spill('anything')


def test_fallback_only_matching_word_line_case_keeps_all_matches(capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    d = tmp_path / '\nroot'; d.mkdir()
    target = d / '\nname:with-newline'; target.write_text('Alpha\nALPHA\nalpha\n')
    code, rows, _ = run(capsys, ['--root', str(d), '--flat', '--rank', 'none',
                                '-i', '-w', '-x', '-o', 'Alpha'])
    assert code == 0
    assert [(r['file'], r['line'], r['match']) for r in rows] == [
        (str(target), 1, 'Alpha'), (str(target), 2, 'ALPHA'), (str(target), 3, 'alpha')]


@pytest.mark.parametrize('fallback', [False, True])
@pytest.mark.parametrize('flat', [False, True])
def test_search_totals_and_spill_include_all_results_despite_view_limits(capsys, monkeypatch, tmp_path, fallback, flat):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    d = tmp_path / 'src'; d.mkdir()
    (d / 'f').write_text(''.join(f'needle-{i:02d}-' + 'z' * 30 + '\n' for i in range(40)))
    args = ['--root', str(d), '--rank', 'none', '--max-per-file', '2',
            '--max-total', '3', '--truncate', '10', 'needle']
    if flat:
        args.insert(0, '--flat')
    rc, rows, meta = run(capsys, args)
    assert rc == 0 and meta['total'] == 40
    full = [json.loads(line) for line in Path(meta['matches_file']['path']).read_text().splitlines()]
    assert len(full) == 40 and full[-1]['match'] == 'needle-39-' + 'z' * 30
    if flat:
        assert len(rows) == 2 and meta['shown'] == 2 and meta['skipped'] == 38


@pytest.mark.parametrize('fallback', [False, True])
@pytest.mark.parametrize('long_match', [False, True])
def test_strict_limits_spills_instead_of_truncated_match_or_context(capsys, monkeypatch, tmp_path, fallback, long_match):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    source = tmp_path / 'source.txt'
    match = 'needle' + ('x' * 60 if long_match else '')
    source.write_text('long context ' + 'z' * 60 + '\n' + match + '\n')
    rc, rows, meta = run(capsys, ['--root', str(tmp_path), '--include', 'source.txt',
                                   '--flat', '--strict-limits', '--truncate', '20', '-B1', 'needle'])
    assert rc == 0 and rows == [] and meta['truncated'] and meta['shown'] == 0
    full = [json.loads(line) for line in Path(meta['matches_file']['path']).read_text().splitlines()]
    assert full[0]['match'] == match
    assert full[0]['ctx_before'][0]['text'] == 'long context ' + 'z' * 60


@pytest.mark.parametrize('fallback', [False, True])
@pytest.mark.parametrize('flags', [['--flat'], [], ['--flat', '--strict-limits', '--max-total', '0']])
def test_search_spills_survive_subsequent_search(tmp_path, capsys, monkeypatch, fallback, flags):
    monkeypatch.setattr(search_mod, '_find_rg', lambda: not fallback)
    root = tmp_path/'source'; root.mkdir()
    (root/'input.txt').write_text('first needle\nsecond needle\n')
    args = ['--root', str(root), '--rank', 'none', *flags]
    rc, _, a = run(capsys, [*args, '--pattern', 'first'])
    assert rc == 0
    old = Path(a['matches_file']['path']); content = old.read_bytes()
    rc, _, b = run(capsys, [*args, '--pattern', 'second'])
    assert rc == 0 and b['matches_file']['path'] != str(old)
    assert old.read_bytes() == content and b'second needle' not in content
    assert b'second needle' in Path(b['matches_file']['path']).read_bytes()
    assert old.stat().st_mode & 0o777 == 0o600


def test_search_output_replaces_symlink_not_target(tmp_path, capsys):
    root=tmp_path/'source'; root.mkdir(); (root/'input').write_text('needle\n')
    victim=tmp_path/'victim'; victim.write_text('do not change')
    output=tmp_path/'output'; output.symlink_to(victim)
    rc, _, meta=run(capsys, ['--root',str(root),'--pattern','needle','--output',str(output)])
    assert rc == 0 and victim.read_text() == 'do not change'
    assert not output.is_symlink() and 'needle' in output.read_text()
    assert meta['matches_file']['path'] == str(output)


def test_failed_search_output_replace_preserves_previous_file(tmp_path, capsys, monkeypatch):
    root=tmp_path/'source'; root.mkdir(); (root/'input').write_text('needle\n')
    output=tmp_path/'output'; output.write_text('previous')
    def fail(*args): raise OSError('disk error')
    monkeypatch.setattr(search_mod.store.os, 'replace', fail)
    rc, _, meta=run(capsys, ['--root',str(root),'--pattern','needle','--output',str(output)])
    assert rc == 2 and output.read_text() == 'previous'
    assert not list(tmp_path.glob('.tmp-*'))


def test_parallel_searches_publish_separate_complete_files(tmp_path):
    import concurrent.futures
    import hashlib
    import os
    import subprocess
    import sys
    root = tmp_path/'source'; root.mkdir()
    for i in range(6):
        (root/f'{i}.txt').write_text(f'needle-{i}\n')
    env = dict(os.environ, PYTHONPATH=str(Path(search_mod.__file__).resolve().parent.parent))
    def search(i):
        proc = subprocess.run([sys.executable, '-m', 'multi_cli.search', '--root', str(root),
                               '--pattern', f'needle-{i}', '--flat'],
                              capture_output=True, text=True, env=env, check=True)
        meta = json.loads(proc.stdout.splitlines()[-1])['_meta']['matches_file']
        return i, meta
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(search, range(6)))
    assert len({meta['path'] for _, meta in results}) == 6
    for i, meta in results:
        raw = Path(meta['path']).read_bytes()
        assert len(raw) == meta['bytes'] and hashlib.sha256(raw).hexdigest() == meta['sha256']
        assert json.loads(raw)['match'] == f'needle-{i}'


def test_overflow_spills_survive_later_search(tmp_path, capsys, cfg_factory):
    cfg_factory({'max_files_per_dir':1})
    root=tmp_path/'source'; root.mkdir()
    for i in range(3): (root/f'{i}.txt').write_text('first second\n')
    args=['--root',str(root),'--rank','none']
    rc, _, a=run(capsys,[*args,'--pattern','first'])
    assert rc == 0 and 'overflow_file' in a
    old=Path(a['overflow_file']['path']); original=old.read_bytes()
    rc, _, b=run(capsys,[*args,'--pattern','second'])
    assert rc == 0 and b['overflow_file']['path'] != str(old)
    assert old.read_bytes() == original and b'first' in original


def test_rg_non_utf8_content_is_visible_not_empty(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(search_mod, '_find_rg', lambda: True)
    root = tmp_path/'src'; root.mkdir()
    (root/'input').write_bytes(b'needle invalid \xff byte\n')
    rc, rows, meta = run(capsys, ['--root',str(root),'--flat','--rank','none','--pattern','needle'])
    assert rc == 0 and rows[0]['match'] == 'needle invalid \ufffd byte'
    full = json.loads(Path(meta['matches_file']['path']).read_text())
    assert full['match'] == rows[0]['match']


@pytest.mark.parametrize('fallback', [False, True])
@pytest.mark.parametrize('flags', [['--flat'], ['--count']])
def test_non_utf8_file_names_fail_explicitly(tmp_path, capsys, monkeypatch, fallback, flags):
    import os
    monkeypatch.setattr(search_mod, '_find_rg', lambda: not fallback)
    root = tmp_path/'src'; root.mkdir()
    name = os.fsencode(root) + b'/bad-\xff.txt'
    with open(name, 'wb') as f: f.write(b'needle\n')
    rc, rows, _ = run(capsys, ['--root',str(root),'--pattern','needle',*flags])
    assert rc == 2 and 'non-UTF-8' in rows[0]['error']


def test_rg_rejects_invalid_base64_in_backend_event():
    with pytest.raises(search_mod.SearchBackendError):
        search_mod._rg_text_field({'bytes':'%%%'}, path=True)


def test_backend_error_text_replaces_invalid_byte():
    assert search_mod._display_backend_text('bad\udcff') == 'bad\ufffd'


def test_fallback_decodes_non_utf8_content_when_backend_emits_it(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(search_mod.subprocess, 'run', lambda *a, **k: SimpleNamespace(
        returncode=0, stdout='src/file\0' + '1:needle \udcff\n', stderr=''))
    matches = search_mod._grep_run('src', ['needle'], [], results=True)
    assert matches == [{'file':'src/file', 'line':1, 'match':'needle \ufffd'}]


@pytest.mark.parametrize('fallback', [False, True])
@pytest.mark.parametrize('root_name', ['visible-root', '.explicit-root'])
@pytest.mark.parametrize('mode', ['--flat', '--only-matching', '--count'])
def test_default_hidden_entries_excluded_but_explicit_hidden_root_is_searched(
        tmp_path, monkeypatch, capsys, fallback, root_name, mode):
    root=tmp_path/root_name; root.mkdir()
    (root/'shown.txt').write_text('needle needle\n')
    (root/'.hidden.txt').write_text('needle\n')
    (root/'nested').mkdir(); (root/'nested'/'visible.txt').write_text('needle\n')
    (root/'.private').mkdir(); (root/'.private'/'hit.txt').write_text('needle\n')
    (root/'nested'/'.private').mkdir(); (root/'nested'/'.private'/'hit.txt').write_text('needle\n')
    monkeypatch.setattr(search_mod,'_find_rg',lambda: not fallback)
    flags = ['--flat', mode] if mode == '--only-matching' else [mode]
    rc, rows, _ = run(capsys, ['--root',str(root),*flags,'--rank','none','needle'])
    assert rc == 0
    assert {Path(row['file']).relative_to(root).as_posix() for row in rows} == {
        'shown.txt', 'nested/visible.txt'}
    if mode == '--count':
        assert {Path(row['file']).name:row['count'] for row in rows} == {
            'shown.txt':1, 'visible.txt':1}


@pytest.mark.parametrize('fallback', [False, True])
def test_hidden_file_can_be_selected_by_basename_include(tmp_path,monkeypatch,capsys,fallback):
    root=tmp_path/'root'; root.mkdir()
    (root/'.secret.txt').write_text('needle\n')
    (root/'regular.txt').write_text('needle\n')
    monkeypatch.setattr(search_mod,'_find_rg',lambda: not fallback)
    rc, rows, _ = run(capsys,['--root',str(root),'--include','*.txt','--flat','needle'])
    assert rc==0 and {Path(row['file']).name for row in rows} == {'.secret.txt','regular.txt'}


def test_fallback_default_dot_root_keeps_visible_children(tmp_path,monkeypatch,capsys):
    root=tmp_path/'root'; root.mkdir()
    (root/'visible').write_text('needle\n')
    (root/'.hidden').mkdir(); (root/'.hidden'/'hit').write_text('needle\n')
    monkeypatch.chdir(root); monkeypatch.setattr(search_mod,'_find_rg',lambda:False)
    # A grep-compatible recursive call sets the explicit current directory.
    rc, rows, _ = run(capsys,['-r','--flat','needle'])
    assert rc==0 and {Path(row['file']).name for row in rows}=={'visible'}
    assert search_mod._fallback_hidden_args('.',[]) == ['--exclude=.*']


@pytest.mark.parametrize('fallback',[False,True])
@pytest.mark.parametrize('root_form',['dot','parent','hidden-ancestor'])
def test_explicit_root_components_not_pruned(tmp_path,monkeypatch,capsys,fallback,root_form):
    root=tmp_path/'visible'; root.mkdir(); (root/'shown.txt').write_text('needle\n')
    (root/'.hidden').mkdir(); (root/'.hidden'/'hit.txt').write_text('needle\n')
    ancestor=tmp_path/'.ancestor'; ancestor.mkdir(); nested=ancestor/'nested'; nested.mkdir()
    (nested/'shown.txt').write_text('needle\n')
    (nested/'.hidden').mkdir(); (nested/'.hidden'/'hit.txt').write_text('needle\n')
    paths={'dot':str(root)+'/.' ,'parent':str(root)+'/../visible',
           'hidden-ancestor':str(nested)}
    monkeypatch.setattr(search_mod,'_find_rg',lambda:not fallback)
    for flags in (['--flat'],['--count']):
        rc,rows,_=run(capsys,['--root',paths[root_form],*flags,'needle'])
        assert rc==0 and len(rows)==1 and Path(rows[0]['file']).name=='shown.txt'


@pytest.mark.parametrize('directory',['vendor','dist','build','.venv'])
@pytest.mark.parametrize('include',[[],['*.txt']])
def test_system_exclusions_when_root_is_inside_excluded_directory(tmp_path,directory,include):
    root=tmp_path/directory/'nested'; root.mkdir(parents=True)
    (root/'found.txt').write_text('needle\n')
    # Direct backend checks cover both regular matches and zero-count enumeration.
    assert search_mod._rg_run(str(root),['needle'],include,None,0,results=True)==[]
    assert search_mod._grep_run(str(root),['needle'],include,results=True)==[]
    assert search_mod._count_files(str(root),include,(),True,True)==[]
    assert search_mod._count_files(str(root),include,(),True,False)==[]


def test_fallback_system_exclusions_keep_lexical_parent_components(tmp_path):
    (tmp_path/'vendor').mkdir(); (tmp_path/'normal').mkdir()
    (tmp_path/'normal'/'found.txt').write_text('needle\n')
    root=str(tmp_path/'vendor')+'/../normal'
    assert search_mod._rg_run(root,['needle'],[],None,0,results=True)==[]
    assert search_mod._grep_run(root,['needle'],[],results=True)==[]
    assert search_mod._count_files(root,[],(),True,True)==[]
    assert search_mod._count_files(root,[],(),True,False)==[]


@pytest.mark.parametrize('fallback',[False,True])
@pytest.mark.parametrize('mode',[['--flat'],['--flat','--only-matching'],['--count']])
def test_include_does_not_override_explicit_exclusion(tmp_path,monkeypatch,capsys,fallback,mode):
    root=tmp_path/'src'; root.mkdir()
    (root/'keep.txt').write_text('needle needle\n')
    (root/'secret.txt').write_text('needle\n')
    (root/'notmatched.txt').write_text('other\n')
    monkeypatch.setattr(search_mod,'_find_rg',lambda:not fallback)
    rc,rows,_=run(capsys,['--root',str(root),'--include','*.txt',
                          '--exclude','secret.txt',*mode,'needle'])
    assert rc==0 and rows
    names={Path(row['file']).name for row in rows}
    assert 'secret.txt' not in names and 'keep.txt' in names
    if '--count' in mode:
        assert names=={'keep.txt','notmatched.txt'}


@pytest.mark.parametrize('fallback',[False,True])
@pytest.mark.parametrize('pattern',['*.tmp','dir.?mp'])
@pytest.mark.parametrize('flags',[['--flat'],['--flat','-o'],['--count']])
def test_simple_excluded_directory_glob_and_explicit_root(tmp_path,monkeypatch,capsys,fallback,pattern,flags):
    root=tmp_path/'tree'; root.mkdir()
    (root/'keep.txt').write_text('needle\n')
    excluded=root/'dir.tmp'; excluded.mkdir()
    (excluded/'hit.txt').write_text('needle\n')
    (excluded/'empty.txt').write_text('other\n')
    monkeypatch.setattr(search_mod,'_find_rg',lambda:not fallback)
    opts=['--include','*.txt','--exclude',pattern,*flags,'needle']
    rc,rows,_=run(capsys,['--root',str(root),*opts])
    assert rc==0 and {Path(row['file']).name for row in rows}=={'keep.txt'}
    rc,rows,_=run(capsys,['--root',str(excluded),*opts])
    assert rc==0 and 'hit.txt' in {Path(row['file']).name for row in rows}
    if '--count' in flags:
        assert {Path(row['file']).name for row in rows}=={'hit.txt','empty.txt'}


@pytest.mark.parametrize('fallback',[False,True])
@pytest.mark.parametrize('root,expected',[('dir.tmp',False),('./dir.tmp',False),('nested/dir.tmp',True)])
def test_question_glob_anchored_rule_with_relative_root(tmp_path,monkeypatch,capsys,fallback,root,expected):
    for directory in (tmp_path/'dir.tmp',tmp_path/'nested'/'dir.tmp'):
        directory.mkdir(parents=True); (directory/'hit.txt').write_text('needle\n')
    monkeypatch.chdir(tmp_path); monkeypatch.setattr(search_mod,'_find_rg',lambda:not fallback)
    for flags in (['--flat'],['--count']):
        rc,rows,_=run(capsys,['--root',root,'--exclude','dir.?mp',*flags,'needle'])
        assert rc==(0 if expected else 1)
        assert bool(rows)==expected


@pytest.mark.parametrize('fallback',[False,True])
@pytest.mark.parametrize('name',['same.txt','foo[1].txt','aster*.txt','brace{a}.txt','back\\slash.txt','.hidden.txt'])
@pytest.mark.parametrize('mode',[['--flat'],['--flat','-o'],['--count']])
def test_positional_file_searches_exact_file_not_glob_or_subtree(tmp_path,monkeypatch,capsys,fallback,name,mode):
    root=tmp_path/'src'; root.mkdir(); (root/'sub').mkdir()
    target=root/name; target.write_text('needle\n')
    (root/'sub'/name).write_text('needle\n')
    monkeypatch.setattr(search_mod,'_find_rg',lambda:not fallback)
    rc,rows,_=run(capsys,[*mode,'-e','needle',str(target)])
    assert rc==0 and len(rows)==1 and rows[0]['file']==str(target)


@pytest.mark.parametrize('fallback',[False,True])
def test_multiple_positional_files_are_exact_and_zero_counts_survive(tmp_path,monkeypatch,capsys,fallback):
    root=tmp_path/'src'; root.mkdir(); (root/'sub').mkdir()
    first=root/'f[1].txt'; second=root/'f*.txt'
    first.write_text('needle\n'); second.write_text('other\n')
    (root/'sub'/'f[1].txt').write_text('needle\n')
    monkeypatch.setattr(search_mod,'_find_rg',lambda:not fallback)
    rc,rows,_=run(capsys,['--count','-e','needle',str(first),str(second)])
    assert rc==0 and {r['file']:r['count'] for r in rows}=={str(first):1,str(second):0}


@pytest.mark.parametrize('flag',['--include','--exclude','--results'])
def test_positional_files_with_globs_or_results_fail_closed(tmp_path,capsys,flag):
    f=tmp_path/'a'; f.write_text('needle')
    flags=[flag] if flag=='--results' else [flag,'*.txt']
    rc,rows,_=run(capsys,[*flags,'-e','needle',str(f)])
    assert rc==2 and 'positional files cannot be combined' in rows[0]['error']


def test_positional_file_under_system_exclusion_or_spill_rejected(tmp_path,capsys):
    from multi_cli import store
    (tmp_path/'vendor').mkdir(); source=tmp_path/'vendor'/'secret'; source.write_text('needle')
    spill=Path(store.spill('x','stdout','needle')['path'])
    for target in (source,spill):
        rc,rows,_=run(capsys,['-e','needle',str(target)])
        assert rc==2 and 'excluded from ordinary search' in rows[0]['error']


@pytest.mark.parametrize('fallback',[False,True])
@pytest.mark.parametrize('flags',[['--flat'],['--flat','-o'],['--count']])
def test_root_starting_with_dash_is_not_backend_option(tmp_path,monkeypatch,capsys,fallback,flags):
    root=tmp_path/'-root'; root.mkdir(); (root/'a.txt').write_text('needle\n')
    monkeypatch.chdir(tmp_path); monkeypatch.setattr(search_mod,'_find_rg',lambda:not fallback)
    rc,rows,_=run(capsys,['--root=-root',*flags,'needle'])
    assert rc==0 and len(rows)==1 and Path(rows[0]['file']).name=='a.txt'


@pytest.mark.parametrize('fallback', [False, True])
@pytest.mark.parametrize('kind', ['missing-file', 'missing-dir', 'existing-and-missing'])
def test_recursive_explicit_pattern_missing_paths_never_broaden_search(
        tmp_path, monkeypatch, capsys, fallback, kind):
    monkeypatch.setattr(search_mod, '_find_rg', lambda: not fallback)
    (tmp_path/'outside.txt').write_text('needle\n')
    existing=tmp_path/'existing.txt'; existing.write_text('needle\n')
    missing=(tmp_path/'absent' if kind == 'missing-dir' else tmp_path/'absent.txt')
    paths=[str(existing), str(missing)] if kind == 'existing-and-missing' else [str(missing)]
    rc, rows, _ = run(capsys, ['-r', '-e', 'needle', '--flat', *paths])
    assert rc == 2
    assert len(rows) == 1 and 'error' in rows[0]
    assert not list(tmp_path.glob('**/matches-*.jsonl'))


@pytest.mark.parametrize('fallback', [False, True])
def test_recursive_explicit_pattern_and_existing_directory(tmp_path, monkeypatch, capsys, fallback):
    monkeypatch.setattr(search_mod, '_find_rg', lambda: not fallback)
    (tmp_path/'outside.txt').write_text('needle\n')
    inside=tmp_path/'inside'; inside.mkdir(); (inside/'hit').write_text('needle\n')
    rc, rows, meta = run(capsys, ['-r','-e','needle','--flat',str(inside)])
    assert rc == 0 and meta['patterns'] == 1
    assert {r['file'] for r in rows} == {str(inside/'hit')}


@pytest.mark.parametrize('mode', ['--flat', '--only-matching', '--count'])
@pytest.mark.parametrize('second_pattern', ['123', '[0-9]+', '^...$'])
def test_fallback_smart_case_with_caseless_pattern(tmp_path, monkeypatch, capsys, mode, second_pattern):
    source=tmp_path/'source'; source.mkdir()
    (source/'input.txt').write_text('NEEDLE\n123\n')
    args=['--root',str(source),'--rank','none',mode,'-e','needle','-e',second_pattern]
    if mode == '--only-matching': args.append('--flat')
    monkeypatch.setattr(search_mod,'_find_rg',lambda: True)
    rg_rc,rg_rows,_=run(capsys,args)
    monkeypatch.setattr(search_mod,'_find_rg',lambda: False)
    grep_rc,grep_rows,_=run(capsys,args)
    assert rg_rc==grep_rc==0
    assert rg_rows == grep_rows
    if mode == '--count':
        assert rg_rows[0]['count']==2
    else:
        assert any(row['line']==1 for row in rg_rows)


@pytest.mark.parametrize('fallback',[False,True])
@pytest.mark.parametrize('mode',['--flat','--only-matching','--count'])
@pytest.mark.parametrize('include_hidden_dir',[False,True])
def test_basename_includes_only_traverse_matching_hidden_directories(
        tmp_path,monkeypatch,capsys,fallback,mode,include_hidden_dir):
    monkeypatch.setattr(search_mod,'_find_rg',lambda: not fallback)
    root=tmp_path/'root'; root.mkdir()
    names=['visible.txt','.hidden.txt','normal/.hidden.txt',
           '.blocked/hit.txt','.allow.txt/hit.txt',
           '.allow.txt/.inner/secret.txt','.allow.txt/.inner.txt/hit.txt']
    for name in names:
        path=root/name; path.parent.mkdir(parents=True,exist_ok=True); path.write_text('needle\n')
    args=['--root',str(root),'--rank','none',mode,'--include','*.txt']
    if mode=='--only-matching': args.append('--flat')
    if include_hidden_dir: args += ['--include','.*']
    rc,rows,_=run(capsys,[*args,'needle'])
    assert rc==0
    found={str(Path(row['file']).relative_to(root)) for row in rows}
    expected=set(names) if include_hidden_dir else set(names)-{'.blocked/hit.txt','.allow.txt/.inner/secret.txt'}
    assert found==expected


@pytest.mark.parametrize('pattern',['','!hidden','**/*.txt','[a]*','{a,b}','foo\\*'])
def test_complex_include_globs_keep_existing_fallback_behavior(pattern,tmp_path):
    # Only simple basename glob behavior is intentionally aligned here.
    path=tmp_path/'.hidden'/'file.txt'
    assert search_mod._fallback_visible(str(path),str(tmp_path),[pattern])


@pytest.mark.parametrize('fallback',[False,True])
def test_simple_include_can_search_explicit_hidden_root(tmp_path,monkeypatch,capsys,fallback):
    monkeypatch.setattr(search_mod,'_find_rg',lambda: not fallback)
    root=tmp_path/'.root';root.mkdir();(root/'file.txt').write_text('needle\n')
    (root/'.nested').mkdir();(root/'.nested'/'secret.txt').write_text('needle\n')
    rc,rows,_=run(capsys,['--root',str(root),'--flat','--include','*.txt','needle'])
    assert rc==0 and {Path(row['file']).name for row in rows}=={'file.txt'}


@pytest.mark.parametrize('fallback', [False, True])
@pytest.mark.parametrize('phase', ['matches', 'count-files'])
def test_search_date_filter_fails_structured_if_file_disappears(capsys, monkeypatch, tmp_path, fallback, phase):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    source = tmp_path / 'source.txt'
    source.write_text('needle\n' if phase == 'matches' else 'different\n')
    if phase == 'matches':
        method = '_grep_run' if fallback else '_rg_run'
        original = getattr(search_mod, method)
        def disappearing(*args, **kwargs):
            matches = original(*args, **kwargs)
            assert matches and source.exists()
            source.unlink()
            return matches
        monkeypatch.setattr(search_mod, method, disappearing)
    else:
        original = search_mod._count_files
        def disappearing(*args, **kwargs):
            files = original(*args, **kwargs)
            assert str(source) in files
            source.unlink()
            return files
        monkeypatch.setattr(search_mod, '_count_files', disappearing)
    args = ['--root', str(tmp_path), '--since', '2020-01-01', '--flat', 'needle']
    if phase == 'count-files':
        args.insert(0, '--count')
    rc = search_mod.main(args)
    captured = capsys.readouterr()
    assert rc == 2
    assert 'file metadata unavailable' in json.loads(captured.out)['error']
    assert 'Traceback' not in captured.err
    assert not source.exists()


@pytest.mark.parametrize('fallback', [False, True])
@pytest.mark.parametrize('phase', ['matches', 'count-files'])
@pytest.mark.parametrize('bad_time', [float('inf'), float('nan')])
def test_search_date_filter_rejects_unrepresentable_mtime(capsys, monkeypatch, tmp_path, fallback, phase, bad_time):
    from types import SimpleNamespace
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    source = tmp_path / 'source.txt'
    source.write_text('needle\n' if phase == 'matches' else 'different\n')
    real_stat = search_mod.os.stat
    def stat(path, *args, **kwargs):
        if str(path) == str(source):
            return SimpleNamespace(st_mtime=bad_time)
        return real_stat(path, *args, **kwargs)
    method = ('_grep_run' if fallback else '_rg_run') if phase == 'matches' else '_count_files'
    original = getattr(search_mod, method)
    def malformed_time_after_backend(*args, **kwargs):
        output = original(*args, **kwargs)
        monkeypatch.setattr(search_mod.os, 'stat', stat)
        return output
    monkeypatch.setattr(search_mod, method, malformed_time_after_backend)
    args = ['--root', str(tmp_path), '--until', '2100-01-01', '--flat', 'needle']
    if phase == 'count-files':
        args.insert(0, '--count')
    rc = search_mod.main(args)
    captured = capsys.readouterr()
    assert rc == 2
    assert 'file metadata unavailable' in json.loads(captured.out)['error']
    assert 'Traceback' not in captured.err


@pytest.mark.parametrize('fallback', [False, True])
def test_count_date_filter_reads_each_enumerated_mtime_once(capsys, monkeypatch, tmp_path, fallback):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    hit = tmp_path / 'hit.txt'
    miss = tmp_path / 'miss.txt'
    hit.write_text('needle\n')
    miss.write_text('other\n')
    calls = []
    original = search_mod._file_mtime_date
    def counted(path):
        calls.append(path)
        return original(path)
    monkeypatch.setattr(search_mod, '_file_mtime_date', counted)
    code, rows, meta = run(capsys, ['--root', str(tmp_path), '--count',
                                   '--since', '2000-01-01', '--until', '2100-01-01', 'needle'])
    assert code == 0 and meta['total'] == 1
    assert {row['file']: row['count'] for row in rows} == {str(hit): 1, str(miss): 0}
    # hit is checked once as a match and once in the later enumeration.
    assert calls.count(str(hit)) == 2 and calls.count(str(miss)) == 1


@pytest.mark.parametrize('fallback', [False, True])
@pytest.mark.parametrize('first,second', [('2022-01-01', '2020-01-01'), ('2020-01-01', '2022-01-01')])
def test_count_date_filter_rejects_changed_utc_date_between_phases(capsys, monkeypatch, tmp_path, fallback, first, second):
    from datetime import date
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    source = tmp_path / 'source.txt'
    source.write_text('needle\n')
    dates = iter([date.fromisoformat(first), date.fromisoformat(second)])
    monkeypatch.setattr(search_mod, '_file_mtime_date', lambda path: next(dates))
    rc = search_mod.main(['--root', str(tmp_path), '--count', '--since', '2021-01-01', 'needle'])
    captured = capsys.readouterr()
    assert rc == 2
    assert 'file modification date changed' in json.loads(captured.out)['error']
    assert 'Traceback' not in captured.err


@pytest.mark.parametrize('fallback', [False, True])
def test_count_date_filter_rejects_missing_matching_file_in_enumeration(capsys, monkeypatch, tmp_path, fallback):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    source = tmp_path / 'source.txt'
    source.write_text('needle\n')
    monkeypatch.setattr(search_mod, '_count_files', lambda *a, **kw: [])
    rc = search_mod.main(['--root', str(tmp_path), '--count', '--since', '2021-01-01', 'needle'])
    captured = capsys.readouterr()
    assert rc == 2
    assert 'matching file absent from count enumeration' in json.loads(captured.out)['error']


@pytest.mark.parametrize('fallback', [False, True])
@pytest.mark.parametrize('expr,expected,source_selected,output_total,expected_rc', [
    ('|foo', ['foo', 'foo'], 1, 3, 0), ('|bar', ['bar', 'bar'], 2, 4, 0),
    ('|absent', [], 0, 0, 1),
])
def test_only_matching_filter_reports_fragment_counts(capsys, monkeypatch, tmp_path, fallback, expr, expected, source_selected, output_total, expected_rc):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    (tmp_path / 'file.txt').write_text('foo foo bar\nbar\n')
    code, rows, meta = run(capsys, ['--root', str(tmp_path), '--flat', '--rank', 'none',
                                    '--filter', expr, '-o', 'foo|bar'])
    assert code == expected_rc
    assert [row['match'] for row in rows] == expected
    assert meta['filter'] == {'expr': expr, 'matched': source_selected, 'total': 2,
                              'output_matched': len(expected), 'output_total': output_total}
    if expected:
        stored = [json.loads(line) for line in Path(meta['matches_file']['path']).read_text().splitlines()]
        assert [row['match'] for row in stored] == expected


@pytest.mark.parametrize('fallback', [False, True])
def test_only_matching_filter_reports_empty_counts_for_empty_regex_and_no_line(capsys, monkeypatch, tmp_path, fallback):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    (tmp_path / 'file.txt').write_text('abc\n')
    code, rows, meta = run(capsys, ['--root', str(tmp_path), '--flat', '--filter', '|a', '-o', 'z*'])
    assert code == 0 and rows == []
    assert meta['filter'] == {'expr': '|a', 'matched': 1, 'total': 1,
                              'output_matched': 0, 'output_total': 0}
    code, rows, meta = run(capsys, ['--root', str(tmp_path), '--flat', '--filter', '|z', '-o', 'no-match'])
    assert code == 1 and rows == []
    assert meta['filter'] == {'expr': '|z', 'matched': 0, 'total': 0,
                              'output_matched': 0, 'output_total': 0}


@pytest.mark.parametrize('fallback', [False, True])
@pytest.mark.parametrize('flat', [False, True])
def test_only_matching_filter_metadata_survives_strict_limits(capsys, monkeypatch, tmp_path, fallback, flat):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    (tmp_path / 'file.txt').write_text('foo foo bar\n')
    args = ['--root', str(tmp_path), '--filter', '|foo', '--strict-limits',
            '--max-total', '1', '-o', 'foo|bar']
    if flat:
        args.insert(0, '--flat')
    code, rows, meta = run(capsys, args)
    assert code == 0 and rows == [] and meta['truncated']
    assert meta['filter'] == {'expr': '|foo', 'matched': 1, 'total': 1,
                              'output_matched': 2, 'output_total': 3}
    full = [json.loads(line) for line in Path(meta['matches_file']['path']).read_text().splitlines()]
    assert [row['match'] for row in full] == ['foo', 'foo']


@pytest.mark.parametrize('fallback', [False, True])
def test_only_matching_filter_empty_invert_and_count_override(capsys, monkeypatch, tmp_path, fallback):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    (tmp_path / 'file.txt').write_text('foo foo bar\nbar\n')
    code, rows, meta = run(capsys, ['--root', str(tmp_path), '--flat', '--filter', '|bar', '-v', '-o', 'foo'])
    assert code == 0 and rows == []
    assert meta['filter'] == {'expr': '|bar', 'matched': 1, 'total': 1,
                              'output_matched': 0, 'output_total': 0}
    code, rows, meta = run(capsys, ['--root', str(tmp_path), '--filter', '|foo', '-o', '-c', 'foo'])
    assert code == 0 and rows[0]['count'] == 1
    assert meta['filter'] == {'expr': '|foo', 'matched': 1, 'total': 1}


@pytest.mark.parametrize('fallback', [False, True])
@pytest.mark.parametrize('only', [False, True])
def test_strict_filter_flat_never_emits_truncated_nonmatching_row(capsys, monkeypatch, tmp_path, fallback, only):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    source = tmp_path / 'source.txt'
    if only:
        source.write_text('KEEPxxxxxxxxxxxxxxxxtarget\nKEEPtarget\n')
        pattern, expr = 'KEEP[a-z]+', '|target'
    else:
        source.write_text('needle xxxxxxxxxxxxxxxx KEEP\nKEEP needle\n')
        pattern, expr = 'needle', '|KEEP'
    args = ['--root', str(tmp_path), '--flat', '--rank', 'none', '--max-total', '1',
            '--truncate', '12', '--filter', expr, pattern]
    if only:
        args.insert(0, '-o')
    code, rows, meta = run(capsys, args)
    assert code == 0
    assert len(rows) == 1 and expr[1:] in rows[0]['match'] and rows[0]['line'] == 2
    assert meta['skipped'] == 1 and meta['filter_truncated'] == 1 and meta['truncated'] is True
    stored = [json.loads(line) for line in Path(meta['matches_file']['path']).read_text().splitlines()]
    assert len(stored) == 2 and all(expr[1:] in row['match'] for row in stored)


@pytest.mark.parametrize('fallback', [False, True])
@pytest.mark.parametrize('limit,expr', [(12, '|cut'), (0, '|KEEP')])
def test_strict_filter_omits_rows_when_only_cut_marker_or_no_text_matches(capsys, monkeypatch, tmp_path, fallback, limit, expr):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    (tmp_path / 'source.txt').write_text('needle xxxxxxxxxxxxxxxxxx cut KEEP\n')
    code, rows, meta = run(capsys, ['--root', str(tmp_path), '--flat', '--filter', expr,
                                    '--truncate', str(limit), 'needle'])
    assert code == 0 and rows == []
    assert meta['shown'] == 0 and meta['skipped'] == 1 and meta['filter_truncated'] == 1
    full = [json.loads(line) for line in Path(meta['matches_file']['path']).read_text().splitlines()]
    assert len(full) == 1 and expr[1:] in full[0]['match']


@pytest.mark.parametrize('fallback', [False, True])
def test_flat_search_with_zero_inline_limit_still_succeeds_and_keeps_spill(capsys, monkeypatch, tmp_path, fallback):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    (tmp_path / 'source.txt').write_text('needle\n')
    code, rows, meta = run(capsys, ['--root', str(tmp_path), '--flat', '--max-total', '0', 'needle'])
    assert code == 0 and rows == [] and meta['shown'] == 0 and meta['total'] == 1
    assert len(Path(meta['matches_file']['path']).read_text().splitlines()) == 1


@pytest.mark.parametrize('fallback', [False, True])
def test_strict_filter_flat_per_file_limit_and_strict_limits(capsys, monkeypatch, tmp_path, fallback):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    (tmp_path / 'source.txt').write_text('needle xxxxxxxxxxxxx KEEP\nKEEP needle\n')
    args = ['--root', str(tmp_path), '--flat', '--filter', '|KEEP', '--truncate', '12',
            '--max-per-file', '1', 'needle']
    code, rows, meta = run(capsys, args)
    assert code == 0 and len(rows) == 1 and rows[0]['line'] == 2
    assert meta['skipped'] == 1 and meta['filter_truncated'] == 1
    code, rows, meta = run(capsys, ['--strict-limits', *args])
    assert code == 0 and rows == [] and meta['truncated'] is True
    assert meta['skipped'] == 1 and meta['filter_truncated'] == 1


@pytest.mark.parametrize('fallback', [False, True])
def test_flat_empty_filter_expression_keeps_truncated_row(capsys, monkeypatch, tmp_path, fallback):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    (tmp_path / 'source.txt').write_text('needle xxxxxxxxxxxxx KEEP\n')
    code, rows, meta = run(capsys, ['--root', str(tmp_path), '--flat', '--filter', '||',
                                    '--truncate', '12', 'needle'])
    assert code == 0 and len(rows) == 1 and rows[0]['match'] == 'need...[cut]'
    assert meta.get('skipped', 0) == 0 and 'filter_truncated' not in meta


@pytest.mark.parametrize('fallback', [False, True])
@pytest.mark.parametrize('strict', [False, True])
def test_flat_search_output_budget_metadata_and_strict_limits(capsys, monkeypatch, tmp_path, fallback, strict):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    (tmp_path / 'source.txt').write_text('needle one\nneedle two\n')
    cfg = search_mod.config.load_config()
    monkeypatch.setattr(search_mod.config, 'load_config', lambda: {**cfg, 'max_output': 1})
    args = ['--root', str(tmp_path), '--flat', '--rank', 'none', 'needle']
    if strict:
        args.insert(0, '--strict-limits')
    code, rows, meta = run(capsys, args)
    assert code == 0 and rows == []
    assert meta['truncated'] is True and meta['shown'] == 0 and meta['skipped'] == 2
    assert len(Path(meta['matches_file']['path']).read_text().splitlines()) == 2


@pytest.mark.parametrize('fallback', [False, True])
@pytest.mark.parametrize('strict', [False, True])
def test_flat_search_budget_after_first_row(capsys, monkeypatch, tmp_path, fallback, strict):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    (tmp_path / 'source.txt').write_text('needle one\nneedle two\n')
    args = ['--root', str(tmp_path), '--flat', '--rank', 'none', 'needle']
    code, full, _ = run(capsys, args)
    assert code == 0 and len(full) == 2
    budget = len(json.dumps(full[0], ensure_ascii=False))
    cfg = search_mod.config.load_config()
    monkeypatch.setattr(search_mod.config, 'load_config', lambda: {**cfg, 'max_output': budget})
    if strict:
        args.insert(0, '--strict-limits')
    code, rows, meta = run(capsys, args)
    assert code == 0 and meta['truncated'] is True and meta['skipped'] == 1
    assert len(rows) == meta['shown'] == (0 if strict else 1)
    assert len(Path(meta['matches_file']['path']).read_text().splitlines()) == 2


@pytest.mark.parametrize('fallback', [False, True])
@pytest.mark.parametrize('mode', ['--count', '--files-with-matches'])
def test_summary_search_output_budget_reports_actual_shown(capsys, monkeypatch, tmp_path, fallback, mode):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    (tmp_path / 'source.txt').write_text('needle\n')
    cfg = search_mod.config.load_config()
    monkeypatch.setattr(search_mod.config, 'load_config', lambda: {**cfg, 'max_output': 1})
    code, rows, meta = run(capsys, ['--root', str(tmp_path), mode, 'needle'])
    assert code == 0 and rows == [] and meta['shown'] == 0
    assert meta['truncated'] is True and meta['files'] == 1 and meta['total'] == 1


@pytest.mark.parametrize('fallback', [False, True])
@pytest.mark.parametrize('mode', ['--count', '--files-with-matches'])
def test_summary_search_strict_budget_spills_complete_rows(capsys, monkeypatch, tmp_path, fallback, mode):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    (tmp_path / 'a.txt').write_text('needle one\n')
    (tmp_path / 'b.txt').write_text('needle two\n')
    args = ['--root', str(tmp_path), mode, 'needle']
    code, full, _ = run(capsys, args)
    assert code == 0 and len(full) == 2
    budget = len(json.dumps(full[0], ensure_ascii=False))
    cfg = search_mod.config.load_config()
    monkeypatch.setattr(search_mod.config, 'load_config', lambda: {**cfg, 'max_output': budget})
    code, rows, meta = run(capsys, ['--strict-limits', *args])
    assert code == 0 and rows == [] and meta['shown'] == 0 and meta['truncated'] is True
    stored = [json.loads(line) for line in Path(meta['results_file']['path']).read_text().splitlines()]
    assert stored == full


@pytest.mark.parametrize('fallback', [False, True])
@pytest.mark.parametrize('mode', ['--count', '--files-with-matches'])
def test_summary_strict_budget_output_and_filter(capsys, monkeypatch, tmp_path, fallback, mode):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    root = tmp_path / 'input'
    root.mkdir()
    (root / 'a').write_text('needle KEEP\nneedle DROP\n')
    (root / 'b').write_text('needle DROP\n')
    cfg = search_mod.config.load_config()
    monkeypatch.setattr(search_mod.config, 'load_config', lambda: {**cfg, 'max_output': 1})
    output = tmp_path / 'result.jsonl'
    args = ['--root', str(root), '--strict-limits', '--output', str(output),
            '--filter', '|KEEP', mode, '-o', 'needle']
    code, rows, meta = run(capsys, args)
    assert code == 0 and rows == [] and meta['shown'] == 0 and meta['filter']['matched'] == 1
    assert Path(meta['results_file']['path']) == output
    stored = [json.loads(line) for line in output.read_text().splitlines()]
    assert len(stored) == (2 if mode == '--count' else 1)
    if mode == '--count':
        assert sorted(row['count'] for row in stored) == [0, 1]
    args[args.index(str(output))] = str(root / 'a' / 'result.jsonl')
    code, rows, meta = run(capsys, args)
    assert code == 2 and rows and 'search I/O' in rows[0]['error']


@pytest.mark.parametrize('fallback', [False, True])
def test_count_strict_budget_empty_matches_still_reports_no_match(capsys, monkeypatch, tmp_path, fallback):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    (tmp_path / 'source').write_text('other\n')
    cfg = search_mod.config.load_config()
    monkeypatch.setattr(search_mod.config, 'load_config', lambda: {**cfg, 'max_output': 1})
    code, rows, meta = run(capsys, ['--root', str(tmp_path), '--strict-limits', '--count', 'needle'])
    assert code == 1 and rows == [] and meta['total'] == 0 and meta['shown'] == 0
    stored = [json.loads(line) for line in Path(meta['results_file']['path']).read_text().splitlines()]
    assert len(stored) == 1 and stored[0]['count'] == 0


@pytest.mark.parametrize('fallback', [False, True])
def test_strict_tree_omits_partial_tree_when_files_overflow(capsys, monkeypatch, tmp_path, fallback):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    (tmp_path / 'a').write_text('needle one\n')
    (tmp_path / 'b').write_text('needle two\n')
    cfg = search_mod.config.load_config()
    monkeypatch.setattr(search_mod.config, 'load_config', lambda: {**cfg, 'max_files_per_dir': 1})
    args = ['--root', str(tmp_path), '--strict-limits', '--rank', 'none', 'needle']
    code, rows, meta = run(capsys, args)
    assert code == 0 and rows == [] and meta['truncated'] is True
    assert 'tree' not in meta and meta['shown'] == 0 and meta['total'] == 2
    stored = [json.loads(line) for line in Path(meta['matches_file']['path']).read_text().splitlines()]
    assert len(stored) == 2


@pytest.mark.parametrize('fallback', [False, True])
def test_strict_tree_counts_per_directory_and_filter(capsys, monkeypatch, tmp_path, fallback):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    (tmp_path / 'a').write_text('needle KEEP\n')
    (tmp_path / 'b').write_text('needle DROP\n')
    (tmp_path / 'sub').mkdir()
    (tmp_path / 'sub' / 'c').write_text('needle KEEP\n')
    cfg = search_mod.config.load_config()
    monkeypatch.setattr(search_mod.config, 'load_config', lambda: {**cfg, 'max_files_per_dir': 1})
    args = ['--root', str(tmp_path), '--strict-limits', '--rank', 'none', '--filter', '|KEEP', 'needle']
    code, rows, meta = run(capsys, args)
    assert code == 0 and rows == [] and meta.get('truncated', False) is False
    assert meta['total'] == 2 and len(meta['tree']['dirs']) == 2
    args.remove('--filter')
    args.remove('|KEEP')
    code, rows, meta = run(capsys, args)
    assert code == 0 and rows == [] and meta['truncated'] is True and 'tree' not in meta
    assert meta['skipped'] == 3 and len(Path(meta['matches_file']['path']).read_text().splitlines()) == 3


@pytest.mark.parametrize('fallback', [False, True])
def test_tree_bm25_top_files_follow_relevance_not_just_count(capsys, monkeypatch, tmp_path, fallback):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    (tmp_path / 'crowd.txt').write_text(('needle ' + 'noise ' * 30 + '\n') * 3)
    (tmp_path / 'best.txt').write_text('needle needle needle\n')
    cfg = search_mod.config.load_config()
    monkeypatch.setattr(search_mod.config, 'load_config', lambda: {**cfg, 'max_files_per_dir': 1})
    args = ['--root', str(tmp_path), 'needle']
    code, rows, meta = run(capsys, args)
    assert code == 0 and rows == [] and meta['rank'] == 'bm25'
    directory = meta['tree']['dirs']['.']
    assert [Path(p).name for p in directory['files']] == ['best.txt']
    assert directory['count'] == 4 and directory['files_total'] == 2 and directory['files_overflow'] == 1
    full = [json.loads(line) for line in Path(meta['matches_file']['path']).read_text().splitlines()]
    overflow = [json.loads(line) for line in Path(meta['overflow_file']['path']).read_text().splitlines()]
    assert len(full) == 4 and len(overflow) == 3 and all(Path(m['file']).name == 'crowd.txt' for m in overflow)
    code, _, no_rank = run(capsys, ['--rank', 'none', *args])
    assert code == 0 and [Path(p).name for p in no_rank['tree']['dirs']['.']['files']] == ['crowd.txt']


@pytest.mark.parametrize('key,value', [
    ('max_output', -1), ('max_output', False), ('max_output', 1.5),
    ('max_output', 'invalid'), ('max_output', None),
    ('max_files_per_dir', -1), ('max_files_per_dir', True),
    ('max_files_per_dir', 1.5), ('max_files_per_dir', 'invalid'),
    ('max_files_per_dir', None),
])
@pytest.mark.parametrize('flags', [[], ['--flat'], ['--count'], ['--files-with-matches']])
def test_search_rejects_invalid_limits_config_before_backend(capsys, monkeypatch, cfg_factory, tmp_path, key, value, flags):
    root = tmp_path / 'source'
    root.mkdir()
    (root / 'file').write_text('needle\n')
    cfg_factory({key: value})
    called = []
    original = search_mod._find_rg
    monkeypatch.setattr(search_mod, '_find_rg', lambda: (called.append(True), original())[1])
    code, rows, _ = run(capsys, ['--root', str(root), *flags, 'needle'])
    assert code == 2 and rows and key in rows[0]['error'] and called == []


@pytest.mark.parametrize('key', ['max_output', 'max_files_per_dir'])
def test_search_accepts_zero_and_numeric_string_limit_config(capsys, cfg_factory, tmp_path, key):
    root = tmp_path / 'source'
    root.mkdir()
    (root / 'file').write_text('needle\n')
    for value in (0, '2'):
        cfg_factory({key: value})
        code, _, meta = run(capsys, ['--root', str(root), 'needle'])
        assert code == 0 and meta['total'] == 1


@pytest.mark.parametrize('fallback', [False, True])
@pytest.mark.parametrize('filtered', [False, True])
def test_count_rejects_disappearing_matching_file_without_dates(capsys, monkeypatch, tmp_path, fallback, filtered):
    if fallback:
        monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    elif not search_mod._find_rg():
        pytest.skip('rg required')
    source = tmp_path / 'source.txt'
    source.write_text('needle KEEP\n')
    method = '_grep_run' if fallback else '_rg_run'
    original = getattr(search_mod, method)
    def disappearing(*args, **kwargs):
        matches = original(*args, **kwargs)
        assert matches and source.exists()
        source.unlink()
        return matches
    monkeypatch.setattr(search_mod, method, disappearing)
    args = ['--root', str(tmp_path), '--count', 'needle']
    if filtered:
        args[0:0] = ['--filter', '|KEEP']
    code, rows, meta = run(capsys, args)
    assert code == 2 and not meta and len(rows) == 1
    assert 'matching file absent from count enumeration' in rows[0]['error']


@pytest.mark.parametrize('bad', [
    '{not-json',
    '[]',
    '{}',
    '{"type":"match"}',
    '{"type":"match","data":{"path":{"text":"file"},"line_number":1}}',
    '{"type":"match","data":{"path":{"text":""},"line_number":1,"lines":{"text":"x"}}}',
    '{"type":"match","data":{"path":{"text":"file"},"line_number":true,"lines":{"text":"x"}}}',
    '{"type":"match","data":{"path":{"text":"file"},"line_number":0,"lines":{"text":"x"}}}',
    '{"type":"match","data":{"path":{"text":"file"},"line_number":1,"lines":{"text":5}}}',
    '{"type":"match","data":{"path":{"text":"file"},"lines":{"text":"x"}}}',
    '{"type":"match","data":{"path":{"text":"file", "bytes":"ZmlsZQ=="},"line_number":1,"lines":{"text":"x"}}}',
    '{"type":"match","data":{"path":{"text":"file"},"line_number":1,"lines":{"text":"\\udcff"}}}',
    '{"type":"match","data":{"path":{"text":"file\\u0000bad"},"line_number":1,"lines":{"text":"x"}}}',
    '{"type":"context","data":{"path":{"text":"file"},"line_number":1,"lines":{}}}',
    '{"type":"match","data":{"path":{"text":"file"},"line_number":1,"lines":{"bytes":"%%%"}}}',
])
def test_search_rejects_malformed_rg_stream_without_partial_results(capsys, monkeypatch, tmp_path, bad):
    from subprocess import CompletedProcess
    monkeypatch.setattr(search_mod, '_find_rg', lambda: True)
    valid = {'type':'match', 'data':{'path':{'text':str(tmp_path/'file')},
              'line_number':1, 'lines':{'text':'needle\n'}, 'submatches':[]}}
    stdout = json.dumps(valid) + '\n' + bad + '\n'
    monkeypatch.setattr(search_mod.subprocess, 'run', lambda *a, **kw: CompletedProcess(a, 0, stdout, ''))
    output = tmp_path / 'out.jsonl'
    code, rows, meta = run(capsys, ['--root', str(tmp_path), '--flat', '--output', str(output), 'needle'])
    assert code == 2 and rows and 'search backend:' in rows[0]['error']
    assert not meta and not output.exists()


@pytest.mark.parametrize('submatches', [None, 'bad', [{}], [{'match': {'text': 7}}]])
def test_search_only_matching_rejects_malformed_rg_submatches(capsys, monkeypatch, tmp_path, submatches):
    from subprocess import CompletedProcess
    monkeypatch.setattr(search_mod, '_find_rg', lambda: True)
    data = {'type':'match', 'data':{'path':{'text':str(tmp_path/'file')},
            'line_number':1, 'lines':{'text':'needle\n'}, 'submatches':submatches}}
    monkeypatch.setattr(search_mod.subprocess, 'run', lambda *a, **kw: CompletedProcess(a, 0, json.dumps(data), ''))
    code, rows, meta = run(capsys, ['--root', str(tmp_path), '--flat', '-o', 'needle'])
    assert code == 2 and rows and 'search backend:' in rows[0]['error'] and not meta


@pytest.mark.parametrize('channel', ['stdout', 'stderr'])
def test_search_rejects_invalid_utf8_in_rg_json_process_stream(capsys, monkeypatch, tmp_path, channel):
    import os
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    root = tmp_path / 'source'
    root.mkdir()
    fake = bin_dir / 'rg'
    event = json.dumps({'type':'match', 'data':{'path':{'text':str(root/'file')},
                        'line_number':1, 'lines':{'text':'needle\n'}, 'submatches':[]}}).encode()
    stdout = (event.replace(b'needle', b'need\xffle') if channel == 'stdout' else event) + b'\n'
    stderr = b'\xff' if channel == 'stderr' else b''
    fake.write_text('#!/usr/bin/env python3\nimport sys\n'
                    f'sys.stdout.buffer.write({stdout!r})\n'
                    f'sys.stderr.buffer.write({stderr!r})\n')
    fake.chmod(0o755)
    monkeypatch.setenv('PATH', str(bin_dir) + os.pathsep + os.environ['PATH'])
    output = tmp_path / 'out.jsonl'
    code, rows, meta = run(capsys, ['--root', str(root), '--flat', '--output', str(output), 'needle'])
    assert code == 2 and rows and 'search backend:' in rows[0]['error']
    assert not meta and not output.exists()


@pytest.mark.parametrize('fallback', [False, True])
@pytest.mark.parametrize('suffix', ['incomplete', 'empty', 'badcount'])
def test_count_rejects_malformed_enumeration_after_valid_file(capsys, monkeypatch, tmp_path, fallback, suffix):
    from subprocess import CompletedProcess
    source = tmp_path / 'source.txt'
    source.write_text('needle\n')
    monkeypatch.setattr(search_mod, '_find_rg', lambda: not fallback)
    hits = [{'file': str(source), 'line': 1, 'match': 'needle'}]
    monkeypatch.setattr(search_mod, '_grep_run' if fallback else '_rg_run', lambda *a, **kw: hits)
    if fallback:
        valid = str(source) + '\0' + '1\n'
        tail = {'incomplete': 'truncated\0', 'empty': '\0' + '2\n',
                'badcount': 'extra\0nope\n'}[suffix]
    else:
        valid = str(source) + '\0'
        tail = {'incomplete': 'truncated', 'empty': '\0', 'badcount': 'extra\0\0'}[suffix]
    monkeypatch.setattr(search_mod.subprocess, 'run',
                        lambda *a, **kw: CompletedProcess(a, 0, valid + tail, ''))
    output = tmp_path / 'partial.jsonl'
    code, rows, meta = run(capsys, ['--root', str(tmp_path), '--count', '--output', str(output), 'needle'])
    assert code == 2 and len(rows) == 1 and 'malformed file enumeration' in rows[0]['error']
    assert not meta and not output.exists()


@pytest.mark.parametrize('fallback', [False, True])
def test_count_enumeration_accepts_newlines_in_filenames(capsys, monkeypatch, tmp_path, fallback):
    if not fallback and not search_mod._find_rg():
        pytest.skip('rg required')
    monkeypatch.setattr(search_mod, '_find_rg', lambda: not fallback)
    root = tmp_path / 'files'
    root.mkdir()
    hit = root / 'hit\nname:7.txt'
    empty = root / 'zero\nname.txt'
    hit.write_text('needle\n')
    empty.write_text('other\n')
    code, rows, meta = run(capsys, ['--root', str(root), '--count', 'needle'])
    assert code == 0 and meta['total'] == 1
    assert {row['file']: row['count'] for row in rows} == {str(hit): 1, str(empty): 0}


@pytest.mark.parametrize('fallback', [False, True])
def test_count_empty_directory_has_valid_empty_enumeration(capsys, monkeypatch, tmp_path, fallback):
    if not fallback and not search_mod._find_rg():
        pytest.skip('rg required')
    monkeypatch.setattr(search_mod, '_find_rg', lambda: not fallback)
    root = tmp_path / 'empty'
    root.mkdir()
    code, rows, meta = run(capsys, ['--root', str(root), '--count', 'needle'])
    assert code == 1 and rows == [] and meta['files'] == meta['total'] == 0


@pytest.mark.parametrize('bad', ['extra\0garbage\n', 'extra\0x:bad\n',
                                  'extra\0' + '0:bad\n', 'extra\0' + '1:unterminated',
                                  '\0' + '1:bad\n', 'unterminated-path'])
def test_search_rejects_malformed_grep_stream_without_partial_results(capsys, monkeypatch, tmp_path, bad):
    from subprocess import CompletedProcess
    monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    valid = str(tmp_path / 'good') + '\0' + '1:needle\n'
    monkeypatch.setattr(search_mod.subprocess, 'run',
                        lambda *a, **kw: CompletedProcess(a, 0, valid + bad, ''))
    output = tmp_path / 'out.jsonl'
    code, rows, meta = run(capsys, ['--root', str(tmp_path), '--flat', '--output', str(output), 'needle'])
    assert code == 2 and len(rows) == 1 and 'malformed grep' in rows[0]['error']
    assert not meta and not output.exists()


def test_search_only_matching_rejects_malformed_second_grep_pass(capsys, monkeypatch, tmp_path):
    from subprocess import CompletedProcess
    monkeypatch.setattr(search_mod, '_find_rg', lambda: False)
    valid = str(tmp_path / 'good') + '\0' + '1:needle\n'
    def backend(args, **kwargs):
        output = valid + ('truncated\0' if '-o' in args else '')
        return CompletedProcess(args, 0, output, '')
    monkeypatch.setattr(search_mod.subprocess, 'run', backend)
    output = tmp_path / 'out.jsonl'
    code, rows, meta = run(capsys, ['--root', str(tmp_path), '--flat', '-o',
                                    '--output', str(output), 'needle'])
    assert code == 2 and 'malformed grep' in rows[0]['error']
    assert not meta and not output.exists()


@pytest.mark.parametrize('variant', ['no-summary', 'summary-not-last', 'duplicate-summary', 'invalid-summary'])
def test_search_rejects_incomplete_or_invalid_rg_event_summary(capsys, monkeypatch, tmp_path, variant):
    from subprocess import CompletedProcess
    monkeypatch.setattr(search_mod, '_find_rg', lambda: True)
    match = {'type':'match', 'data':{'path':{'text':str(tmp_path/'file')},
             'line_number':1, 'lines':{'text':'needle\n'}, 'submatches':[]}}
    summary = {'type':'summary', 'data':{'stats':{'matched_lines': 1}}}
    empty_summary = {'type':'summary', 'data':{'stats':{'matched_lines': 0}}}
    events = {'no-summary':[match], 'summary-not-last':[empty_summary, match],
              'duplicate-summary':[match, summary, summary],
              'invalid-summary':[match, {'type':'summary','data':None}]}[variant]
    stdout = ''.join(json.dumps(event) + '\n' for event in events)
    monkeypatch.setattr(search_mod.subprocess, 'run',
                        lambda *a, **kw: CompletedProcess(a, 0, stdout, ''))
    output = tmp_path / 'out.jsonl'
    code, rows, meta = run(capsys, ['--root', str(tmp_path), '--flat', '--output', str(output), 'needle'])
    assert code == 2 and len(rows) == 1 and 'summary' in rows[0]['error']
    assert not meta and not output.exists()


@pytest.mark.parametrize('count', [0, 2, None, True, -1, '1'])
def test_search_rejects_rg_summary_inconsistent_match_count(capsys, monkeypatch, tmp_path, count):
    from subprocess import CompletedProcess
    monkeypatch.setattr(search_mod, '_find_rg', lambda: True)
    match = {'type':'match', 'data':{'path':{'text':str(tmp_path/'file')},
             'line_number':1, 'lines':{'text':'needle\n'}, 'submatches':[]}}
    summary = {'type':'summary', 'data':{'stats':{'matched_lines': count}}}
    stdout = json.dumps(match) + '\n' + json.dumps(summary) + '\n'
    monkeypatch.setattr(search_mod.subprocess, 'run',
                        lambda *a, **kw: CompletedProcess(a, 0, stdout, ''))
    code, rows, meta = run(capsys, ['--root', str(tmp_path), '--flat', 'needle'])
    assert code == 2 and len(rows) == 1 and 'summary' in rows[0]['error'] and not meta
