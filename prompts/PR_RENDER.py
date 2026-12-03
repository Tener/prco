"""Rendering helpers for PR review reports.

Saves the LLM from re-deriving syntax coloring + the report HTML each
review. Stdlib only -- imported from a generator script in the
worktree and run with plain python3:

    python3 generate_report.<suffix>.py

Typical usage:

    from PR_RENDER import (render_report, render_snippet, render_trace,
                           render_sequence, from_file)

    snippet = from_file(
        "lib/srv/db/common/auth.go",
        1119, 1148,
        hl_lines=[1125, 1126],
    )

    html_doc = render_report(
        meta={
            "reviewer":    "Claude Opus 5.5",
            "generated":   "2026-05-20T14:32:11+02:00",
            "pr":          61168,
            "url":         "https://github.com/gravitational/teleport/pull/61168",
            "head_commit": "abc123...",  # full SHA
            "base_branch": "master",
        },
        findings=[
            {
                "id":          "1-null-deref",
                "severity":    "high",          # blocker|high|medium|low|nit
                "location":    "lib/srv/db/common/auth.go:1119-1148",
                "rule":        "silent-invariant",  # a named rule from the prompt, or None
                # Optional. URL of the PR review thread that already
                # raises this; shown as an "Open thread" link.
                "thread":      None,
                "summary":     "Helper drops the invariant",  # the problem, in a few words
                # Required. What the affected person sees and can(not) do,
                # in their terms; never a restatement of the code.
                "impact":      "<p>Users with long-lived sessions send ...</p>",
                "cause":       "<p>The helper ...</p>",   # root cause: the mechanism
                # Required for blocker/high/medium, optional below. What
                # must be true for the failure to happen, each rated on
                # the fixed likelihood scale, plus the overall likelihood
                # (weakest necessary link).
                "preconditions": {
                    "rows": [
                        ("An admin repoints the app at another upstream",
                         "low", "Privileged, audited action; migrations make it plausible"),
                        ("A session is live within the window",
                         "high", "Clients run for hours and reconnect on error"),
                    ],
                    "overall": ("low", "Needs a privileged actor; then near-certain"),
                },
                # Steps to reproduce. A failing test or code excerpt goes
                # through render_snippet; a step-by-step scenario goes
                # through render_trace (numbered prose steps, `code`
                # spans, optional expected/actual footer); timing or
                # ordering across several parties (a race, cache skew,
                # a replay) goes through render_sequence (inline-SVG
                # sequence diagram). Never put prose steps in a code
                # block behind // comments.
                "repro":       render_trace(
                    ["run `tsh mcp login sentry`",
                     ("token expires", "provider issued no refresh token"),
                     ("client request", ["GetAuthHeader -> refresh", "probe returns 200"])],
                    preamble="Source trace; not a cluster run.",
                    expected="request is sent without a header",
                    actual="login-required error on every request",
                ),
                "fix":         "<p>State the invariant ...</p>",   # suggested fix
                # Optional. External sources the finding rests on: product
                # docs, RFCs, specs. (title, url) pairs; title is plain text.
                "references":  [("RFC 6749 §6: Refreshing an Access Token",
                                 "https://www.rfc-editor.org/rfc/rfc6749#section-6")],
                "snippets":    [snippet],
                # Required. The acceptance criteria this finding violates,
                # each with how it violates them (HTML, one clause).
                "violates":    [("S1", "two replicas both refresh the token")],
            },
        ],
        # Required. Acceptance criteria in groups; IDs are unique across
        # all groups. Each group is (name, [criterion, ...]).
        criteria=[
            ("Safety", [
                {"id":        "S1",
                 "title":     "Single refresher",
                 "statement": "At most one refresh per token is in flight.",
                 "verify":    "Concurrency test racing two refreshes."},
            ]),
        ],
        # Required. Testing priorities: the few efforts that carry most
        # of the weight.
        priorities="<ol><li>A model of the refresh state machine ...</li></ol>",
    )
    open("PR_REVIEW_REPORT.<suffix>.html", "w").write(html_doc)

The report opens with a contents list (a sticky sidebar on wide
screens) and a one-line summary, then a findings table and one card
per finding ordered by severity (Blocker > High > Medium > Low > Nit);
input order is preserved inside each severity. A card leads with the
summary, impact, suggested fix, violated criteria and likelihood; the
root cause, steps to reproduce and references fold under "Details" (folded for low
and nit), the preconditions table and the snippets fold below it.

from_file snippets are captioned path:start-end and linked to the file
at the head commit; a snippet shown in an earlier finding renders as a
link back to it, so pass the same from_file result to every finding
that needs it. render_snippet output has no caption.

A dir/file.ext:line or dir/file.ext:start-end reference anywhere in
the report's text (prose, tables, traces, the finding location) links
to those lines at the head commit when the file exists in the
worktree; write references as paths relative to the worktree root.

Each finding links to the criteria it violates; the acceptance
criteria section after the findings links back from each criterion to
the findings that violate it, and closes with the testing priorities.

Likelihood scale (LIKELIHOODS): very-low, low, low-to-medium, medium,
high. Any other value raises. Likelihood and severity are separate
judgments: a high-severity, low-likelihood finding is a legitimate
outcome and the table is where that split is made visible.
"""
import html
import json
import os
import re
from html.parser import HTMLParser

CSS_CLASS = "hl"


# ---------------------------------------------------------------------------
# Snippet rendering: stdlib syntax coloring.
# ---------------------------------------------------------------------------
# Token classes: kw (keyword), str (string), com (comment), num (number).
# One regex alternation per language, applied to the whole snippet (not
# per line) so block comments and raw/triple-quoted strings can span
# lines. Spans are split at newlines, so each rendered line is
# self-contained inside the gutter table.

_NUMBER = r"\b(?:0[xXbBoO][0-9a-fA-F_]+|\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?)\b"
_WORD = r"[A-Za-z_][A-Za-z0-9_]*"
_DQ = r'"(?:\\.|[^"\\\n])*"'   # double-quoted, backslash escapes, one line
_SQ = r"'(?:\\.|[^'\\\n])*'"   # single-quoted, backslash escapes, one line

_LANG_SPECS = {
    "go": dict(
        line_comment=r"//",
        block_comment=(r"/\*", r"\*/"),
        strings=(r"`[^`]*`", _DQ, _SQ),
        keywords=frozenset("""
            break case chan const continue default defer else fallthrough
            for func go goto if import interface map package range return
            select struct switch type var nil true false iota
        """.split()),
    ),
    "python": dict(
        line_comment=r"#",
        strings=(
            r"(?:[rRbBuUfF]{1,2})?'''.*?(?:'''|\Z)",
            r'(?:[rRbBuUfF]{1,2})?""".*?(?:"""|\Z)',
            r"(?:[rRbBuUfF]{1,2})?" + _DQ,
            r"(?:[rRbBuUfF]{1,2})?" + _SQ,
        ),
        keywords=frozenset("""
            False None True and as assert async await break class continue
            def del elif else except finally for from global if import in is
            lambda match nonlocal not or pass raise return self try while
            with yield case
        """.split()),
    ),
    "typescript": dict(
        line_comment=r"//",
        block_comment=(r"/\*", r"\*/"),
        strings=(r"`(?:\\.|[^`\\])*`", _DQ, _SQ),
        keywords=frozenset("""
            abstract any as async await boolean break case catch class const
            continue debugger declare default delete do else enum export
            extends false finally for from function get if implements import
            in instanceof interface is keyof let namespace never new null
            number of private protected public readonly return set static
            string super switch this throw true try type typeof undefined
            unknown var void while with yield
        """.split()),
    ),
    "bash": dict(
        line_comment=r"#",
        strings=(_DQ, _SQ),
        keywords=frozenset("""
            if then else elif fi for while until do done case esac function
            in select time return break continue local export readonly
            declare unset shift exit trap set eval exec source true false
        """.split()),
    ),
    "rust": dict(
        line_comment=r"//",
        block_comment=(r"/\*", r"\*/"),
        strings=(_DQ,),  # no single quotes: 'a is a lifetime, not a string
        keywords=frozenset("""
            as async await box break const continue crate dyn else enum
            extern false fn for if impl in let loop match mod move mut pub
            ref return self Self static struct super trait true type unsafe
            use where while
        """.split()),
    ),
    "proto": dict(
        line_comment=r"//",
        block_comment=(r"/\*", r"\*/"),
        strings=(_DQ,),
        keywords=frozenset("""
            syntax package import option message enum service rpc returns
            stream repeated optional required oneof map reserved extend
            extensions true false string bytes bool double float int32 int64
            uint32 uint64 sint32 sint64 fixed32 fixed64 sfixed32 sfixed64
        """.split()),
    ),
    "yaml": dict(
        line_comment=r"#",
        strings=(_DQ, _SQ),
        keywords=frozenset("true false null yes no on off".split()),
    ),
    "toml": dict(
        line_comment=r"#",
        strings=(r'""".*?(?:"""|\Z)', _DQ, _SQ),
        keywords=frozenset("true false".split()),
    ),
    "json": dict(
        strings=(_DQ,),
        keywords=frozenset("true false null".split()),
    ),
    "sql": dict(
        line_comment=r"--",
        block_comment=(r"/\*", r"\*/"),
        strings=(_SQ,),
        ci_keywords=True,
        keywords=frozenset("""
            SELECT FROM WHERE AND OR NOT NULL IN IS LIKE BETWEEN EXISTS
            INSERT INTO VALUES UPDATE SET DELETE CREATE TABLE INDEX VIEW
            DROP ALTER ADD COLUMN PRIMARY KEY FOREIGN REFERENCES UNIQUE
            DEFAULT JOIN LEFT RIGHT INNER OUTER FULL CROSS ON AS GROUP BY
            ORDER HAVING LIMIT OFFSET UNION ALL DISTINCT CASE WHEN THEN
            ELSE END BEGIN COMMIT ROLLBACK TRANSACTION
        """.split()),
    ),
}
_LANG_SPECS["javascript"] = _LANG_SPECS["typescript"]


