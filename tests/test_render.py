import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "prompts"))

import PR_RENDER as render


# ---------------------------------------------------------------------------
# Snippet layer.
# ---------------------------------------------------------------------------

def test_code_is_html_escaped():
    out = render.render_snippet('x := "<b>&amp;</b>"', lexer="go")
    assert "<b>" not in out
    assert "&lt;b&gt;" in out


def test_go_token_classes():
    out = render.render_snippet("func f() int { return 42 } // answer", lexer="go")
    assert '<span class="kw">func</span>' in out
    assert '<span class="kw">return</span>' in out
    assert '<span class="num">42</span>' in out
    assert '<span class="com">// answer</span>' in out


def test_go_string_token():
    out = render.render_snippet('s := "hi"', lexer="go")
    assert '<span class="str">&quot;hi&quot;</span>' in out


def test_comment_marker_inside_string_is_not_a_comment():
    out = render.render_snippet('u := "http://x"', lexer="go")
    assert '<span class="com">' not in out


def test_multiline_block_comment_spans_per_line():
    out = render.render_snippet("/*\nmid\n*/", lexer="go")
    assert '<span class="com">/*</span>' in out
    assert '<span class="com">mid</span>' in out
    assert '<span class="com">*/</span>' in out


def test_go_backtick_string_multiline():
    out = render.render_snippet("s := `a\nb`", lexer="go")
    assert '<span class="str">`a</span>' in out
    assert '<span class="str">b`</span>' in out


def test_python_triple_quoted_multiline():
    out = render.render_snippet('x = """a\nb"""', lexer="python")
    assert '<span class="str">&quot;&quot;&quot;a</span>' in out
    assert '<span class="str">b&quot;&quot;&quot;</span>' in out


def test_sql_keywords_case_insensitive():
    out = render.render_snippet("select * from t", lexer="sql")
    assert '<span class="kw">select</span>' in out
    assert '<span class="kw">from</span>' in out


def test_unknown_lexer_renders_plain_text():
    out = render.render_snippet("func x", lexer="no-such-lang")
    assert "func x" in out
    assert '<span class="kw">' not in out


def test_hl_lines_with_first_line_offset():
    out = render.render_snippet("a\nb\nc", lexer="text",
                                first_line=100, hl_lines=[101])
    assert out.count('<span class="hll">') == 1
    assert '<span class="hll">b\n</span>' in out


def test_gutter_starts_at_first_line():
    out = render.render_snippet("a\nb", lexer="text", first_line=7)
    assert "<pre>7\n8</pre>" in out


def test_from_file_line_range_and_lexer_guess(tmp_path):
    f = tmp_path / "mod.py"
    f.write_text("# one\ndef two():\n    return 3\n")
    out = render.from_file(str(f), 2, 3)
    assert '<span class="kw">def</span>' in out
    assert "# one" not in out
    assert "<pre>2\n3</pre>" in out


# ---------------------------------------------------------------------------
# Scenario traces.
# ---------------------------------------------------------------------------

def test_trace_renders_numbered_steps_with_inline_code_and_arrows():
    out = render.render_trace(["run `tsh mcp login x`", "GetAuthHeader -> refresh"])
    assert out.startswith('<div class="trace">')
    assert out.count("<li>") == 2
    assert "<code>tsh mcp login x</code>" in out
    assert "GetAuthHeader → refresh" in out
    assert "->" not in out


def test_trace_escapes_html_in_prose_and_code():
    out = render.render_trace(["a <b>bold</b> `x < y`"])
    assert "<b>" not in out
    assert "&lt;b&gt;" in out
    assert "<code>x &lt; y</code>" in out


def test_trace_note_and_nested_steps():
    out = render.render_trace([("token expires", "no refresh token"),
                               ("request", ["probe -> 200", "return nil"])])
    assert '<span class="note">no refresh token</span>' in out
    assert out.count("<ol>") == 2
    assert "probe → 200" in out


def test_trace_preamble_and_outcome():
    out = render.render_trace(["s"], preamble="Source trace; not a cluster run.",
                              expected="header omitted", actual="login-required error")
    assert '<p class="trace-pre">Source trace; not a cluster run.</p>' in out
    assert '<span class="lbl exp">Expected</span><span>header omitted</span>' in out
    assert '<span class="lbl act">Actual</span><span>login-required error</span>' in out


