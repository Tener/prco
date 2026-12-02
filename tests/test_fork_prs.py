import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import prco


@pytest.fixture
def checkout(monkeypatch, tmp_path):
    remote = tmp_path / "upstream"
    remote.mkdir()

    def git(cwd, *args):
        return subprocess.run(
            ["git", *args], cwd=cwd, check=True, text=True, capture_output=True,
        ).stdout.strip()

    git(remote, "init", "-b", "master")
    git(remote, "config", "user.name", "Test")
    git(remote, "config", "user.email", "test@example.com")
    git(remote, "config", "commit.gpgsign", "false")
    git(remote, "config", "core.hooksPath", "/dev/null")
    (remote / "base.txt").write_text("base\n")
    git(remote, "add", "base.txt")
    git(remote, "commit", "-m", "Base")
    base = git(remote, "rev-parse", "HEAD")
    git(remote, "checkout", "-b", "feature")
    (remote / "feature.txt").write_text("PR head\n")
    git(remote, "add", "feature.txt")
    git(remote, "commit", "-m", "PR head")
    head = git(remote, "rev-parse", "HEAD")
    git(remote, "update-ref", "refs/pull/7/head", head)
    git(remote, "checkout", "master")

    clone = tmp_path / "clone"
    git(tmp_path, "clone", str(remote), str(clone))
    repo = prco.Repo.from_toml({
        "clone": str(clone), "url": "https://github.com/upstream/project",
    })
    worktree = prco.worktree_path(repo, 7)
    meta = {
        "number": 7, "title": "Fork PR", "body": "Description",
        "author": {"login": "contributor"},
        "url": "https://github.com/upstream/project/pull/7",
        "baseRefName": "master", "headRefName": "master",
        "state": "OPEN", "isCrossRepository": True, "labels": [],
        "createdAt": "2026-01-01T00:00:00Z", "updatedAt": "2026-01-01T00:00:00Z",
    }
    real_run = prco.run
    # `gh api` responses by path; tests add stacks here.
    api = {"repos/upstream/project/pulls/7": ""}  # `--jq .stack`: not in a stack

    def run(*args, **kwargs):
        if args[:3] == ("gh", "pr", "view"):
            return SimpleNamespace(stdout=json.dumps(meta))
        if args[:3] == ("gh", "pr", "diff"):
            return SimpleNamespace(stdout="PR diff\n")
        if args[:2] == ("gh", "api") and args[2] in api:
            return SimpleNamespace(stdout=api[args[2]])
        if args[:2] == ("gh", "api"):
            return SimpleNamespace(stdout="[]")
        return real_run(*args, **kwargs)

    def invoke(*flags):
        monkeypatch.setattr(sys, "argv", [prco.__file__, *flags, "7"])
        prco.main()

    def advance():
        git(remote, "checkout", "feature")
        (remote / "feature.txt").write_text("Updated PR head\n")
        git(remote, "add", "feature.txt")
        git(remote, "commit", "-m", "Update PR")
        new_head = git(remote, "rev-parse", "HEAD")
        git(remote, "update-ref", "refs/pull/7/head", new_head)
        git(remote, "checkout", "master")
        return new_head

    monkeypatch.setattr(prco, "load_config", lambda path: [repo])
    monkeypatch.setattr(prco, "run", run)
    monkeypatch.setattr(prco, "agent_commands", lambda: [])
    return SimpleNamespace(
        git=git, invoke=invoke, advance=advance, clone=clone, worktree=worktree,
        meta=meta, head=head, base=base, repo=repo, remote=remote, api=api,
    )


@pytest.mark.parametrize("state", ["OPEN", "CLOSED", "MERGED"])
@pytest.mark.parametrize("branch", [False, True])
def test_fork_checkout(checkout, state, branch):
    c = checkout
    c.meta["state"] = state
    c.invoke(*(["--branch"] if branch else []))
    assert c.git(c.worktree, "rev-parse", "HEAD") == c.head
    assert c.git(c.worktree, "rev-parse", "--abbrev-ref", "HEAD") == (
        "pr-7" if branch else "HEAD"
    )
    assert c.git(c.clone, "rev-parse", "master") == c.base
    assert "Head:    master\n" in (c.worktree / "PR_INFO.txt").read_text()
    assert (c.worktree / "PR_7.diff").read_text() == "PR diff\n"
    assert (c.worktree / "PR_REVIEW.txt").is_file()