def _compile(spec):
    """Build (regex, group index -> token class) for one language spec.

    Alternation order matters: comments, then strings, then numbers,
    then words. The regex engine tries alternatives at each text
    position, so a '#' inside a string never starts a comment (the
    string alternative consumes past it first).
    """
    parts, classes = [], []

    def add(cls, pattern):
        parts.append(f"(?P<g{len(classes)}>{pattern})")
        classes.append(cls)

    if "block_comment" in spec:
        opener, closer = spec["block_comment"]
        add("com", f"{opener}.*?(?:{closer}|\\Z)")
    if "line_comment" in spec:
        add("com", spec["line_comment"] + r"[^\n]*")
    for s in spec.get("strings", ()):
        add("str", s)
    add("num", _NUMBER)
    add("word", _WORD)
    return re.compile("|".join(parts), re.S), classes


_COMPILED = {
    name: (*_compile(spec), spec) for name, spec in _LANG_SPECS.items()
}


def _tokens(code, lexer):
    """Yield (token_class_or_None, text) pairs covering all of `code`."""
    compiled = _COMPILED.get(lexer)
    if compiled is None:
        yield None, code
        return
    rx, classes, spec = compiled
    pos = 0
    for m in rx.finditer(code):
        if m.start() > pos:
            yield None, code[pos:m.start()]
        cls, text = classes[int(m.lastgroup[1:])], m.group()
        if cls == "word":
            word = text.upper() if spec.get("ci_keywords") else text
            cls = "kw" if word in spec["keywords"] else None
        yield cls, text
        pos = m.end()
    if pos < len(code):
        yield None, code[pos:]


def _highlight_lines(code, lexer):
    """HTML for each line of `code`: tokens in spans, all text escaped.
    Spans never cross newlines."""
    lines = [[]]
    for cls, text in _tokens(code, lexer):
        for i, part in enumerate(text.split("\n")):
            if i:
                lines.append([])
            if not part:
                continue
            esc = html.escape(part)
            lines[-1].append(f'<span class="{cls}">{esc}</span>' if cls else esc)
    return ["".join(parts) for parts in lines]


def style_css() -> str:
    """Token palette + line-highlight CSS for a single inline <style>
    block. render_report() emits this automatically; call it directly
    only if you embed snippets outside the standard report."""
    c = CSS_CLASS
    return (
        f".{c} .kw  {{ color: #c678dd; font-weight: 600; }}\n"
        f".{c} .str {{ color: #98c379; }}\n"
        f".{c} .com {{ color: #7f848e; font-style: italic; }}\n"
        f".{c} .num {{ color: #d19a66; }}\n"
        f".{c} .hll {{ display: block; background: rgba(255, 213, 79, 0.12); }}\n"
        f".{c} td.code {{ width: 100%; }}\n"
    )


# TODO: default lexer to plain text (or require it); "go" colours
# non-Go snippets with Go keywords. from_file guesses from the extension.
def render_snippet(code: str, *, lexer: str = "go",
                   first_line: int = 1, hl_lines=None) -> str:
    """One syntax-colored code block.

    code:       snippet text.
    lexer:      language name (`go`, `python`, `proto`, ...); unknown
                names render as escaped plain text.
    first_line: 1-based file line of code's first line; shown in the
                gutter and used to translate hl_lines.
    hl_lines:   absolute file line numbers to emphasize.
    """
    hl = set(hl_lines or [])
    lines = _highlight_lines(code.rstrip("\n"), lexer)
    gutter = "\n".join(str(first_line + i) for i in range(len(lines)))
    body = "".join(
        f'<span class="hll">{line}\n</span>' if first_line + i in hl
        else f"{line}\n"
        for i, line in enumerate(lines)
    )
    return (
        f'<div class="{CSS_CLASS}"><table><tr>'
        f'<td class="linenos"><pre>{gutter}</pre></td>'
        f'<td class="code"><pre>{body}</pre></td>'
        f'</tr></table></div>'
    )


class Snippet(str):
    """A rendered code block that remembers its source range. The report
    captions it with path:start-end, links it to the file at the head
    commit, and shows a repeated one only once."""

    def __new__(cls, html_block: str, path: str, start: int, end: int):
        s = super().__new__(cls, html_block)
        s.path, s.start, s.end = path, start, end
        return s


def from_file(path: str, start_line: int, end_line: int, *,
              lexer: str | None = None, hl_lines=None) -> Snippet:
    """Render lines [start_line, end_line] of `path` (1-based, inclusive).

    `path` is relative to the worktree root; the report links it to the
    file at the head commit. `lexer` defaults to a guess from the
    extension; pass explicitly to override or for files whose extension
    isn't covered below. Unknown languages render as escaped plain text.
    """
    with open(path) as f:
        lines = f.readlines()
    end_line = min(end_line, len(lines))
    snippet = "".join(lines[start_line - 1:end_line])
    if lexer is None:
        lexer = _guess_lexer(path)
    return Snippet(render_snippet(snippet, lexer=lexer,
                                  first_line=start_line, hl_lines=hl_lines),
                   path, start_line, end_line)


def _inline(text: str) -> str:
    """Escape prose, turn `backticks` into <code>, and ' -> ' into an arrow."""
    out = []
    for part in re.split(r"(`[^`\n]*`)", str(text)):
        if len(part) >= 2 and part.startswith("`") and part.endswith("`"):
            out.append(f"<code>{html.escape(part[1:-1])}</code>")
        else:
            out.append(html.escape(part).replace(" -&gt; ", " → "))
    return "".join(out)


def _trace_items(steps) -> str:
    items = []
    for step in steps:
        note = ""
        children = ""
        if isinstance(step, (tuple, list)):
            if len(step) != 2:
                raise ValueError(f"trace step must be text, (text, note) or (text, [substeps]); got {step!r}")
            text, extra = step
            if isinstance(extra, (list, tuple)):
                children = f"<ol>{_trace_items(extra)}</ol>"
            elif extra:
                note = f'<span class="note">{_inline(extra)}</span>'
        else:
            text = step
        items.append(f"<li>{_inline(text)}{note}{children}</li>")
    return "".join(items)