def test_trace_without_outcome_omits_footer():
    out = render.render_trace(["s"])
    assert "trace-outcome" not in out
    assert "trace-pre" not in out


def test_trace_rejects_empty_and_malformed():
    import pytest
    with pytest.raises(ValueError, match="at least one step"):
        render.render_trace([])
    with pytest.raises(ValueError, match="trace step"):
        render.render_trace([("a", "b", "c")])


def test_trace_css_present_in_report():
    doc = _report(meta=_META, findings=[_finding(repro=render.render_trace(["s"]))])
    assert ".trace ol" in doc
    assert ".lbl.exp" in doc
    assert 'class="trace"' in doc


# ---------------------------------------------------------------------------
# Sequence diagrams.
# ---------------------------------------------------------------------------

def test_sequence_is_inline_svg_with_participants_and_lifelines():
    out = render.render_sequence(["tsh", "server"], [("msg", "tsh", "server", "GET /mcp")])
    assert out.startswith('<div class="seq"><svg')
    assert "<svg" in out and "</svg>" in out
    assert out.count("stroke-dasharray=\"4 4\"") == 2  # one lifeline per participant
    assert ">tsh<" in out and ">server<" in out
    assert "GET /mcp" in out
    # Self-contained: no external references.
    assert "http://" not in out.replace("http://www.w3.org/2000/svg", "")
    assert "<script" not in out


def test_sequence_message_kinds_and_markers():
    out = render.render_sequence(["a", "b"], [
        ("msg", "a", "b", "call"),
        ("msg", "b", "a", "reply", "reply"),
        ("msg", "a", "b", "leak", "danger"),
        ("msg", "b", "a", "denied", "fail"),
    ])
    assert out.count('style="stroke: var(--seq-harm)"') == 2  # danger and fail lines
    assert out.count('style="fill: var(--seq-harm)"') == 1    # the red arrowhead marker
    assert out.count('stroke-dasharray="6 4"') == 2  # reply and fail
    assert "-d)" in out and "-n)" in out  # both markers referenced
    # Colours come from the report's tokens, not hard-coded hex.
    assert not re.search(r"#[0-9a-fA-F]{6}", out)


def test_sequence_self_message_note_and_mark():
    out = render.render_sequence(["a", "b"], [
        ("mark", "t = 60 s"),
        ("msg", "a", "a", "cache hit"),
        ("note", ["a", "b"], "two\nlines"),
    ])
    assert "t = 60 s" in out
    assert "cache hit" in out
    assert "<path d=" in out  # self message loop
    assert 'style="fill: var(--note-bg); stroke: var(--note-border)"' in out  # note box
    assert ">two<" in out and ">lines<" in out


def test_sequence_labels_escaped_and_backticks_monospace():
    out = render.render_sequence(["a", "b"], [("msg", "a", "b", "send `<tok>` & go")])
    assert "<tok>" not in out
    assert "&lt;tok&gt;" in out
    assert 'font-family="ui-monospace' in out
    assert "&amp; go" in out


def test_sequence_caption_and_errors():
    import pytest
    out = render.render_sequence(["a"], [("mark", "x")], caption="Not a `live` run.")
    assert '<p class="seq-caption">Not a <code>live</code> run.</p>' in out
    with pytest.raises(ValueError, match="unknown participant 'zz'"):
        render.render_sequence(["a"], [("msg", "a", "zz", "x")])
    with pytest.raises(ValueError, match="unknown message kind"):
        render.render_sequence(["a"], [("msg", "a", "a", "x", "wavy")])
    with pytest.raises(ValueError, match="unknown event kind"):
        render.render_sequence(["a"], [("loop", "x")])
    with pytest.raises(ValueError, match="at least one"):
        render.render_sequence([], [("mark", "x")])
    with pytest.raises(ValueError, match="at least one"):
        render.render_sequence(["a"], [])


def test_sequence_marker_ids_unique_per_diagram():
    a = render.render_sequence(["a", "b"], [("msg", "a", "b", "x")])
    b = render.render_sequence(["a", "b"], [("msg", "a", "b", "x")])
    ida = a.split('<marker id="')[1].split('"')[0]
    idb = b.split('<marker id="')[1].split('"')[0]
    assert ida != idb