@pytest.mark.parametrize("branch", [False, True])
def test_fork_update_preserves_local_edits(checkout, branch):
    c = checkout
    c.invoke(*(["--branch"] if branch else []))
    (c.worktree / "base.txt").write_text("local edit\n")
    (c.worktree / "review.txt").write_text("local report\n")
    new_head = c.advance()
    c.invoke("--update")
    assert c.git(c.worktree, "rev-parse", "HEAD") == new_head
    assert (c.worktree / "base.txt").read_text() == "local edit\n"
    assert (c.worktree / "review.txt").read_text() == "local report\n"
    assert c.git(c.clone, "rev-parse", "master") == c.base


def test_fork_update_aborts_on_conflicting_edit(checkout):
    c = checkout
    c.invoke()
    (c.worktree / "feature.txt").write_text("local edit\n")
    c.advance()
    with pytest.raises(SystemExit, match="could not move"):
        c.invoke("--update")
    assert c.git(c.worktree, "rev-parse", "HEAD") == c.head
    assert (c.worktree / "feature.txt").read_text() == "local edit\n"


def test_fork_branch_already_checked_out(checkout):
    c = checkout
    c.invoke("--branch", "--suffix")
    with pytest.raises(SystemExit, match="branch 'pr-7' is already checked out"):
        c.invoke("--branch")
    assert not c.worktree.exists()
    assert c.git(c.clone, "rev-parse", "master") == c.base


@pytest.mark.parametrize("state", ["OPEN", "MERGED"])
def test_same_repository_checkout(checkout, state):
    c = checkout
    c.meta.update(isCrossRepository=False, headRefName="feature", state=state)
    c.invoke("--branch")
    assert c.git(c.worktree, "rev-parse", "HEAD") == c.head
    assert c.git(c.worktree, "rev-parse", "--abbrev-ref", "HEAD") == "feature"
    new_head = c.advance()
    c.invoke("--update")
    assert c.git(c.worktree, "rev-parse", "HEAD") == new_head


def test_launch_execs_matching_agent_in_worktree(checkout, monkeypatch):
    c = checkout
    monkeypatch.setattr(prco, "agent_commands", lambda: ["claude", "prism codex"])
    calls = []
    monkeypatch.setattr(prco.os, "execvp", lambda file, argv: calls.append((file, argv, Path.cwd())))
    monkeypatch.chdir(c.clone)
    c.invoke("--launch", " prism  codex ")
    assert calls == [("prism", ["prism", "codex", "@PR_REVIEW.txt"], c.worktree.resolve())]


def test_launch_rejects_unknown_agent_before_checkout(checkout, monkeypatch, capsys):
    c = checkout
    monkeypatch.setattr(prco, "agent_commands", lambda: ["claude", "codex"])
    with pytest.raises(SystemExit):
        c.invoke("--launch", "prism codex")
    assert "choose one of: claude, codex" in capsys.readouterr().err
    assert not c.worktree.exists()


def test_launch_passes_args_after_double_dash(checkout, monkeypatch):
    c = checkout
    monkeypatch.setattr(prco, "agent_commands", lambda: ["codex"])
    calls = []
    monkeypatch.setattr(prco.os, "execvp", lambda file, argv: calls.append(argv))
    monkeypatch.setattr(sys, "argv", [prco.__file__, "7", "-l", "codex", "--", "-m", "gpt-6", "--"])
    prco.main()
    assert calls == [["codex", "-m", "gpt-6", "--", "@PR_REVIEW.txt"]]


def test_args_after_double_dash_need_launch(checkout, monkeypatch, capsys):
    c = checkout
    monkeypatch.setattr(sys, "argv", [prco.__file__, "7", "--", "-m", "gpt-6"])
    with pytest.raises(SystemExit):
        prco.main()
    assert "they need --launch" in capsys.readouterr().err
    assert not c.worktree.exists()


STACK_URL = "https://github.com/upstream/project/stack/9"


@pytest.fixture
def stack(checkout, monkeypatch):
    """Stack #9 holding PRs 7 and 8 (8 points at the same commit)."""
    c = checkout
    c.git(c.remote, "update-ref", "refs/pull/8/head", c.head)
    c.api["repos/upstream/project/stacks/9"] = json.dumps({
        "number": 9, "base": {"ref": "master"}, "pull_requests": [
            {"number": 7, "title": "Bottom", "state": "open", "merged_at": None, "html_url": "u7"},
            {"number": 8, "title": "Top", "state": "open", "merged_at": None, "html_url": "u8"},
        ]})
    c.worktree8 = prco.worktree_path(c.repo, 8)

    def invoke(*flags):
        monkeypatch.setattr(sys, "argv", [prco.__file__, *flags, STACK_URL])
        prco.main()
    c.invoke_stack = invoke
    return c


