"""scripts/refresh_checkout.sh on a real sparse clone: a refresh must not revert or delete what the pipeline wrote."""
import os, subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "refresh_checkout.sh"
OUTCOMES = "data/telegram_funnel/outcomes.jsonl"      # tracked upstream, outside the server's sparse list
ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t",
       "GIT_COMMITTER_EMAIL": "t@example.com", "GIT_CONFIG_GLOBAL": os.devnull}


def git(cwd, *a):
    return subprocess.run(["git", *a], cwd=cwd, env=ENV, check=True, capture_output=True, text=True).stdout.strip()


def write(root, name, text):
    p = root / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


def commit(repo, files):
    for n, t in files.items():
        write(repo, n, t)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "c")


def refresh(server):
    return subprocess.run(["bash", str(SCRIPT)], env={**ENV, "CHECKOUT_DIR": str(server)}, capture_output=True, text=True)


@pytest.fixture
def repos(tmp_path):
    up, server = tmp_path / "up", tmp_path / "server"
    up.mkdir()
    git(up, "init", "-q", "-b", "main")
    commit(up, {"accounts.json": "159", "tool.py": "v1", OUTCOMES: "old"})
    git(tmp_path, "clone", "-q", "--depth", "1", f"file://{up}", str(server))
    git(server, "sparse-checkout", "set", "--no-cone", "/accounts.json", "/tool.py")
    write(server, "accounts.json", "318")
    write(server, OUTCOMES, "2332 scored")
    return up, server


def test_unmoved_main_touches_nothing(repos):
    _, server = repos
    assert refresh(server).returncode == 0
    assert (server / "accounts.json").read_text() == "318"
    assert (server / OUTCOMES).read_text() == "2332 scored"


def test_new_commit_updates_code_and_keeps_state(repos):
    up, server = repos
    commit(up, {"tool.py": "v2", "accounts.json": "160"})
    r = refresh(server)
    assert r.returncode == 0, r.stderr
    assert (server / "tool.py").read_text() == "v2"
    assert (server / "accounts.json").read_text() == "318"
    assert (server / OUTCOMES).read_text() == "2332 scored"


def test_failed_fetch_keeps_the_checkout(repos):
    up, server = repos
    up.rename(up.with_name("gone"))
    assert refresh(server).returncode == 1
    assert (server / "accounts.json").read_text() == "318"