def test_sequence_in_report_stays_self_contained():
    doc = _report(meta=_META, findings=[_finding(
        repro=render.render_sequence(["a", "b"], [("msg", "a", "b", "x")]))])
    assert 'class="seq"' in doc
    assert "<link" not in doc
    assert "src=" not in doc
    assert ".seq svg" in doc


# ---------------------------------------------------------------------------
# Full report.
# ---------------------------------------------------------------------------

_META = {
    "reviewer": "test-model",
    "generated": "2026-06-10T00:00:00+00:00",
    "pr": 1,
    "url": "https://github.com/o/r/pull/1",
    "head_commit": "abc123",
    "base_branch": "master",
}


def _finding(**over):
    f = {
        "id": "1-test-finding",
        "severity": "high",
        "location": "lib/a.go:10",
        "rule": "silent-invariant",
        "impact": "<p>users see X</p>",
        "cause": "<p>desc</p>",
        "preconditions": _PRECONDITIONS,
        "fix": "<p>act</p>",
        "snippets": [render.render_snippet("x := 1", lexer="go", first_line=10)],
        "violates": [("S1", "both replicas install")],
    }
    f.update(over)
    return f


_PRECONDITIONS = {
    "rows": [
        ("An admin repoints the app", "low", "privileged and audited"),
        ("A session is live in the window", "high", "clients run for hours"),
    ],
    "overall": ("low-to-medium", "weakest link is the admin action"),
}

_CRITERIA = [
    ("Safety", [
        {"id": "S1", "title": "Single owner", "statement": "One install in flight.",
         "verify": "Race two replicas."},
        {"id": "S2", "title": "No reinstall", "statement": "Joined agents stay.",
         "verify": "Empty-store scenario test."},
    ]),
    ("Liveness", [
        {"id": "L1", "title": "No stuck states", "statement": "Every state exits.",
         "verify": "Simulator with crashes."},
    ]),
]

_PRIORITIES = "<ol><li>A state-machine model</li></ol>"


def _report(meta=_META, findings=(), criteria=_CRITERIA, priorities=_PRIORITIES):
    return render.render_report(meta, list(findings), criteria, priorities)


def test_render_report_smoke():
    doc = _report(findings=[_finding(), _finding(id="2-low-thing", severity="low", rule=None)])
    assert doc.startswith("<!DOCTYPE html>")
    assert '<h2 id="findings">Findings</h2>' in doc
    assert 'class="index"' in doc
    assert "1-test-finding" in doc
    assert "2-low-thing" in doc
    assert "badge rule" in doc
    # Self-contained: nothing loaded from the network.
    assert "<link" not in doc
    assert "src=" not in doc


def test_finding_renders_summary_before_root_cause():
    doc = _report(findings=[_finding(summary="Auth bypass: Authorize never checks ctx")])
    assert 'class="summary"' in doc
    assert "Auth bypass: Authorize never checks ctx" in doc
    assert doc.index('class="summary"') < doc.index(">Root cause<")


def test_finding_without_summary_omits_it():
    doc = _report(findings=[_finding()])
    assert 'class="summary"' not in doc


def test_finding_renders_steps_to_reproduce():
    doc = _report(findings=[_finding(repro="<ol><li>call Authorize(nil)</li></ol>")])
    assert ">Steps to reproduce<" in doc
    assert "call Authorize(nil)" in doc


def test_finding_without_repro_omits_section():
    doc = _report(findings=[_finding()])
    assert "Steps to reproduce" not in doc


def test_finding_renders_references_after_repro():
    url = "https://www.rfc-editor.org/rfc/rfc6749#section-6"
    doc = _report(findings=[_finding(repro="<p>rp</p>",
                                     references=[("RFC 6749 §6 <refresh>", url)])])
    assert ">References<" in doc
    assert f'<li><a href="{url}">RFC 6749 §6 &lt;refresh&gt;</a></li>' in doc
    assert doc.index(">Steps to reproduce<") < doc.index(">References<") < doc.index('<details class="code">')


def test_finding_without_references_omits_section():
    doc = _report(findings=[_finding()])
    assert ">References<" not in doc


def test_malformed_reference_raises():
    import pytest
    for bad in (["https://example.com"], [("title",)], [("", "https://example.com")],
                [("title", " ")]):
        with pytest.raises(ValueError, match="malformed reference"):
            _report(findings=[_finding(references=bad)])


# ---------------------------------------------------------------------------
# Impact and preconditions.
# ---------------------------------------------------------------------------