def render_trace(steps, *, preamble=None, expected=None, actual=None) -> str:
    """A scenario repro: numbered steps in prose, not a code block.

    steps:    list of steps. Each is a string, a (text, note) pair where
              note is a dimmed observation shown after the step, or a
              (text, [substeps]) pair for a nested list. In any text,
              `backticks` render as code and ' -> ' as an arrow.
    preamble: optional dimmed line above the steps, e.g. "Source trace;
              not a cluster run."
    expected: optional "what should happen" line.
    actual:   optional "what happens" line.

    Use this for step-by-step scenarios (user actions, timing, call
    chains). Use render_snippet for a failing test, a code excerpt, or a
    shell transcript.
    """
    if not steps:
        raise ValueError("render_trace needs at least one step")
    pre = f'<p class="trace-pre">{_inline(preamble)}</p>' if preamble else ""
    outcome = ""
    if expected or actual:
        rows = []
        if expected:
            rows.append(f'<span class="lbl exp">Expected</span><span>{_inline(expected)}</span>')
        if actual:
            rows.append(f'<span class="lbl act">Actual</span><span>{_inline(actual)}</span>')
        outcome = f'<div class="trace-outcome">{"".join(rows)}</div>'
    return f'<div class="trace">{pre}<ol>{_trace_items(steps)}</ol>{outcome}</div>'


# ---------------------------------------------------------------------------
# Sequence diagrams: inline SVG, no external resources.
# ---------------------------------------------------------------------------

_SEQ_FONT = 13
_SEQ_PAD = 12
_SEQ_HEAD_H = 30
_SEQ_ROW = 38
_SEQ_KINDS = {
    #          stroke              dash   marker
    "call":   ("var(--text-2)",    "",    "n"),
    "reply":  ("var(--text-2)",    "6 4", "n"),
    "danger": ("var(--seq-harm)",  "",    "d"),
    "fail":   ("var(--seq-harm)",  "6 4", "d"),
}
_seq_counter = [0]


def _seq_px(text: str) -> float:
    """Approximate rendered width of text at _SEQ_FONT."""
    return len(re.sub(r"`", "", str(text))) * _SEQ_FONT * 0.6


def _seq_text(x, y, text, *, anchor="middle", fill="var(--text)", size=_SEQ_FONT, italic=False):
    """SVG <text> with `backticks` as monospace tspans."""
    spans = []
    for part in re.split(r"(`[^`\n]*`)", str(text)):
        if not part:
            continue
        if len(part) >= 2 and part.startswith("`") and part.endswith("`"):
            spans.append(f'<tspan font-family="ui-monospace, Menlo, monospace" '
                         f'font-size="{size - 1}">{html.escape(part[1:-1])}</tspan>')
        else:
            spans.append(html.escape(part))
    style = ' font-style="italic"' if italic else ""
    # A background-colored stroke painted under the glyphs keeps lifelines
    # and arrows from cutting through labels that cross them.
    halo = ' stroke-width="4" paint-order="stroke" stroke-linejoin="round"'
    return (f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" '
            f'style="fill: {fill}; stroke: var(--inset)" '
            f'font-size="{size}"{style}{halo}>{"".join(spans)}</text>')


def render_sequence(participants, events, *, caption=None) -> str:
    """A sequence diagram as inline SVG (stdlib only, self-contained).

    participants: list of names in left-to-right order.
    events:       list of tuples, in time order:
        ("msg",  src, dst, label[, kind])  arrow from src to dst. kind is
                 "call" (solid, default), "reply" (dashed), "danger"
                 (solid red: the harmful message), or "fail" (dashed red).
                 src == dst draws a self-message.
        ("note", participant_or_list, text)  a note box over one or more
                 participants.
        ("mark", text)  a full-width divider with a label, e.g. "t = 60 s".
    caption:      optional dimmed line under the diagram.

    Labels render `backticks` in monospace. Use this for timing and
    ordering across several parties (races, cache skew, replay); use
    render_trace for a single actor's steps.
    """
    if not participants:
        raise ValueError("render_sequence needs at least one participant")
    if not events:
        raise ValueError("render_sequence needs at least one event")
    names = list(participants)
    index = {n: i for i, n in enumerate(names)}
    _seq_counter[0] += 1
    uid = f"seq{_seq_counter[0]}"

    def require_index(name):
        if name not in index:
            raise ValueError(f"unknown participant {name!r}; known: {names}")
        return index[name]

    # Header boxes hug their labels; column spacing is the widest thing
    # that has to fit between two adjacent lifelines: half a header box on
    # each side, or a message label divided by the columns it spans.
    head_w = [min(max(_seq_px(n) + 20, 80), 260) for n in names]
    need = [90.0]
    for i in range(len(names) - 1):
        need.append(head_w[i] / 2 + head_w[i + 1] / 2 + 16)
    overhang_right = 0.0
    for e in events:
        if e[0] != "msg" or len(e) < 4:
            continue
        i, j = require_index(e[1]), require_index(e[2])
        if i == j:
            # Self message: label sits to the right of the lifeline.
            span = 34 + 8 + _seq_px(e[3])
            if j == len(names) - 1:
                overhang_right = max(overhang_right, span)
            elif len(names) > 1:
                need.append(span + 12)
        else:
            need.append((_seq_px(e[3]) + 24) / abs(i - j))
    col_w = min(max(need), 260)
    xs = [_SEQ_PAD + head_w[0] / 2 + i * col_w for i in range(len(names))]
    width = xs[-1] + max(head_w[-1] / 2, overhang_right) + _SEQ_PAD
    # Notes centred on an edge participant may poke out; widen for them.
    for e in events:
        if e[0] == "note" and len(e) == 3:
            over = [e[1]] if isinstance(e[1], str) else list(e[1])
            cx = sum(xs[require_index(p)] for p in over) / len(over)
            half = (max(_seq_px(l) for l in str(e[2]).split("\n")) + 18) / 2
            width = max(width, cx + half + _SEQ_PAD)
            if cx - half < _SEQ_PAD:
                shift = _SEQ_PAD - (cx - half)
                xs = [x + shift for x in xs]
                width += shift

    body = []
    y = _SEQ_PAD + _SEQ_HEAD_H + 22

    def require(name):
        return xs[require_index(name)]

    for ev in events:
        kind = ev[0]
        if kind == "msg":
            if len(ev) not in (4, 5):
                raise ValueError(f"msg event must be (\"msg\", src, dst, label[, kind]); got {ev!r}")
            _, src, dst, label = ev[:4]
            style = ev[4] if len(ev) == 5 else "call"
            if style not in _SEQ_KINDS:
                raise ValueError(f"unknown message kind {style!r}; expected one of {sorted(_SEQ_KINDS)}")
            stroke, dash, marker = _SEQ_KINDS[style]
            dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
            x1, x2 = require(src), require(dst)
            if src == dst:
                lx = x1 + 34
                body.append(
                    f'<path d="M{x1:.1f},{y + 4:.1f} H{lx:.1f} V{y + 20:.1f} H{x1 + 6:.1f}" fill="none" '
                    f'style="stroke: {stroke}" stroke-width="1.5"{dash_attr} marker-end="url(#{uid}-{marker})"/>')
                body.append(_seq_text(lx + 8, y + 16, label, anchor="start"))
                y += _SEQ_ROW + 6
            else:
                body.append(_seq_text((x1 + x2) / 2, y + 4, label))
                body.append(
                    f'<line x1="{x1:.1f}" y1="{y + 12:.1f}" x2="{x2:.1f}" y2="{y + 12:.1f}" '
                    f'style="stroke: {stroke}" stroke-width="1.5"{dash_attr} marker-end="url(#{uid}-{marker})"/>')
                y += _SEQ_ROW
        elif kind == "note":
            if len(ev) != 3:
                raise ValueError(f"note event must be (\"note\", participants, text); got {ev!r}")
            _, over, text = ev
            over = [over] if isinstance(over, str) else list(over)
            cx = sum(require(p) for p in over) / len(over)
            lines = str(text).split("\n")
            w = max(_seq_px(l) for l in lines) + 18
            h = 10 + 16 * len(lines)
            body.append(
                f'<rect x="{cx - w / 2:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h}" rx="3" '
                f'style="fill: var(--note-bg); stroke: var(--note-border)"/>')
            for i, line in enumerate(lines):
                body.append(_seq_text(cx, y + 17 + 16 * i, line, fill="var(--note-text)", size=_SEQ_FONT - 1))
            y += h + 12
        elif kind == "mark":
            if len(ev) != 2:
                raise ValueError(f"mark event must be (\"mark\", text); got {ev!r}")
            body.append(
                f'<line x1="{_SEQ_PAD}" y1="{y + 12:.1f}" x2="{width - _SEQ_PAD}" y2="{y + 12:.1f}" '
                f'style="stroke: var(--border)" stroke-dasharray="3 5"/>')
            body.append(_seq_text(_SEQ_PAD, y + 8, ev[1], anchor="start", fill="var(--text-2)",
                                  size=_SEQ_FONT - 1, italic=True))
            y += 30
        else:
            raise ValueError(f"unknown event kind {kind!r}; expected msg, note or mark")

    y_end = y + 6
    height = y_end + _SEQ_PAD
    head = []
    for name, x, bw in zip(names, xs, head_w):
        head.append(
            f'<rect x="{x - bw / 2:.1f}" y="{_SEQ_PAD}" width="{bw:.1f}" height="{_SEQ_HEAD_H}" rx="3" '
            f'style="fill: var(--surface); stroke: var(--border)"/>')
        head.append(_seq_text(x, _SEQ_PAD + _SEQ_HEAD_H / 2 + 4, name))
        head.append(
            f'<line x1="{x:.1f}" y1="{_SEQ_PAD + _SEQ_HEAD_H}" x2="{x:.1f}" y2="{y_end:.1f}" '
            f'style="stroke: var(--border)" stroke-dasharray="4 4"/>')

    defs = (
        f'<defs>'
        f'<marker id="{uid}-n" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">'
        f'<path d="M0,0 L8,4 L0,8 z" style="fill: var(--text-2)"/></marker>'
        f'<marker id="{uid}-d" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">'
        f'<path d="M0,0 L8,4 L0,8 z" style="fill: var(--seq-harm)"/></marker>'
        f'</defs>'
    )
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.0f} {height:.0f}" '
        f'width="{width:.0f}" height="{height:.0f}" role="img" '
        f'font-family="-apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif">'
        f'{defs}<rect width="100%" height="100%" style="fill: var(--inset)"/>'
        f'{"".join(head)}{"".join(body)}</svg>'
    )
    cap = f'<p class="seq-caption">{_inline(caption)}</p>' if caption else ""
    return f'<div class="seq">{svg}{cap}</div>'


