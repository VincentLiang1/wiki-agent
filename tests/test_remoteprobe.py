"""安裝時試讀、試推(remoteprobe.py,spec §5.13〈接已經是 git 庫的〉)。遠端一律用 tmp_path 的本機 bare repo。"""
from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

from wiki_feeder import remoteprobe


def _git(*a: str, cwd: Path) -> str:
    return subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout


def _clone(tmp_path: Path, branch: str = "main") -> SimpleNamespace:
    hub, seed, wiki = tmp_path / "hub.git", tmp_path / "seed", tmp_path / "WIKI"
    _git("init", "-q", "--bare", "-b", branch, str(hub), cwd=tmp_path)
    _git("init", "-q", "-b", branch, str(seed), cwd=tmp_path)
    (seed / "CLAUDE.md").write_text("# 規則\n", encoding="utf-8")
    _git("add", "-A", cwd=seed)
    _git("-c", "user.name=a", "-c", "user.email=a", "commit", "-q", "-m", "一", cwd=seed)
    _git("push", "-q", str(hub), branch, cwd=seed)
    _git("clone", "-q", str(hub), str(wiki), cwd=tmp_path)
    return SimpleNamespace(repo_dir=wiki, branch=branch, hub=hub)


def test_probe_passes_and_pushes_nothing(tmp_path):
    """讀得到、推得上去 → 沒有問題;dry-run 不可真的在遠端建出試推的分支。"""
    rc = _clone(tmp_path)
    assert remoteprobe.probe(rc) == []
    assert "wiki-agent-push-check" not in _git("branch", "-a", cwd=rc.hub)


def test_probe_says_when_the_branch_in_the_config_is_not_on_the_remote(tmp_path):
    """設定檔寫 master、GitHub 上是 main:當場說,不等裝好才每輪「查不出本機哪些 commit 驗證過」。"""
    rc = _clone(tmp_path)
    rc.branch = "master"
    found = remoteprobe.probe(rc)
    assert len(found) == 1 and "master" in found[0] and "branch" in found[0]


def test_probe_reports_an_unreadable_remote(tmp_path):
    rc = _clone(tmp_path)
    _git("remote", "set-url", "origin", str(tmp_path / "沒有這個.git"), cwd=rc.repo_dir)
    found = remoteprobe.probe(rc)
    assert len(found) == 1 and "ls-remote" in found[0]


def test_probe_reports_a_read_only_credential(tmp_path):
    """讀得到、推不上去(權杖只有讀取權限、deploy key 唯讀):說推不上去,附 git 的訊息。"""
    rc = _clone(tmp_path)
    real = remoteprobe.run_net

    def run(cmd, *a, **kw):
        if cmd[1] == "push":
            return subprocess.CompletedProcess(cmd, 128, "", "ERROR: The key is read only.\nfatal: Could not read")
        return real(cmd, *a, **kw)

    found = remoteprobe.probe(rc, run=run)
    assert len(found) == 1 and "push --dry-run" in found[0] and "read only" in found[0]


def test_background_env_never_prompts_and_drops_this_ssh_sessions_agent():
    """排程底下沒有人回答詢問;Mac 從 ssh 連進來時,這次連線的 ssh-agent launchd 底下拿不到。"""
    env = remoteprobe.background_env({"PATH": "/bin", "SSH_AUTH_SOCK": "/tmp/ssh-abc/agent.1"}, "darwin")
    assert env["GIT_TERMINAL_PROMPT"] == "0" and env["GCM_INTERACTIVE"] == "never"
    assert "BatchMode=yes" in env["GIT_SSH_COMMAND"] and "SSH_AUTH_SOCK" not in env
    launchd = "/private/tmp/com.apple.launchd.x/Listeners"
    assert remoteprobe.background_env({"SSH_AUTH_SOCK": launchd}, "darwin")["SSH_AUTH_SOCK"] == launchd
    assert remoteprobe.background_env({"SSH_AUTH_SOCK": "/tmp/a"}, "win32")["SSH_AUTH_SOCK"] == "/tmp/a"


def test_check_skips_wikis_without_a_github_remote_and_hints_on_failure(tmp_path):
    rc = _clone(tmp_path)
    cfg = SimpleNamespace(repos=[rc])
    ok, lines = remoteprobe.check(cfg, lambda c, r: False)
    assert ok and len(lines) == 1
    ok, lines = remoteprobe.check(cfg, lambda c, r: True)
    assert ok and lines[0].startswith("✓")
    rc.branch = "master"
    ok, lines = remoteprobe.check(cfg, lambda c, r: True)
    assert not ok and lines[-1] == remoteprobe.L(remoteprobe.HINT)


def test_brand_new_wiki_without_git_is_not_reported_as_a_broken_github(tmp_path):
    """第一次安裝、新建的知識庫:.git 要到第一次攝入才建,查不出 origin 會被當成外面的;不可叫沒用 GitHub 的朋友去登入。"""
    (tmp_path / "WIKI").mkdir()
    cfg = SimpleNamespace(repos=[SimpleNamespace(repo_dir=tmp_path / "WIKI", branch="master")])
    ok, lines = remoteprobe.check(cfg, lambda c, r: True)
    assert ok and len(lines) == 1 and "✓" not in lines[0]