def test_impact_renders_between_summary_and_root_cause():
    doc = _report(findings=[_finding(summary="Auth bypass", impact="<p>every login is refused</p>")])
    assert 'class="impact"' in doc
    assert ">Impact<" in doc
    assert "every login is refused" in doc
    assert doc.index('class="summary"') < doc.index('class="impact"') < doc.index(">Root cause<")


def test_missing_impact_raises():
    import pytest
    for bad in ({"impact": None}, {"impact": ""}, {"impact": "   "}):
        with pytest.raises(ValueError, match="impact"):
            _report(findings=[_finding(**bad)])


def test_finding_without_impact_key_raises():
    import pytest
    f = _finding()
    del f["impact"]
    with pytest.raises(ValueError, match="impact"):
        _report(findings=[f])


def test_preconditions_table_renders_rows_and_likelihood():
    doc = _report(findings=[_finding()])
    assert "An admin repoints the app" in doc
    assert "clients run for hours" in doc
    on, off = '<i class="on"></i>', "<i></i>"
    meter = lambda n: f'<span class="meter" aria-hidden="true">{on * n}{off * (5 - n)}</span>'
    assert f'<span class="lk low">{meter(2)}Low</span>' in doc
    assert f'<span class="lk high">{meter(5)}High</span>' in doc
    # The overall likelihood is a row on the card; the table folds below it.
    assert 'class="row likelihood"' in doc
    assert f'<span class="lk low-to-medium">{meter(3)}Low to medium</span> weakest link' in doc
    assert '<details class="preconditions"><summary>Preconditions (2)</summary>' in doc
    assert "<th>Precondition</th>" in doc
    assert doc.index('class="row likelihood"') < doc.index('<details class="preconditions">')
    assert doc.index('class="preconditions"') < doc.index(">Root cause<")


def test_unknown_likelihood_raises():
    import pytest
    bad = {"rows": [("a", "probably", "b")], "overall": ("low", "x")}
    with pytest.raises(ValueError, match="unknown likelihood 'probably'"):
        _report(findings=[_finding(preconditions=bad)])
    bad = {"rows": [("a", "low", "b")], "overall": ("certain", "x")}
    with pytest.raises(ValueError, match="unknown likelihood 'certain'"):
        _report(findings=[_finding(preconditions=bad)])


def test_malformed_preconditions_raise():
    import pytest
    with pytest.raises(ValueError, match="rows is empty"):
        _report(findings=[_finding(preconditions={"rows": [], "overall": ("low", "x")})])
    with pytest.raises(ValueError, match="precondition, likelihood, rationale"):
        _report(findings=[_finding(preconditions={"rows": [("a", "low")], "overall": ("low", "x")})])
    with pytest.raises(ValueError, match="overall"):
        _report(findings=[_finding(preconditions={"rows": [("a", "low", "b")]})])


def test_preconditions_required_for_medium_and_above():
    import pytest
    for sev in ("blocker", "high", "medium"):
        with pytest.raises(ValueError, match="preconditions"):
            _report(findings=[_finding(severity=sev, preconditions=None)])


def test_preconditions_optional_for_low_and_nit():
    for sev in ("low", "nit"):
        doc = _report(findings=[_finding(severity=sev, preconditions=None)])
        assert 'class="preconditions"' not in doc
        assert "users see X" in doc  # impact still mandatory and rendered


def test_likelihood_scale_is_exported_and_styled():
    doc = _report(findings=[_finding()])
    assert render.LIKELIHOODS == ("very-low", "low", "low-to-medium", "medium", "high")
    # Each level has its own meter colour.
    assert ".meter i.on" in doc
    for lk in render.LIKELIHOODS:
        assert f".lk.{lk}" in doc
        assert f"--lk-{lk}:" in doc


def test_prose_blocks():
    doc = _report(findings=[_finding()])
    # Root cause, fix and priorities are prose; snippets and tables are not wrapped.
    assert '<div class="prose"><p>desc</p></div>' in doc
    assert '<div class="prose"><p>act</p></div>' in doc
    assert doc.count('class="prose"') == 3


def test_report_mandates_dark_theme():
    doc = _report(findings=[_finding()])
    # Dark is mandated, not merely offered: the OS light preference is
    # overridden and no light color-scheme survives anywhere.
    assert "color-scheme: dark" in doc
    assert "color-scheme: light" not in doc


