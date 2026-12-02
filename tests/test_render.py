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
    assert out.count('stroke="#e74c3c"') == 2  # danger and fail lines
    assert out.count('fill="#e74c3c"') == 1    # the red arrowhead marker
    assert out.count('stroke-dasharray="6 4"') == 2  # reply and fail
    assert "-d)" in out and "-n)" in out  # both markers referenced


def test_sequence_self_message_note_and_mark():
    out = render.render_sequence(["a", "b"], [
        ("mark", "t = 60 s"),
        ("msg", "a", "a", "cache hit"),
        ("note", ["a", "b"], "two\nlines"),
    ])
    assert "t = 60 s" in out
    assert "cache hit" in out
    assert "<path d=" in out  # self message loop
    assert 'fill="#2a2d23"' in out  # note box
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
        "category": "a",
        "rule": "R2",
        "impact": "<p>users see X</p>",
        "description": "<p>desc</p>",
        "assumptions": _ASSUMPTIONS,
        "action": "<p>act</p>",
        "snippets": [render.render_snippet("x := 1", lexer="go", first_line=10)],
        "fails": [("S1", "both replicas install")],
    }
    f.update(over)
    return f


_ASSUMPTIONS = {
    "rows": [
        ("An admin repoints the app", "low", "privileged and audited"),
        ("A session is live in the window", "high", "clients run for hours"),
    ],
    "overall": ("low-to-medium", "weakest link is the admin action"),
}

_PROPERTIES = [
    ("Safety", [
        {"id": "S1", "title": "Single owner", "statement": "One install in flight.",
         "validate": "Race two replicas."},
        {"id": "S2", "title": "No reinstall", "statement": "Joined agents stay.",
         "validate": "Empty-store scenario test."},
    ]),
    ("Liveness", [
        {"id": "L1", "title": "No stuck states", "statement": "Every state exits.",
         "validate": "Simulator with crashes."},
    ]),
]

_PRIORITIES = "<ol><li>A state-machine model</li></ol>"


def _report(meta=_META, findings=(), properties=_PROPERTIES, priorities=_PRIORITIES):
    return render.render_report(meta, list(findings), properties, priorities)


def test_render_report_smoke():
    doc = _report(
        meta={
            "reviewer": "test-model",
            "generated": "2026-06-10T00:00:00+00:00",
            "pr": 1,
            "url": "https://github.com/o/r/pull/1",
            "head_commit": "abc123",
            "base_branch": "master",
        },
        findings=[_finding(), _finding(id="2-low-thing", severity="low", rule=None)],
    )
    assert doc.startswith("<!DOCTYPE html>")
    assert '<h2 id="findings">Findings</h2>' in doc
    assert 'class="index"' in doc
    assert "1-test-finding" in doc
    assert "2-low-thing" in doc
    assert "badge rule" in doc
    # Self-contained: nothing loaded from the network.
    assert "<link" not in doc
    assert "src=" not in doc


def test_finding_renders_bluf_before_description():
    doc = _report(
        meta=_META,
        findings=[_finding(bluf="Auth bypass: Authorize never checks ctx")],
    )
    assert 'class="bluf"' in doc
    assert "Auth bypass: Authorize never checks ctx" in doc
    # BLUF leads the finding -- it sits above the Description label.
    assert doc.index('class="bluf"') < doc.index(">Description<")


def test_finding_without_bluf_omits_it():
    doc = _report(meta=_META, findings=[_finding()])
    assert 'class="bluf"' not in doc


def test_finding_renders_minimal_repro_section():
    doc = _report(
        meta=_META,
        findings=[_finding(repro="<ol><li>call Authorize(nil)</li></ol>")],
    )
    assert "Minimal repro" in doc
    assert "call Authorize(nil)" in doc


def test_finding_without_repro_omits_section():
    doc = _report(meta=_META, findings=[_finding()])
    assert "Minimal repro" not in doc


# ---------------------------------------------------------------------------
# User impact and threat-model assumptions.
# ---------------------------------------------------------------------------