def _guess_lexer(path: str) -> str:
    ext = path.rsplit(".", 1)[-1].lower()
    return {
        "go":    "go",
        "py":    "python",
        "ts":    "typescript",
        "tsx":   "typescript",
        "js":    "javascript",
        "jsx":   "javascript",
        "sh":    "bash",
        "bash":  "bash",
        "rs":    "rust",
        "proto": "proto",
        "yaml":  "yaml",
        "yml":   "yaml",
        "json":  "json",
        "md":    "markdown",
        "toml":  "toml",
        "sql":   "sql",
    }.get(ext, "text")


# ---------------------------------------------------------------------------
# Full report rendering.
# ---------------------------------------------------------------------------

_SEVERITY_ORDER = ("blocker", "high", "medium", "low", "nit")
_SEVERITY_LABEL = {
    "blocker": "Blocker",
    "high":    "High",
    "medium":  "Medium",
    "low":     "Low",
    "nit":     "Nit",
}

# Severities for which the preconditions table is mandatory.
_PRECONDITIONS_REQUIRED_FOR = ("blocker", "high", "medium")

# Fixed likelihood vocabulary for the preconditions table. Kept small so
# ratings are comparable across findings and across reports.
LIKELIHOODS = ("very-low", "low", "low-to-medium", "medium", "high")
_LIKELIHOOD_LABEL = {
    "very-low":      "Very low",
    "low":           "Low",
    "low-to-medium": "Low to medium",
    "medium":        "Medium",
    "high":          "High",
}