# ---------------------------------------------------------------------------
# Acceptance criteria.
# ---------------------------------------------------------------------------

def test_finding_violates_list_links_to_criteria():
    doc = _report(findings=[_finding(violates=[("S1", "both replicas install"),
                                                ("L1", "record stays IN_PROGRESS")])])
    assert 'class="row violates"' in doc
    assert '<a href="#crit-S1"><b class="mono">S1</b> Single owner</a>: both replicas install' in doc
    assert '<a href="#crit-L1">' in doc
    # Right after the impact and fix, before the mechanism.
    assert doc.index('class="impact"') < doc.index('class="row violates"') < doc.index(">Root cause<")


def test_criteria_section_links_back_to_findings():
    doc = _report(findings=[_finding(), _finding(id="2-other", violates=[("S1", "x"), ("S2", "y")])])
    assert '<h2 id="acceptance-criteria">Acceptance criteria</h2>' in doc
    assert "<th>Criterion</th><th>How to verify</th><th>Violated by</th>" in doc
    # One table; each group is a header row.
    assert doc.count('<table class="criteria">') == 1
    assert '<tr class="group" id="group-1"><th colspan="4">1. Safety</th></tr>' in doc
    assert '<tr class="group" id="group-2"><th colspan="4">2. Liveness</th></tr>' in doc
    s1 = doc[doc.index('<tr id="crit-S1">'):]
    s1 = s1[:s1.index("</tr>")]
    assert '<a class="mono" href="#1-test-finding">1-test-finding</a>' \
           '<a class="mono" href="#2-other">2-other</a>' in s1
    # A criterion no finding violates is a test target, not an error.
    l1 = doc[doc.index('<tr id="crit-L1">'):]
    assert l1[:l1.index("</tr>")].endswith('<td class="none">—</td>')
    # Section follows the findings and closes with the testing priorities.
    assert doc.index('id="1-test-finding"') < doc.index('id="acceptance-criteria"')
    assert doc.index('id="acceptance-criteria"') < doc.index('id="testing-priorities"')
    assert '<h2 id="testing-priorities">Testing priorities</h2>' in doc
    assert "A state-machine model" in doc


def test_criteria_section_rendered_without_findings():
    doc = _report(findings=[])
    assert "No findings." in doc
    assert 'id="acceptance-criteria"' in doc


def test_finding_without_violates_raises():
    import pytest
    for bad in ({"violates": None}, {"violates": []}):
        with pytest.raises(ValueError, match="violates no acceptance criterion"):
            _report(findings=[_finding(**bad)])
    f = _finding()
    del f["violates"]
    with pytest.raises(ValueError, match="violates no acceptance criterion"):
        _report(findings=[f])


def test_violates_unknown_or_malformed_raises():
    import pytest
    with pytest.raises(ValueError, match="unknown criterion 'X9'"):
        _report(findings=[_finding(violates=[("X9", "x")])])
    with pytest.raises(ValueError, match="criterion_id, how"):
        _report(findings=[_finding(violates=[("S1",)])])


def test_malformed_criteria_raise():
    import pytest
    crit = {"id": "S1", "title": "t", "statement": "s", "verify": "v"}
    with pytest.raises(ValueError, match="criteria is empty"):
        _report(criteria=[])
    with pytest.raises(ValueError, match="group 'Safety' is empty"):
        _report(criteria=[("Safety", [])])
    with pytest.raises(ValueError, match=r"\(name, \[criterion"):
        _report(criteria=[("Safety",)])
    with pytest.raises(ValueError, match="duplicate criterion id 'S1'"):
        _report(criteria=[("Safety", [crit]), ("Other", [crit])])
    for key in ("id", "title", "statement", "verify"):
        with pytest.raises(ValueError, match=f"has no {key}"):
            _report(criteria=[("Safety", [{**crit, key: " "}])])


def test_missing_priorities_raises():
    import pytest
    for bad in (None, "", "  "):
        with pytest.raises(ValueError, match="priorities"):
            _report(findings=[_finding()], priorities=bad)


# ---------------------------------------------------------------------------
# Layout: contents, findings table, card order, folding, snippets.
# ---------------------------------------------------------------------------