def test_impact_renders_between_bluf_and_description():
    doc = _report(
        meta=_META,
        findings=[_finding(bluf="Auth bypass", impact="<p>every login is refused</p>")],
    )
    assert 'class="impact"' in doc
    assert ">User impact<" in doc
    assert "every login is refused" in doc
    assert doc.index('class="bluf"') < doc.index('class="impact"') < doc.index(">Description<")


def test_missing_impact_raises():
    import pytest
    for bad in ({"impact": None}, {"impact": ""}, {"impact": "   "}):
        with pytest.raises(ValueError, match="impact"):
            _report(meta=_META, findings=[_finding(**bad)])


def test_finding_without_impact_key_raises():
    import pytest
    f = _finding()
    del f["impact"]
    with pytest.raises(ValueError, match="impact"):
        _report(meta=_META, findings=[f])


def test_assumptions_table_renders_rows_and_overall():
    doc = _report(meta=_META, findings=[_finding()])
    assert 'class="assumptions"' in doc
    assert "Threat-model assumptions" in doc
    assert "An admin repoints the app" in doc
    assert "clients run for hours" in doc
    assert '<span class="lk low">Low</span>' in doc
    assert '<span class="lk high">High</span>' in doc
    # The combined likelihood is a row on the card; the table folds below it.
    assert 'class="row overall"' in doc
    assert '<span class="lk low-to-medium">Low to medium</span> weakest link' in doc
    assert '<details class="assumptions"><summary>Threat-model assumptions (2)</summary>' in doc
    assert doc.index('class="row overall"') < doc.index('<details class="assumptions">')
    # Both precede the folded description.
    assert doc.index('class="assumptions"') < doc.index(">Description<")


def test_assumptions_table_precedes_repro():
    doc = _report(meta=_META, findings=[_finding(repro="<p>rp</p>")])
    assert doc.index('class="assumptions"') < doc.index("Minimal repro")


def test_unknown_likelihood_raises():
    import pytest
    bad = {"rows": [("a", "probably", "b")], "overall": ("low", "x")}
    with pytest.raises(ValueError, match="unknown likelihood 'probably'"):
        _report(meta=_META, findings=[_finding(assumptions=bad)])
    bad = {"rows": [("a", "low", "b")], "overall": ("certain", "x")}
    with pytest.raises(ValueError, match="unknown likelihood 'certain'"):
        _report(meta=_META, findings=[_finding(assumptions=bad)])


def test_malformed_assumptions_raise():
    import pytest
    with pytest.raises(ValueError, match="rows is empty"):
        _report(meta=_META, findings=[_finding(assumptions={"rows": [], "overall": ("low", "x")})])
    with pytest.raises(ValueError, match="assumption, likelihood, rationale"):
        _report(meta=_META, findings=[_finding(assumptions={"rows": [("a", "low")], "overall": ("low", "x")})])
    with pytest.raises(ValueError, match="overall"):
        _report(meta=_META, findings=[_finding(assumptions={"rows": [("a", "low", "b")]})])


def test_assumptions_required_for_medium_and_above():
    import pytest
    for sev in ("blocker", "high", "medium"):
        with pytest.raises(ValueError, match="assumptions"):
            _report(meta=_META, findings=[_finding(severity=sev, assumptions=None)])


def test_assumptions_optional_for_low_and_nit():
    for sev in ("low", "nit"):
        doc = _report(meta=_META, findings=[_finding(severity=sev, assumptions=None)])
        assert 'class="assumptions"' not in doc
        assert "users see X" in doc  # impact still mandatory and rendered


def test_likelihood_scale_is_exported_and_styled():
    doc = _report(meta=_META, findings=[_finding()])
    assert render.LIKELIHOODS == ("very-low", "low", "low-to-medium", "medium", "high")
    for lk in render.LIKELIHOODS:
        assert f".lk.{lk}" in doc


def test_one_column_and_prose_blocks():
    doc = _report(meta=_META, findings=[_finding()])
    assert "max-width: 80rem" in doc
    # Description, action and priorities are prose; snippets and tables are not wrapped.
    assert '<div class="prose"><p>desc</p></div>' in doc
    assert '<div class="prose"><p>act</p></div>' in doc
    assert doc.count('class="prose"') == 3


