# prco

Checks out a GitHub PR into its own worktree with the diff, description,
review comments and a review prompt. Hand the prompt to an AI agent; it
writes an HTML review report.

![prco checking out a PR](demo/demo.gif)

## Quick start

Needs Python 3.11+, an authenticated [`gh`](https://cli.github.com/), a
local clone of each repo you review, and the [review skills](#skills)
installed for your agent.

    make install            # symlink prco.py as ~/.local/bin/prco (BINDIR=...)
    prco --edit-config      # list your repos
    prco <PR>               # then run the printed `cd ... && claude ...` line

`make help` lists the other targets; `demo/record.sh` re-records the GIF.

## Skills

The review prompt invokes four skills, vendored in `skills/`:
`software-risk-assessment`, `tracing-invariants`, `argument-decomposition`
and `refining-technical-prose`.
prco does not install them. This repo is also a Claude Code plugin
marketplace; in Claude Code run:

    /plugin install prco --marketplace Tener/prco

For other agents, put the four directories wherever the agent loads skills
from. Without them the agent stops before reviewing and points here.

## Usage

    prco <PR_NUMBER>        # PR in the default (first) repo
    prco <GITHUB_PR_URL>    # PR in the matching configured repo
    prco <GITHUB_STACK_URL> # every PR in the stack, one worktree each
    prco -u, --update <PR>  # refresh an existing checkout (git reset --keep)
    prco -s, --suffix <PR>  # new <repo>-pr-<N>-<timestamp> next to an existing one
    prco -b, --branch <PR>  # local branch instead of a detached HEAD (pr-<N> for forks)
    prco -l, --launch AGENT <PR>  # then run the review, e.g. -l "prism codex"
    prco -l AGENT <PR> -- ARGS    # ...passing ARGS to it, e.g. -l codex -- -m gpt-6
    prco -e, --edit-config  # open the config file

The worktree is `<clone-parent>/<repo>-pr-<N>/`. prco also suggests `codex`
when installed, and `prism` variants when its router is up.
`./WORKTREE_REMOVE.sh` in the worktree tears it down.

For a stack, the other flags apply to each PR, and every worktree is checked
before any is created. `--launch` opens one tmux window per PR, named
`pr-<N>`. Inside tmux the windows go into the current session. Outside tmux
they go into a new session, `prco-stack-<N>`, which prco then attaches.
For a PR in a stack, prco prints the stack URL.

## Configuration

`${XDG_CONFIG_HOME:-~/.config}/prco/config.toml`; the first repo is the
default.

    [[repo]]
    clone    = "~/code/teleport"
    url      = "https://github.com/gravitational/teleport"
    setup    = "rm -f AGENTS.md"        # optional, run after checkout
    teardown = "git restore AGENTS.md"  # optional, run before removal

## Files in the worktree

| File                          | Contents                                     |
| ----------------------------- | -------------------------------------------- |
| `PR_INFO.txt`                 | Title, author, URL, branches, labels.        |
| `PR_DESCRIPTION.md`           | The author's PR description.                 |
| `PR_<N>.diff`                 | Full diff.                                   |
| `PR_COMMENTS.json`            | Reviews, inline and issue comments.          |
| `PR_REVIEW.txt`               | Review prompt for the agent.                 |
| `PR_RENDER.py`                | HTML report helpers.                         |
| `.claude/settings.local.json` | Read access to `~/go/pkg/mod`.               |
| `WORKTREE_REMOVE.sh`          | Cleanup; aborts if you changed other files.  |

## The report

`PR_REVIEW_REPORT.<model>.<ts>.html`: self-contained. A contents sidebar
and a findings table open it; each finding card leads with its impact,
suggested fix and the acceptance criteria it violates, with the evidence
(root cause, steps to reproduce, references, preconditions, code) folded below.
Medium and above also rate their preconditions' likelihood. An acceptance
criteria section, linked both ways with the findings, and the testing
priorities close the report. The filename suffix lets several agents
review one worktree in parallel.