def test_contents_lists_findings_groups_and_priorities():
    doc = _report(findings=[_finding(id="2-low-thing", severity="low", summary="Minor"),
                            _finding(summary="Auth bypass")])
    toc = doc[doc.index('<nav class="toc"'):doc.index("</nav>")]
    assert toc.index('href="#1-test-finding"') < toc.index('href="#2-low-thing"')
    assert '<span class="dot high" title="High"></span>Auth bypass' in toc
    assert '<a href="#findings">Findings</a> <span class="count">(2)</span>' in toc
    assert '<a href="#acceptance-criteria">Acceptance criteria</a> <span class="count">(3)</span>' in toc
    # Groups are numbered and list their criteria.
    assert '<a class="group" href="#group-1">1. Safety</a>' in toc
    assert '<a class="group" href="#group-2">2. Liveness</a>' in toc
    assert '<a href="#crit-S1"><span class="mono">S1</span>Single owner</a>' in toc
    assert toc.index('href="#group-1"') < toc.index('href="#crit-S2"') < toc.index('href="#group-2"')
    assert ('<a href="#testing-priorities">Testing priorities</a> <span class="count">(1)</span>'
            in toc)
    # The contents come before the report body.
    assert doc.index("</nav>") < doc.index("<h1>")


def test_contents_counts_top_level_priorities_only():
    assert render._count_list_items("<ol><li>a<ul><li>x</li><li>y</li></ul></li><li>b</li></ol>") == 2
    assert render._count_list_items("<p>Prose only.</p>") == 0
    doc = _report(findings=[], priorities="<p>Prose only.</p>")
    toc = doc[doc.index('<nav class="toc"'):doc.index("</nav>")]
    assert '<a href="#testing-priorities">Testing priorities</a></li>' in toc


def test_summary_line_counts_findings_and_criteria():
    doc = _report(findings=[_finding(), _finding(id="2", severity="medium"),
                            _finding(id="3", severity="medium")])
    assert ('<p class="summary-line">3 findings: 1 high, 2 medium<span class="sep">·</span>'
            "3 acceptance criteria in 2 groups</p>") in doc
    doc = _report(findings=[], criteria=[("Safety", [_CRITERIA[0][1][0]])])
    assert ('<p class="summary-line">No findings<span class="sep">·</span>'
            "1 acceptance criterion in 1 group</p>") in doc


def test_findings_table_lists_findings_by_severity_with_links():
    doc = _report(findings=[_finding(id="2-low-thing", severity="low", summary="Minor"),
                            _finding(summary="Auth bypass")])
    index = doc[doc.index('class="index"'):doc.index("</table>", doc.index('class="index"'))]
    assert "<th>ID</th><th>Violates</th><th>Summary</th>" in index
    assert index.index('href="#1-test-finding"') < index.index('href="#2-low-thing"')
    assert '<span class="badge high">High</span>' in index
    assert "lib/a.go" not in index
    assert "Auth bypass" in index
    assert 'href="#crit-S1"' in index
    # Each criterion link previews the criterion and how the finding violates it.
    assert '<span class="crit-pop" role="tooltip"><span class="crit-def"><b class="mono">S1</b>' in index
    assert '<span class="crit-how">' in index
    # Cards follow the table in the same order.
    assert doc.index('id="1-test-finding"') < doc.index('id="2-low-thing"')
    assert doc.index('class="index"') < doc.index('id="1-test-finding"')


def test_card_leads_with_impact_fix_violates_then_folded_evidence():
    doc = _report(findings=[_finding(summary="B", repro="<p>rp</p>")])
    order = ['class="summary"', 'class="impact"', 'class="row fix"', 'class="row violates"',
             'class="row likelihood"', '<details class="details" open>', ">Root cause<",
             ">Steps to reproduce<", '<details class="code">']
    positions = [doc.index(s) for s in order]
    assert positions == sorted(positions)
    assert ">Suggested fix<" in doc


def test_low_and_nit_fold_details():
    for sev in ("low", "nit"):
        doc = _report(findings=[_finding(severity=sev, preconditions=None)])
        assert '<details class="details"><summary>Details</summary>' in doc
        assert '<details class="details" open>' not in doc


def test_rule_badge_shows_rule_name():
    doc = _report(findings=[_finding(rule="silent-invariant")])
    assert '<span class="badge rule" title="Rule">silent-invariant</span>' in doc