_REPORT_CSS = """
/* Design tokens. Every size, colour and gap below comes from here.
   Type: four sizes (xs labels and chips, sm secondary text and code,
   md body, lg finding titles) plus two heading sizes. Text: three
   greys at fixed contrast on the card surface. Colour carries meaning
   only: severity (the only filled chips), links, the impact callout,
   expected/actual. */
:root {
    color-scheme: dark;
    --font-sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    --font-mono: ui-monospace, "SF Mono", Menlo, Consolas, monospace;
    --fs-xs: 0.75rem;
    --fs-sm: 0.875rem;
    --fs-md: 1rem;
    --fs-lg: 1.125rem;
    --fs-h2: 1.375rem;
    --fs-h1: 1.75rem;
    --mono-scale: 0.9em;    /* monospace runs large; match the sans x-height */

    --bg: #16191d;
    --surface: #1d2126;
    --inset: #14171a;       /* code, traces, diagrams, table heads */
    --border: #333a42;
    --text: #e6e9ee;
    --text-2: #b4bdc7;      /* labels, table heads, notes, meta */
    --text-3: #7d8792;      /* line numbers only */
    --link: #6cb6ff;
    --impact: #1abc9c;
    --expected: #2e7d32;
    --actual: #c0392b;
    --sev-blocker: #e74c3c;
    --sev-high: #e67e22;
    --sev-medium: #f1c40f;
    --sev-low: #3498db;
    --sev-nit: #95a5a6;
    --lk-very-low: #4caf50;      /* likelihood ramp, green to red */
    --lk-low: #9ccc65;
    --lk-low-to-medium: #d4e157;
    --lk-medium: #ffb300;
    --lk-high: #f4511e;
    --seq-harm: #e74c3c;    /* sequence diagrams: the harmful message */
    --note-bg: #2a2d23;     /* sequence diagrams: note boxes */
    --note-border: #6b6b3a;
    --note-text: #e6e3c4;

    --gap-1: 0.25rem;
    --gap-2: 0.5rem;
    --gap-3: 0.75rem;
    --gap-4: 1rem;
    --gap-5: 1.5rem;
    --radius: 4px;
}

body {
    font-family: var(--font-sans);
    font-size: var(--fs-md);
    line-height: 1.55;
    max-width: 80rem;
    margin: var(--gap-5) auto;
    padding: 0 var(--gap-5);
    color: var(--text);
    background: var(--bg);
}
h1 { font-size: var(--fs-h1); margin: 0 0 var(--gap-1); line-height: 1.25; }
h2 {
    font-size: var(--fs-h2);
    margin: 2.5rem 0 var(--gap-4);
    padding-bottom: var(--gap-1);
    border-bottom: 1px solid var(--border);
    line-height: 1.3;
}
code, .mono { font-family: var(--font-mono); font-size: var(--mono-scale); }
a { color: var(--link); text-decoration: none; }
a:hover { text-decoration: underline; }
p { margin: 0 0 var(--gap-2); }
p:last-child { margin-bottom: 0; }

/* The one label style: section names, row labels, fold summaries. */
.section-label, details > summary, .impact-label {
    font-size: var(--fs-xs);
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: var(--text-2);
}

/* Chips: one shape. Severity is filled; everything else is outlined. */
.badge, .lbl {
    display: inline-block;
    padding: 0.1rem 0.45rem;
    border-radius: var(--radius);
    font-family: var(--font-sans);
    font-size: var(--fs-xs);
    font-weight: 700;
    letter-spacing: 0.04em;
    line-height: 1.4;
    white-space: nowrap;
    text-transform: uppercase;
}
.badge { border: 1px solid var(--border); color: var(--text-2); }
.badge.rule, .badge.thread { text-transform: none; letter-spacing: 0; font-weight: 600; }
a.badge.thread { color: var(--link); }
a.badge.thread:hover { text-decoration: none; border-color: var(--link); }
.badge.blocker { background: var(--sev-blocker); border-color: var(--sev-blocker); color: #fff; }
.badge.high    { background: var(--sev-high);    border-color: var(--sev-high);    color: #1a1a1a; }
.badge.medium  { background: var(--sev-medium);  border-color: var(--sev-medium);  color: #1a1a1a; }
.badge.low     { background: var(--sev-low);     border-color: var(--sev-low);     color: #fff; }
.badge.nit     { background: var(--sev-nit);     border-color: var(--sev-nit);     color: #1a1a1a; }
.lbl.exp { background: var(--expected); color: #fff; }
.lbl.act { background: var(--actual); color: #fff; }

/* Likelihood: a five-step meter coloured by level, plus its word. */
.lk {
    display: inline-flex;
    align-items: center;
    gap: var(--gap-2);
    font-size: var(--fs-sm);
    font-weight: 600;
    color: var(--text);
    white-space: nowrap;
}
.meter { display: inline-flex; gap: 2px; }
.meter i { width: 0.4rem; height: 0.75rem; border-radius: 1px; background: var(--border); }
.meter i.on { background: var(--lk); }
.lk.very-low      { --lk: var(--lk-very-low); }
.lk.low           { --lk: var(--lk-low); }
.lk.low-to-medium { --lk: var(--lk-low-to-medium); }
.lk.medium        { --lk: var(--lk-medium); }
.lk.high          { --lk: var(--lk-high); }
.row.likelihood .lk { margin-right: var(--gap-3); }

button.copy {
    background: none;
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 0 var(--gap-2);
    font-family: var(--font-sans);
    font-size: var(--fs-xs);
    color: var(--text-2);
    cursor: pointer;
}
button.copy:hover { color: var(--text); background: var(--inset); }
/* Text that copies itself on click (finding IDs). */
button.copyable {
    background: none;
    border: none;
    padding: 0;
    color: inherit;
    font: inherit;
    cursor: copy;
}
button.copyable:hover { text-decoration: underline dotted; }

.meta { margin: 0 0 var(--gap-2); font-size: var(--fs-sm); color: var(--text-2); }
.meta b { color: var(--text); font-weight: 600; }
.meta .sep { margin: 0 var(--gap-2); color: var(--text-3); }

/* Tables: findings, preconditions, criteria share one look. */
table.index, .preconditions table, table.criteria {
    width: 100%;
    border-collapse: collapse;
    font-size: var(--fs-sm);
    border: 1px solid var(--border);
}
.index th, .index td, .preconditions th, .preconditions td, .criteria th, .criteria td {
    padding: var(--gap-2) var(--gap-3);
    border-bottom: 1px solid var(--border);
    text-align: left;
    vertical-align: top;
}
.index th, .preconditions th, .criteria thead th {
    font-size: var(--fs-xs);
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: var(--text-2);
    background: var(--inset);
}
table.index { margin-bottom: var(--gap-5); }
.index td { vertical-align: baseline; }
.index td.nw { white-space: nowrap; }

/* Criterion preview: the criterion's definition and how the finding
   violates it, on hover or focus. */
.crit-ref { position: relative; }
.crit-pop {
    display: none;
    position: absolute;
    top: 100%;
    left: 0;
    z-index: 10;
    width: max-content;
    max-width: 28rem;
    margin-top: var(--gap-1);
    padding: var(--gap-2) var(--gap-3);
    white-space: normal;
    color: var(--text);
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.4);
}
.crit-ref:hover .crit-pop, .crit-ref:focus-within .crit-pop { display: block; }
.crit-pop > span { display: block; }
.crit-how {
    margin-top: var(--gap-2);
    padding-top: var(--gap-2);
    border-top: 1px solid var(--border);
    color: var(--text-2);
}

/* Finding card. */
.finding {
    background: var(--surface);
    border: 1px solid var(--border);
    border-left: 4px solid var(--sev-nit);
    border-radius: var(--radius);
    padding: var(--gap-4) var(--gap-5);
    margin-bottom: var(--gap-5);
}
.finding.blocker { border-left-color: var(--sev-blocker); }
.finding.high    { border-left-color: var(--sev-high); }
.finding.medium  { border-left-color: var(--sev-medium); }
.finding.low     { border-left-color: var(--sev-low); }
.finding.nit     { border-left-color: var(--sev-nit); }

.finding-head {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--gap-2);
    margin-bottom: var(--gap-2);
    font-size: var(--fs-sm);
}
.finding-head .finding-id { font-family: var(--font-mono); font-weight: 600; color: var(--text); }
.location { font-family: var(--font-mono); color: var(--text-2); }
.location a { color: inherit; }
.summary { font-size: var(--fs-lg); font-weight: 700; line-height: 1.35; margin: 0 0 var(--gap-3); }

.impact {
    margin: 0 0 var(--gap-3);
    padding: var(--gap-3) var(--gap-4);
    border-left: 3px solid var(--impact);
    border-radius: 0 var(--radius) var(--radius) 0;
    background: rgba(26, 188, 156, 0.08);
}
.impact > .impact-label { display: block; margin-bottom: var(--gap-1); color: var(--impact); }

/* Labelled rows: suggested fix, violates, likelihood. */
.row {
    display: grid;
    grid-template-columns: 7rem 1fr;
    gap: 0 var(--gap-3);
    padding: var(--gap-2) 0;
    border-top: 1px solid var(--border);
    align-items: baseline;
}
.row > .section-label { margin: 0; }
.violates ul { list-style: none; margin: 0; padding: 0; }
.violates li + li { margin-top: var(--gap-1); }

.section { margin-top: var(--gap-3); }
.section > .section-label { margin-bottom: var(--gap-1); }

/* Folds: preconditions, details, code. */
details { border-top: 1px solid var(--border); padding-top: var(--gap-2); margin-top: var(--gap-2); }
details > summary { cursor: pointer; padding: var(--gap-1) 0; }
details > summary:hover { color: var(--text); }
details > summary::marker { color: var(--text-2); }
details[open] > summary { margin-bottom: var(--gap-2); }
details > .section:first-of-type { margin-top: 0; }

.snip + .snip { margin-top: var(--gap-3); }
.snip-cap { font-family: var(--font-mono); font-size: var(--fs-sm); color: var(--text-2); margin-bottom: var(--gap-1); }
.snip-cap a { color: inherit; }
.snip-ref { font-size: var(--fs-sm); color: var(--text-2); }

/* Scenario repro: numbered prose steps. */
.trace {
    background: var(--inset);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: var(--gap-3) var(--gap-4);
}
.trace ol { margin: 0 0 0 var(--gap-5); padding: 0; }
.trace ol ol { margin-top: var(--gap-1); list-style: lower-alpha; }
.trace li { margin: var(--gap-1) 0; }
.trace li::marker { color: var(--text-2); font-weight: 600; }
.trace .note { color: var(--text-2); margin-left: var(--gap-2); }
.trace-pre { margin: 0 0 var(--gap-2); font-size: var(--fs-sm); color: var(--text-2); }
.trace-outcome {
    margin-top: var(--gap-3);
    padding-top: var(--gap-3);
    border-top: 1px solid var(--border);
    display: grid;
    grid-template-columns: max-content 1fr;
    gap: var(--gap-2) var(--gap-3);
    align-items: baseline;
}

/* Sequence diagram (inline SVG). */
.seq {
    background: var(--inset);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    overflow-x: auto;
    padding: var(--gap-1);
}
/* Intrinsic size: a wide diagram scrolls inside its box rather than
   shrinking its text below readability. */
.seq svg { display: block; }
.seq-caption { margin: var(--gap-1) var(--gap-2); font-size: var(--fs-sm); color: var(--text-2); }

.preconditions td:nth-child(2) { white-space: nowrap; }

/* Acceptance criteria: one table, a header row per group. */
table.criteria { table-layout: fixed; margin-bottom: var(--gap-5); background: var(--surface); }
.criteria col.c-id  { width: 3.5rem; }
.criteria col.c-crit { width: 42%; }
.criteria col.c-vby { width: 16rem; }
.criteria tr.group th {
    font-size: var(--fs-sm);
    font-weight: 700;
    color: var(--text);
    background: var(--bg);
}
/* One finding ID per line; break inside one only if it cannot fit. */
.criteria td.vby a { display: block; overflow-wrap: anywhere; }
.criteria td.none { color: var(--text-2); }

.hl {
    font-size: var(--fs-sm);
    overflow-x: auto;
    background: var(--inset);
    border: 1px solid var(--border);
    border-radius: var(--radius);
}
.hl pre { font-family: var(--font-mono); font-size: var(--mono-scale); margin: 0; padding: var(--gap-2) var(--gap-3); line-height: 1.5; }
.hl table { border-spacing: 0; width: 100%; }
.hl td { padding: 0; vertical-align: top; }
.hl .linenos {
    color: var(--text-3);
    text-align: right;
    user-select: none;
    border-right: 1px solid var(--border);
    background: var(--surface);
}

/* Contents: a sticky sidebar on wide screens, a block on top otherwise. */
html { scroll-padding-top: var(--gap-4); }
.summary-line { margin: 0 0 var(--gap-5); color: var(--text); font-weight: 600; }
.summary-line .sep { margin: 0 var(--gap-2); color: var(--text-3); font-weight: 400; }
.toc {
    font-size: var(--fs-sm);
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: var(--gap-3) var(--gap-4);
    margin: 0 0 var(--gap-5);
}
.toc > .section-label { margin-bottom: var(--gap-2); }
.toc ol { list-style: none; margin: 0; padding: 0; }
.toc > ol > li + li { margin-top: var(--gap-3); }
.toc > ol > li > a { color: var(--text); font-weight: 600; }
.toc ol ol { margin: var(--gap-1) 0 0 0; }
.toc ol ol li { margin: var(--gap-1) 0; line-height: 1.35; }
.toc ol ol a { color: var(--text-2); display: flex; gap: var(--gap-2); align-items: baseline; }
.toc ol ol a:hover { color: var(--text); }
.toc ol ol a.group { color: var(--text); }
.toc ol ol ol { margin: 0 0 var(--gap-2) var(--gap-4); }
.toc .count { color: var(--text-2); font-weight: 400; }
.dot {
    flex: none;
    width: 0.5rem;
    height: 0.5rem;
    border-radius: 50%;
    background: var(--sev-nit);
    transform: translateY(-0.05rem);
}
.dot.blocker { background: var(--sev-blocker); }
.dot.high    { background: var(--sev-high); }
.dot.medium  { background: var(--sev-medium); }
.dot.low     { background: var(--sev-low); }
.dot.nit     { background: var(--sev-nit); }
@media (min-width: 75rem) {
    body { max-width: 100rem; }
    .layout {
        display: grid;
        grid-template-columns: 16rem minmax(0, 1fr);
        gap: var(--gap-5);
        align-items: start;
    }
    .toc {
        position: sticky;
        top: var(--gap-5);
        max-height: calc(100vh - 3rem);
        overflow-y: auto;
        margin: 0;
    }
}
"""