def test_report_mandates_dark_theme():
    doc = _report(meta=_META, findings=[_finding()])
    # Dark is mandated, not merely offered: the OS light preference is
    # overridden and no light color-scheme survives anywhere.
    assert "color-scheme: dark" in doc
    assert "color-scheme: light" not in doc


# ---------------------------------------------------------------------------
# Validation properties.
# ---------------------------------------------------------------------------

def test_finding_fails_list_links_to_properties():
    doc = _report(findings=[_finding(fails=[("S1", "both replicas install"),
                                             ("L1", "record stays IN_PROGRESS")])])
    assert 'class="row fails"' in doc
    assert '<a href="#prop-S1"><b class="mono">S1</b> Single owner</a>: both replicas install' in doc
    assert '<a href="#prop-L1">' in doc
    # Classifies the failure right after the impact and action, before the mechanism.
    assert doc.index('class="impact"') < doc.index('class="row fails"') < doc.index(">Description<")


def test_properties_section_links_back_to_findings():
    doc = _report(findings=[_finding(), _finding(id="2-other", fails=[("S1", "x"), ("S2", "y")])])
    assert '<h2 id="validation-properties">Validation properties</h2>' in doc
    # One table; each group is a header row.
    assert doc.count('<table class="props">') == 1
    assert '<tr class="group"><th colspan="4">Safety</th></tr>' in doc
    assert '<tr class="group"><th colspan="4">Liveness</th></tr>' in doc
    s1 = doc[doc.index('<tr id="prop-S1">'):]
    s1 = s1[:s1.index("</tr>")]
    assert '<a class="mono" href="#1-test-finding">1-test-finding</a>' \
           '<a class="mono" href="#2-other">2-other</a>' in s1
    # A property no finding fails is a test target, not an error.
    l1 = doc[doc.index('<tr id="prop-L1">'):]
    assert l1[:l1.index("</tr>")].endswith('<td class="none">—</td>')
    # Section follows the findings and closes with the priorities.
    assert doc.index('id="1-test-finding"') < doc.index('id="validation-properties"')
    assert doc.index('id="validation-properties"') < doc.index(">Validation priorities<")
    assert "A state-machine model" in doc


def test_properties_section_rendered_without_findings():
    doc = _report(findings=[])
    assert "No findings." in doc
    assert 'id="validation-properties"' in doc


def test_finding_without_fails_raises():
    import pytest
    for bad in ({"fails": None}, {"fails": []}):
        with pytest.raises(ValueError, match="fails no validation property"):
            _report(findings=[_finding(**bad)])
    f = _finding()
    del f["fails"]
    with pytest.raises(ValueError, match="fails no validation property"):
        _report(findings=[f])


def test_fails_unknown_or_malformed_raises():
    import pytest
    with pytest.raises(ValueError, match="unknown property 'X9'"):
        _report(findings=[_finding(fails=[("X9", "x")])])
    with pytest.raises(ValueError, match="property_id, how"):
        _report(findings=[_finding(fails=[("S1",)])])


def test_malformed_properties_raise():
    import pytest
    prop = {"id": "S1", "title": "t", "statement": "s", "validate": "v"}
    with pytest.raises(ValueError, match="properties is empty"):
        _report(properties=[])
    with pytest.raises(ValueError, match="group 'Safety' is empty"):
        _report(properties=[("Safety", [])])
    with pytest.raises(ValueError, match=r"\(name, \[property"):
        _report(properties=[("Safety",)])
    with pytest.raises(ValueError, match="duplicate property id 'S1'"):
        _report(properties=[("Safety", [prop]), ("Other", [prop])])
    for key in ("id", "title", "statement", "validate"):
        with pytest.raises(ValueError, match=f"has no {key}"):
            _report(properties=[("Safety", [{**prop, key: " "}])])


def test_missing_priorities_raises():
    import pytest
    for bad in (None, "", "  "):
        with pytest.raises(ValueError, match="priorities"):
            _report(findings=[_finding()], priorities=bad)


# ---------------------------------------------------------------------------
# Layout: index, card order, folding, snippets, copy as comment.
# ---------------------------------------------------------------------------