def test_open_thread_chip_links_to_thread_and_no_category_chip():
    url = "https://github.com/o/r/pull/1#discussion_r1"
    doc = _report(findings=[_finding(thread=url)])
    assert f'<a class="badge thread" href="{url}">Open thread</a>' in doc
    assert "badge cat" not in doc
    doc = _report(findings=[_finding()])
    assert "Open thread" not in doc


def test_location_links_to_head_commit():
    doc = _report(findings=[_finding(location="lib/a.go:10-12")])
    assert 'href="https://github.com/o/r/blob/abc123/lib/a.go#L10-L12"' in doc
    doc = _report(findings=[_finding(location="lib/a.go, lib/b.go")])
    assert "/blob/" not in doc
    assert '<span class="location">lib/a.go, lib/b.go</span>' in doc


def test_from_file_snippet_is_captioned_and_linked(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "a.go").write_text("package a\nfunc f() {}\nvar x = 1\n")
    snip = render.from_file("lib/a.go", 2, 3)
    assert isinstance(snip, str)
    assert (snip.path, snip.start, snip.end) == ("lib/a.go", 2, 3)
    doc = _report(findings=[_finding(snippets=[snip])])
    assert '<div class="snip-cap"><a href="https://github.com/o/r/blob/abc123/lib/a.go#L2-L3"' in doc
    assert ">lib/a.go:2-3</a>" in doc
    assert "<summary>Code (1)</summary>" in doc


def test_repeated_snippet_links_back_to_first_finding(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.go").write_text("package a\nfunc f() {}\n")
    snip = render.from_file("a.go", 1, 2)
    plain = render.render_snippet("x := 1", first_line=5)
    doc = _report(findings=[_finding(snippets=[snip, plain]),
                            _finding(id="2-other", severity="low", snippets=[plain, snip])])
    assert doc.count('class="snip-cap"') == 1
    assert doc.count('<span class="kw">package</span>') == 1
    assert '<span class="mono">a.go:1-2</span>: shown in <a href="#1-test-finding">' in doc
    assert 'Same snippet: shown in <a href="#1-test-finding">' in doc


def test_render_snippet_has_no_caption():
    doc = _report(findings=[_finding()])
    assert "snip-cap" not in doc.split("</style>", 1)[1]


def test_no_copy_as_comment():
    doc = _report(findings=[_finding(summary="B")])
    assert "Copy as comment" not in doc


def test_meta_is_one_line_with_short_head():
    doc = _report(meta={**_META, "head_commit": "0123456789abcdef0123"})
    meta = doc[doc.index('<p class="meta">'):doc.index("</p>", doc.index('<p class="meta">'))]
    assert '<a href="https://github.com/o/r/pull/1">PR #1</a>' in meta
    assert 'title="0123456789abcdef0123">0123456789ab</span>' in meta
    assert "copy(&quot;0123456789abcdef0123&quot;, this)" in meta


def test_file_line_refs_in_text_link_to_head_commit(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "a.go").write_text("package a\n")
    blob = "https://github.com/o/r/blob/abc123/lib/a.go"
    doc = _report(findings=[_finding(
        cause="<p>See <code>lib/a.go:475-511</code> and lib/a.go:7.</p>",
        preconditions={"rows": [("x", "low", "Verified: lib/a.go:3–4")], "overall": ("low", "y")},
        repro=render.render_trace(["call `lib/a.go:9`"]),
    )])
    assert f'<code><a class="ref" href="{blob}#L475-L511" title="Open at head commit">lib/a.go:475-511</a></code>' in doc
    assert f'<a class="ref" href="{blob}#L7" title="Open at head commit">lib/a.go:7</a>.' in doc
    assert f'href="{blob}#L3-L4"' in doc
    assert f'href="{blob}#L9"' in doc


def test_file_line_refs_left_alone_where_they_do_not_belong(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "a.go").write_text("package a\n")
    doc = _report(findings=[_finding(
        cause="<p>host.windows.net:1433, lib/missing.go:5, https://x.io/lib/a.go:1, "
              '<a href="#z">lib/a.go:2</a></p>',
        snippets=[render.render_snippet("// lib/a.go:3", first_line=1)],
    )])
    assert doc.count('class="ref"') == 0
    assert '<a href="#z">lib/a.go:2</a>' in doc
    # Without a GitHub PR URL nothing is linked.
    doc = _report(meta={**_META, "url": "file:///x"}, findings=[_finding(cause="<p>lib/a.go:7</p>")])
    assert 'class="ref"' not in doc