_REPORT_JS = """
function copy(value, btn) {
    navigator.clipboard.writeText(value).then(function () {
        var orig = btn.textContent;
        btn.textContent = 'Copied';
        setTimeout(function () { btn.textContent = orig; }, 1000);
    });
}
"""

# Severities whose "Details" section starts folded.
_COMPACT_SEVERITIES = ("low", "nit")

_LOCATION_RE = re.compile(r"^([^\s:]+):(\d+)(?:-(\d+))?$")


def _copy_attr(value: str) -> str:
    js_arg = json.dumps(value)  # JSON-encode for safe embedding as JS literal
    return html.escape(f"copy({js_arg}, this)", quote=True)


def _copy_btn(value: str) -> str:
    """A small Copy button that writes `value` to the clipboard."""
    return f'<button class="copy" type="button" onclick="{_copy_attr(value)}">Copy</button>'


def _copyable(value: str, cls: str) -> str:
    """`value` as text that copies itself on click."""
    return (f'<button class="copyable {cls}" type="button" title="Copy" '
            f'onclick="{_copy_attr(value)}">{html.escape(value)}</button>')


def _repo_url(meta: dict):
    """The repository URL from a PR URL, or None if it is not one."""
    m = re.match(r"^(https?://[^/]+/[^/]+/[^/]+)/pull/\d+", str(meta.get("url", "")))
    return m.group(1) if m else None


def _blob_url(ctx, path, start, end=None):
    """Link to path's lines at the head commit, or None without a repo URL."""
    if not ctx["repo"]:
        return None
    frag = f"#L{start}" + (f"-L{end}" if end and end != start else "")
    return f'{ctx["repo"]}/blob/{ctx["head"]}/{path}{frag}'


def _location_html(location: str, ctx) -> str:
    text = html.escape(location)
    m = _LOCATION_RE.match(location)
    url = _blob_url(ctx, m.group(1), m.group(2), m.group(3)) if m else None
    if url:
        text = f'<a href="{html.escape(url, quote=True)}" title="Open at head commit">{text}</a>'
    return f'<span class="location">{text}</span>'


# A file:line or file:start-end reference in text: a relative path with at
# least one directory and an extension, not part of a URL or longer path.
_REF_RE = re.compile(
    r"(?<![\w/.:-])((?:[\w.-]+/)+[\w.-]+\.[A-Za-z0-9]+):(\d+)(?:[-–](\d+))?(?![\w-])")
# Elements whose text is never linked: links, listings, diagrams, controls.
_NO_LINK_TAGS = ("a", "pre", "svg", "button", "script", "style", "title")


def _link_refs(doc: str, ctx) -> str:
    """Link file:line references in text to the file at the head commit.

    Only paths that exist relative to the working directory (the
    worktree root) are linked, so hostnames with ports and similar
    shapes stay plain text."""
    if not ctx["repo"]:
        return doc

    def link(m):
        path, start, end = m.group(1), m.group(2), m.group(3)
        if not os.path.isfile(path):
            return m.group(0)
        url = html.escape(_blob_url(ctx, path, start, end), quote=True)
        return f'<a class="ref" href="{url}" title="Open at head commit">{m.group(0)}</a>'

    out = []
    skip = []  # stack of open no-link elements
    for part in re.split(r"(<[^>]*>)", doc):
        if part.startswith("<"):
            tag = re.match(r"</?\s*([a-zA-Z0-9]+)", part)
            name = tag.group(1).lower() if tag else ""
            if name in _NO_LINK_TAGS and not part.endswith("/>"):
                if part.startswith("</"):
                    if skip and skip[-1] == name:
                        skip.pop()
                else:
                    skip.append(name)
            out.append(part)
        elif skip:
            out.append(part)
        else:
            out.append(_REF_RE.sub(link, part))
    return "".join(out)


def _render_meta(meta: dict) -> str:
    pr = meta["pr"]
    url = meta["url"]
    head = str(meta["head_commit"])
    parts = [
        f'<b>{html.escape(str(meta["reviewer"]))}</b>',
        html.escape(str(meta["generated"])),
        f'<a href="{html.escape(url, quote=True)}">PR #{pr}</a>',
        f'head <span class="mono" title="{html.escape(head, quote=True)}">'
        f'{html.escape(head[:12])}</span> {_copy_btn(head)}',
        f'base <span class="mono">{html.escape(str(meta["base_branch"]))}</span>',
    ]
    return '<p class="meta">' + '<span class="sep">·</span>'.join(parts) + '</p>'


def _likelihood_badge(value, fid) -> str:
    key = str(value).lower()
    if key not in _LIKELIHOOD_LABEL:
        raise ValueError(
            f"unknown likelihood {value!r} in finding {fid!r}; "
            f"expected one of {', '.join(LIKELIHOODS)}")
    level = LIKELIHOODS.index(key) + 1
    meter = "".join('<i class="on"></i>' if i < level else "<i></i>"
                    for i in range(len(LIKELIHOODS)))
    return (f'<span class="lk {key}"><span class="meter" aria-hidden="true">{meter}</span>'
            f'{_LIKELIHOOD_LABEL[key]}</span>')