def test_stack_checks_out_every_pr(stack, capsys):
    c = stack
    c.invoke_stack("--branch")
    assert c.git(c.worktree, "rev-parse", "--abbrev-ref", "HEAD") == "pr-7"
    assert c.git(c.worktree8, "rev-parse", "--abbrev-ref", "HEAD") == "pr-8"
    assert (c.worktree8 / "PR_8.diff").is_file()
    out = capsys.readouterr().out
    assert out.startswith(f"Stack #9: 2 PRs onto master\n  {STACK_URL}\n  1. #7 Bottom\n  2. #8 Top\n")
    assert "PR #7 (1 of 2): Fork PR" in out
    assert "PR #8 (2 of 2): Fork PR" in out


def test_stack_conflict_creates_no_worktree(stack):
    c = stack
    c.worktree8.mkdir()
    with pytest.raises(SystemExit, match="already exists"):
        c.invoke_stack()
    assert not c.worktree.exists()


@pytest.fixture
def tmux(stack, monkeypatch):
    """Record tmux invocations instead of running them; no session exists."""
    c = stack
    calls = []
    monkeypatch.setattr(prco, "agent_commands", lambda: ["claude"])
    monkeypatch.setattr(prco.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(prco, "tmux_has_session", lambda session: False)
    monkeypatch.setattr(prco.os, "execvp", lambda file, argv: calls.append(argv))
    real_run = prco.run

    def run(*args, **kwargs):
        if args[0] == "tmux":
            return calls.append(list(args))
        return real_run(*args, **kwargs)
    monkeypatch.setattr(prco, "run", run)
    c.tmux_calls = calls
    return c


def _window(c, pr, worktree):
    return ["-n", f"pr-{pr}", "-c", str(worktree), "claude", "@PR_REVIEW.txt"]


def test_stack_launch_outside_tmux_creates_session_and_attaches(tmux, monkeypatch):
    c = tmux
    monkeypatch.delenv("TMUX", raising=False)
    c.invoke_stack("--launch", "claude")
    assert c.tmux_calls == [
        ["tmux", "new-session", "-d", "-s", "prco-stack-9", *_window(c, 7, c.worktree)],
        ["tmux", "new-window", "-d", "-t", "=prco-stack-9:", *_window(c, 8, c.worktree8)],
        ["tmux", "attach-session", "-t", "=prco-stack-9"],
    ]


def test_stack_launch_inside_tmux_adds_windows(tmux, monkeypatch):
    c = tmux
    monkeypatch.setenv("TMUX", "/tmp/tmux-501/default,1,0")
    c.invoke_stack("--launch", "claude")
    assert c.tmux_calls == [
        ["tmux", "new-window", *_window(c, 7, c.worktree)],
        ["tmux", "new-window", "-d", *_window(c, 8, c.worktree8)],
    ]


def test_stack_launch_rejects_existing_session_before_checkout(tmux, monkeypatch, capsys):
    c = tmux
    monkeypatch.delenv("TMUX", raising=False)
    monkeypatch.setattr(prco, "tmux_has_session", lambda session: True)
    with pytest.raises(SystemExit):
        c.invoke_stack("--launch", "claude")
    assert "'prco-stack-9' already exists" in capsys.readouterr().err
    assert not c.worktree.exists()


def test_stack_launch_needs_tmux(stack, monkeypatch, capsys):
    c = stack
    monkeypatch.setattr(prco, "agent_commands", lambda: ["claude"])
    monkeypatch.setattr(prco.shutil, "which", lambda name: None)
    with pytest.raises(SystemExit):
        c.invoke_stack("--launch", "claude")
    assert "tmux, which is not installed" in capsys.readouterr().err
    assert not c.worktree.exists()


def test_pr_in_stack_prints_stack_url(checkout, capsys):
    c = checkout
    c.api["repos/upstream/project/pulls/7"] = '{"number": 9, "position": 1, "size": 2}'
    c.invoke()
    out = capsys.readouterr().out
    assert "PR #7 is 1 of 2 in stack #9" in out
    assert f"prco {STACK_URL}" in out