def test_index_lists_findings_by_severity_with_links():
    doc = _report(findings=[_finding(id="2-low-thing", severity="low", bluf="Minor"),
                            _finding(bluf="Auth bypass")])
    index = doc[doc.index('class="index"'):doc.index("</table>", doc.index('class="index"'))]
    assert index.index('href="#1-test-finding"') < index.index('href="#2-low-thing"')
    assert '<span class="badge high">High</span>' in index
    assert ">lib/a.go:10<" in index
    assert "Auth bypass" in index
    assert 'href="#prop-S1"' in index
    # Cards follow the index in the same order.
    assert doc.index('id="1-test-finding"') < doc.index('id="2-low-thing"')
    assert doc.index('class="index"') < doc.index('id="1-test-finding"')


def test_card_leads_with_impact_action_fails_then_folded_evidence():
    doc = _report(findings=[_finding(bluf="B", repro="<p>rp</p>")])
    order = ['class="bluf"', 'class="impact"', 'class="row action"', 'class="row fails"',
             'class="row overall"', '<details class="why" open>', ">Description<",
             "Minimal repro", '<details class="code">']
    positions = [doc.index(s) for s in order]
    assert positions == sorted(positions)


def test_low_and_nit_fold_why():
    for sev in ("low", "nit"):
        doc = _report(findings=[_finding(severity=sev, assumptions=None)])
        assert '<details class="why"><summary>Why</summary>' in doc
        assert '<details class="why" open>' not in doc


def test_category_renders_as_word_with_tooltip():
    doc = _report(findings=[_finding(category="e")])
    assert '>Property check</span>' in doc
    assert 'title="Found checking the change' in doc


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


def test_html_to_md_subset():
    md = render._html_to_md(
        '<p>Use <code>a &lt; b</code> and <b>stop</b>, see <a href="https://x">docs</a>.</p>'
        "<ol><li>one</li><li>two</li></ol><ul><li>dot</li></ul><p>end</p>")
    assert md == ("Use `a < b` and **stop**, see [docs](https://x).\n\n"
                  "1. one\n2. two\n\n- dot\n\nend")


def test_copy_as_comment_carries_bluf_location_impact_action():
    doc = _report(findings=[_finding(bluf="Auth <code>bypass</code>")])
    md = render._comment_md(_finding(bluf="Auth <code>bypass</code>"))
    assert md == "**Auth `bypass`** (`lib/a.go:10`)\n\nusers see X\n\nact"
    import html as _html
    import json as _json
    assert _html.escape(f"copy({_json.dumps(md)}, this)", quote=True) in doc
    assert ">Copy as comment</button>" in doc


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
        description="<p>See <code>lib/a.go:475-511</code> and lib/a.go:7.</p>",
        assumptions={"rows": [("x", "low", "Verified: lib/a.go:3–4")], "overall": ("low", "y")},
        repro=render.render_trace(["call `lib/a.go:9`"]),
    )])
    assert f'<code><a class="ref" href="{blob}#L475-L511" title="Open at head commit">lib/a.go:475-511</a></code>' in doc
    assert f'<a class="ref" href="{blob}#L7" title="Open at head commit">lib/a.go:7</a>.' in doc
    assert f'href="{blob}#L3-L4"' in doc
    assert f'href="{blob}#L9"' in doc
    # The index's location column links too.
    index = doc[doc.index('class="index"'):doc.index("</table>", doc.index('class="index"'))]
    assert f'href="{blob}#L10"' in index


def test_file_line_refs_left_alone_where_they_do_not_belong(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "a.go").write_text("package a\n")
    doc = _report(findings=[_finding(
        description="<p>host.windows.net:1433, lib/missing.go:5, https://x.io/lib/a.go:1, "
                    '<a href="#z">lib/a.go:2</a></p>',
        snippets=[render.render_snippet("// lib/a.go:3", first_line=1)],
    )])
    assert doc.count('class="ref"') == 1  # only the index location
    assert '<a href="#z">lib/a.go:2</a>' in doc
    # Without a GitHub PR URL nothing is linked.
    doc = _report(meta={**_META, "url": "file:///x"}, findings=[_finding(description="<p>lib/a.go:7</p>")])
    assert 'class="ref"' not in doc