def _render_preconditions(p, fid) -> str:
    """The likelihood row and the folded preconditions table.

    p: {"rows": [(precondition_html, likelihood, rationale_html), ...],
        "overall": (likelihood, rationale_html)}
    """
    rows = p.get("rows") or []
    if not rows:
        raise ValueError(f"preconditions.rows is empty in finding {fid!r}")
    body = []
    for row in rows:
        if len(row) != 3:
            raise ValueError(
                f"preconditions row must be (precondition, likelihood, rationale) "
                f"in finding {fid!r}: {row!r}")
        precondition, lk, rationale = row
        body.append(f"<tr><td>{precondition}</td><td>{_likelihood_badge(lk, fid)}</td>"
                    f"<td>{rationale}</td></tr>")
    overall = p.get("overall")
    if not overall or len(overall) != 2:
        raise ValueError(
            f"preconditions.overall must be (likelihood, rationale) in finding {fid!r}")
    lk, rationale = overall
    return (
        f'<div class="row likelihood"><div class="section-label">Likelihood</div>'
        f'<div>{_likelihood_badge(lk, fid)} {rationale}</div></div>'
        f'<details class="preconditions"><summary>Preconditions ({len(rows)})</summary>'
        '<table><thead><tr><th>Precondition</th><th>Likelihood</th><th>Why</th>'
        f'</tr></thead><tbody>{"".join(body)}</tbody></table></details>'
    )


def _index_criteria(criteria) -> dict:
    """Validate the criteria groups; return {id: criterion}."""
    if not criteria:
        raise ValueError("criteria is empty; every report carries acceptance criteria")
    index = {}
    for group in criteria:
        if len(group) != 2:
            raise ValueError(f"criteria group must be (name, [criterion, ...]); got {group!r}")
        name, items = group
        if not items:
            raise ValueError(f"criteria group {name!r} is empty")
        for c in items:
            for key in ("id", "title", "statement", "verify"):
                if not str(c.get(key) or "").strip():
                    raise ValueError(f"criterion in group {name!r} has no {key}: {c!r}")
            if c["id"] in index:
                raise ValueError(f"duplicate criterion id {c['id']!r}")
            index[c["id"]] = c
    return index


def _check_violates(f, criteria) -> None:
    fid = f.get("id")
    violates = f.get("violates")
    if not violates:
        raise ValueError(
            f"finding {fid!r} violates no acceptance criterion; the criteria "
            f"list is missing the one it violates")
    for entry in violates:
        if len(entry) != 2:
            raise ValueError(f"violates entry must be (criterion_id, how) in finding {fid!r}: {entry!r}")
        if entry[0] not in criteria:
            raise ValueError(f"finding {fid!r} violates unknown criterion {entry[0]!r}")


def _criterion_link(cid) -> str:
    return (f'<a class="mono" href="#{html.escape("crit-" + cid, quote=True)}">'
            f'{html.escape(cid)}</a>')


def _render_violates(f, criteria) -> str:
    """The finding's "Violates" row, linking each criterion by anchor."""
    items = []
    for cid, how in f["violates"]:
        anchor = html.escape(f"crit-{cid}", quote=True)
        items.append(f'<li><a href="#{anchor}"><b class="mono">{html.escape(cid)}</b> '
                     f'{criteria[cid]["title"]}</a>: {how}</li>')
    return (f'<div class="row violates"><div class="section-label">Violates</div>'
            f'<ul>{"".join(items)}</ul></div>')


def _render_snippets(f, ctx) -> str:
    """The folded code section. A snippet already shown in an earlier
    finding renders as a link back to it."""
    snippets = f.get("snippets") or []
    if not snippets:
        return ""
    fid = f["id"]
    blocks = []
    for s in snippets:
        src = isinstance(s, Snippet)
        label = html.escape(f"{s.path}:{s.start}-{s.end}") if src else ""
        first = ctx["seen"].get(str(s))
        if first and first != fid:
            ref = f'<a href="#{html.escape(first, quote=True)}">{html.escape(first)}</a>'
            what = f'<span class="mono">{label}</span>' if src else "Same snippet"
            blocks.append(f'<div class="snip snip-ref">{what}: shown in {ref}</div>')
            continue
        ctx["seen"].setdefault(str(s), fid)
        cap = ""
        if src:
            url = _blob_url(ctx, s.path, s.start, s.end)
            if url:
                label = (f'<a href="{html.escape(url, quote=True)}" '
                         f'title="Open at head commit">{label}</a>')
            cap = f'<div class="snip-cap">{label}</div>'
        blocks.append(f'<div class="snip">{cap}{s}</div>')
    return (f'<details class="code"><summary>Code ({len(snippets)})</summary>'
            f'{"".join(blocks)}</details>')


def _render_criteria(criteria, findings, priorities) -> str:
    """The acceptance-criteria section: one table with a header row per
    group, each criterion linking back to the findings that violate it."""
    violated_by: dict = {}
    for f in findings:
        for cid, _ in f["violates"]:
            violated_by.setdefault(cid, []).append(f["id"])
    rows = []
    for gi, (name, items) in enumerate(criteria, 1):
        rows.append(f'<tr class="group" id="group-{gi}"><th colspan="4">{gi}. {html.escape(name)}</th></tr>')
        for c in items:
            ids = violated_by.get(c["id"], [])
            if ids:
                cell = '<td class="vby">' + "".join(
                    f'<a class="mono" href="#{html.escape(i, quote=True)}">{html.escape(i)}</a>'
                    for i in ids) + '</td>'
            else:
                cell = '<td class="none">—</td>'
            rows.append(
                f'<tr id="{html.escape("crit-" + c["id"], quote=True)}">'
                f'<td class="cid mono">{html.escape(c["id"])}</td>'
                f'<td><b>{c["title"]}.</b> {c["statement"]}</td>'
                f'<td>{c["verify"]}</td>{cell}</tr>')
    return (
        '<h2 id="acceptance-criteria">Acceptance criteria</h2>'
        '<table class="criteria"><colgroup><col class="c-id"><col class="c-crit">'
        '<col class="c-ver"><col class="c-vby"></colgroup><thead><tr>'
        '<th>#</th><th>Criterion</th><th>How to verify</th><th>Violated by</th>'
        f'</tr></thead><tbody>{"".join(rows)}</tbody></table>'
        '<h2 id="testing-priorities">Testing priorities</h2>'
        f'<div class="prose">{priorities}</div>'
    )


def _criterion_preview(cid, how, criteria) -> str:
    """A criterion link that shows, on hover or focus, the criterion's
    definition and how the finding violates it."""
    c = criteria[cid]
    return (f'<span class="crit-ref">{_criterion_link(cid)}'
            f'<span class="crit-pop" role="tooltip">'
            f'<span class="crit-def"><b class="mono">{html.escape(cid)}</b> '
            f'<b>{c["title"]}.</b> {c["statement"]}</span>'
            f'<span class="crit-how">{how}</span></span></span>')


def _render_index(findings, criteria) -> str:
    """The findings table: severity, ID, violates, summary."""
    rows = []
    for f in findings:
        sev = f["severity"].lower()
        fid = html.escape(f["id"], quote=True)
        violates = ", ".join(_criterion_preview(cid, how, criteria) for cid, how in f["violates"])
        rows.append(
            f'<tr><td class="nw"><span class="badge {sev}">{_SEVERITY_LABEL[sev]}</span></td>'
            f'<td class="nw"><a class="mono" href="#{fid}">{html.escape(f["id"])}</a></td>'
            f'<td class="nw">{violates}</td>'
            f'<td>{f.get("summary") or ""}</td></tr>')
    return ('<table class="index"><thead><tr><th>Severity</th><th>ID</th>'
            f'<th>Violates</th><th>Summary</th></tr></thead><tbody>{"".join(rows)}</tbody></table>')


def _plural(n, word) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _summary_line(findings, criteria) -> str:
    """One line naming what the report holds, e.g. "3 findings: 1 high,
    2 medium · 9 acceptance criteria in 4 groups"."""
    if findings:
        counts = [(s, sum(f["severity"].lower() == s for f in findings)) for s in _SEVERITY_ORDER]
        by_sev = ", ".join(f"{n} {_SEVERITY_LABEL[s].lower()}" for s, n in counts if n)
        head = f"{_plural(len(findings), 'finding')}: {by_sev}"
    else:
        head = "No findings"
    n_crit = sum(len(items) for _, items in criteria)
    crit = "acceptance criterion" if n_crit == 1 else "acceptance criteria"
    return (f'<p class="summary-line">{head}<span class="sep">·</span>'
            f'{n_crit} {crit} in {_plural(len(criteria), "group")}</p>')


class _ListItemCounter(HTMLParser):
    """Counts the items of the outermost lists in an HTML fragment."""

    def __init__(self):
        super().__init__()
        self.depth = 0
        self.items = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("ol", "ul"):
            self.depth += 1
        elif tag == "li" and self.depth == 1:
            self.items += 1

    def handle_endtag(self, tag):
        if tag in ("ol", "ul"):
            self.depth -= 1


def _count_list_items(fragment) -> int:
    counter = _ListItemCounter()
    counter.feed(str(fragment))
    counter.close()
    return counter.items


def _toc_count(n) -> str:
    return f' <span class="count">({n})</span>' if n else ""


def _render_toc(findings, criteria, priorities) -> str:
    """The contents list: findings, numbered criteria groups with their
    criteria, testing priorities. Counts are in parentheses."""
    items = "".join(
        f'<li><a href="#{html.escape(f["id"], quote=True)}">'
        f'<span class="dot {f["severity"].lower()}" title="{_SEVERITY_LABEL[f["severity"].lower()]}"></span>'
        f'{f.get("summary") or html.escape(f["id"])}</a></li>'
        for f in findings)
    groups = []
    for gi, (name, crits) in enumerate(criteria, 1):
        crit_items = "".join(
            f'<li><a href="#{html.escape("crit-" + c["id"], quote=True)}">'
            f'<span class="mono">{html.escape(c["id"])}</span>{c["title"]}</a></li>'
            for c in crits)
        groups.append(f'<li><a class="group" href="#group-{gi}">{gi}. {html.escape(name)}</a>'
                      f'<ol>{crit_items}</ol></li>')
    finding_list = f"<ol>{items}</ol>" if items else ""
    return (
        '<nav class="toc" aria-label="Contents"><div class="section-label">Contents</div><ol>'
        f'<li><a href="#findings">Findings</a>{_toc_count(len(findings))}{finding_list}</li>'
        f'<li><a href="#acceptance-criteria">Acceptance criteria</a>'
        f'{_toc_count(sum(len(i) for _, i in criteria))}<ol>{"".join(groups)}</ol></li>'
        f'<li><a href="#testing-priorities">Testing priorities</a>'
        f'{_toc_count(_count_list_items(priorities))}</li>'
        '</ol></nav>'
    )


def _check_finding(f: dict, criteria: dict) -> None:
    fid = f.get("id")
    sev = f["severity"].lower()
    if sev not in _SEVERITY_LABEL:
        raise ValueError(f"unknown severity {sev!r} in finding {fid!r}")
    impact = f.get("impact")
    if not impact or not str(impact).strip():
        raise ValueError(
            f"finding {fid!r} has no impact; every finding must say what the "
            f"affected person sees and can(not) do")
    if f.get("preconditions") is None and sev in _PRECONDITIONS_REQUIRED_FOR:
        raise ValueError(
            f"finding {fid!r} ({sev}) has no preconditions table; it is mandatory "
            f"for severities {', '.join(_PRECONDITIONS_REQUIRED_FOR)}")
    _check_violates(f, criteria)
    for ref in f.get("references") or ():
        if (not isinstance(ref, (tuple, list)) or len(ref) != 2
                or not str(ref[0]).strip() or not str(ref[1]).strip()):
            raise ValueError(
                f"finding {fid!r} has a malformed reference {ref!r}; "
                f"each is a (title, url) pair")


def _render_references(refs) -> str:
    if not refs:
        return ""
    items = "".join(
        f'<li><a href="{html.escape(str(url), quote=True)}">{html.escape(str(title))}</a></li>'
        for title, url in refs)
    return (f'<div class="section"><div class="section-label">References</div>'
            f'<div class="prose"><ul>{items}</ul></div></div>')


def _render_finding(f: dict, ctx: dict) -> str:
    """One finding card: what and what to do first, evidence folded below."""
    fid = f["id"]
    sev = f["severity"].lower()

    badges = [f'<span class="badge {sev}">{_SEVERITY_LABEL[sev]}</span>']
    if f.get("rule"):
        badges.append(f'<span class="badge rule" title="Rule">{html.escape(str(f["rule"]))}</span>')
    if f.get("thread"):
        badges.append(f'<a class="badge thread" href="{html.escape(f["thread"], quote=True)}">'
                      f'Open thread</a>')

    head = (
        f'<div class="finding-head">'
        f'{_copyable(fid, "finding-id mono")}'
        f'{"".join(badges)}'
        f'{_location_html(f["location"], ctx)}'
        f'{_copy_btn(f["location"])}'
        f'</div>'
    )
    summary_html = f'<div class="summary">{f["summary"]}</div>' if f.get("summary") else ""
    impact_html = (f'<div class="impact"><span class="impact-label">Impact</span>'
                   f'{f["impact"]}</div>')
    fix_html = (f'<div class="row fix"><div class="section-label">Suggested fix</div>'
                f'<div class="prose">{f["fix"]}</div></div>')
    violates_html = _render_violates(f, ctx["criteria"])
    pre = f.get("preconditions")
    pre_html = _render_preconditions(pre, fid) if pre is not None else ""

    repro_html = ""
    if f.get("repro"):
        repro_html = (f'<div class="section"><div class="section-label">Steps to reproduce</div>'
                      f'{f["repro"]}</div>')
    is_open = "" if sev in _COMPACT_SEVERITIES else " open"
    details_html = (f'<details class="details"{is_open}><summary>Details</summary>'
                    f'<div class="section"><div class="section-label">Root cause</div>'
                    f'<div class="prose">{f["cause"]}</div></div>'
                    f'{repro_html}{_render_references(f.get("references"))}</details>')

    return (
        f'<div class="finding {sev}" id="{html.escape(fid, quote=True)}">'
        f'{head}{summary_html}{impact_html}{fix_html}{violates_html}{pre_html}'
        f'{details_html}{_render_snippets(f, ctx)}'
        f'</div>'
    )


def render_report(meta: dict, findings: list, criteria: list, priorities: str) -> str:
    """Render the full self-contained HTML report.

    meta: dict with reviewer, generated, pr, url, head_commit, base_branch
          (see the module docstring for the shape).
    findings: ordered list of finding dicts (see module docstring).
              Ordered by severity in the document; input order is
              preserved inside each severity.
    criteria: acceptance criteria, [(group, [criterion, ...]), ...];
              each criterion is a dict with id, title, statement and
              verify. Every finding's `violates` names at least one.
    priorities: HTML naming the testing efforts that carry most of the
                weight.
    """
    index = _index_criteria(criteria)
    if not str(priorities or "").strip():
        raise ValueError("priorities is empty; name the testing efforts that carry most of the weight")
    for f in findings:
        _check_finding(f, index)

    ordered = sorted(findings, key=lambda f: _SEVERITY_ORDER.index(f["severity"].lower()))
    ctx = {"criteria": index, "repo": _repo_url(meta), "head": meta["head_commit"], "seen": {}}
    if ordered:
        cards = "\n".join(_render_finding(f, ctx) for f in ordered)
        body = f'<h2 id="findings">Findings</h2>{_render_index(ordered, index)}\n{cards}'
    else:
        body = '<h2 id="findings">Findings</h2><p><em>No findings.</em></p>'
    criteria_html = _render_criteria(criteria, findings, priorities)
    body = _link_refs(body, ctx)
    criteria_html = _link_refs(criteria_html, ctx)

    pr = meta["pr"]
    return (
        "<!DOCTYPE html>\n"
        f'<html lang="en"><head><meta charset="utf-8">'
        f'<title>PR #{pr} review</title>'
        f'<style>{_REPORT_CSS}\n{style_css()}</style>'
        f'<script>{_REPORT_JS}</script>'
        f'</head><body><div class="layout">'
        f'{_render_toc(ordered, criteria, priorities)}'
        f'<main>'
        f'<h1>PR #{pr} review</h1>'
        f'{_render_meta(meta)}'
        f'{_summary_line(ordered, criteria)}'
        f'{body}'
        f'{criteria_html}'
        f'</main></div></body></html>'
    )
