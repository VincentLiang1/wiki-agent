"""安裝時試一次:接 GitHub 的代管庫,背景排程讀得到、推得上去嗎(spec §5.13〈接已經是 git 庫的〉)。

手機⇄電腦互換時,朋友在命令視窗 clone 得下來,不代表背景排程推得上去:排程底下沒有終端機可以跳出登入、
ssh 的 key 只加在這次 ssh 連線的 agent 裡、權杖只有讀取權限。等裝好才每輪「推送失敗」太晚,安裝時就試。
只試、不改任何東西:讀用 ls-remote;寫用 push --dry-run 到一條不存在的分支(GitHub 照樣要寫入權限才回應,
dry-run 不會建分支),--no-verify 不跑 pre-push hook。
"""
from __future__ import annotations

import os
import sys
from collections.abc import Callable, Mapping

from .config import Config, RepoConfig
from .i18n import N_, L
from .proc import run_net

PROBE_REF = "refs/heads/wiki-agent-push-check"
TIMEOUT = 60


def background_env(env: Mapping[str, str] = os.environ, platform: str = sys.platform) -> dict[str, str]:
    """盡量像背景排程的環境:不准跳出任何詢問(沒有人會回答,排程底下會卡到逾時)。
    Mac 從 ssh 連進來時,SSH_AUTH_SOCK 是這次連線的 agent,launchd 底下拿不到,拿掉才看得出「只有現在推得上去」;
    launchd 自己的 agent(路徑含 com.apple.launchd)留著。"""
    out = dict(env, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never",
               GIT_SSH_COMMAND="ssh -o BatchMode=yes", GIT_ASKPASS="", SSH_ASKPASS="")
    if platform == "darwin" and "com.apple.launchd" not in out.get("SSH_AUTH_SOCK", ""):
        out.pop("SSH_AUTH_SOCK", None)
    return out


def _tail(text: str, n: int = 3) -> str:
    lines = [x for x in text.strip().splitlines() if x.strip()]
    return "\n    ".join(lines[-n:])


def probe(rc: RepoConfig, env: Mapping[str, str] | None = None, run: Callable = run_net) -> list[str]:
    """回傳問題(空 = 讀得到也推得上去)。"""
    env = dict(env if env is not None else background_env())
    r = run(["git", "ls-remote", "--heads", "origin", rc.branch], TIMEOUT, cwd=rc.repo_dir, text=True, env=env)
    if r.returncode != 0:
        return [L("{repo}:背景排程讀不到遠端(git ls-remote 失敗):\n    {err}", repo=rc.repo_dir.name,
                  err=_tail(r.stderr))]
    if f"refs/heads/{rc.branch}" not in r.stdout:
        return [L("{repo}:遠端沒有 {branch} 這條分支,設定檔的 [wiki] branch 要跟 GitHub 上的一樣",
                  repo=rc.repo_dir.name, branch=rc.branch)]
    r = run(["git", "push", "--dry-run", "--no-verify", "-q", "origin", f"HEAD:{PROBE_REF}"], TIMEOUT,
            cwd=rc.repo_dir, text=True, env=env)
    if r.returncode != 0:
        return [L("{repo}:背景排程推不上去(git push --dry-run 失敗,只試、沒有推任何東西):\n    {err}",
                  repo=rc.repo_dir.name, err=_tail(r.stderr))]
    return []


HINT = N_(
    "怎麼辦:用這台電腦平常登入的帳號(背景排程也是這個帳號)在終端機或命令視窗,到知識庫資料夾跑一次 git push,"
    "照畫面登入 GitHub、讓它記住(Mac 存進鑰匙圈,Windows 存進認證管理員);用 ssh 的,key 要放在 ~/.ssh、"
    "不要只靠 ssh-add。權杖要有這個 repo 的寫入權限(Contents: Read and write)。弄好再跑一次安裝程式。")


def check(cfg: Config, shared: Callable[[Config, RepoConfig], bool]) -> tuple[bool, list[str]]:
    """每個接外面遠端的代管庫試一次。回傳 (都通過, 要印的行)。沒有這種庫 → (True, [說明])。"""
    # 還沒有 .git 的(剛新建、第一次攝入才 git init)不是接 GitHub 的:shared 查不出 origin 時一律當成外面的
    repos = [rc for rc in cfg.repos if (rc.repo_dir / ".git").exists() and shared(cfg, rc)]
    if not repos:
        return True, [L("沒有接 GitHub 的知識庫,不用試")]
    lines: list[str] = []
    ok = True
    for rc in repos:
        found = probe(rc)
        ok = ok and not found
        lines += found or [L("✓ {repo}:背景排程讀得到、推得上去({branch})", repo=rc.repo_dir.name, branch=rc.branch)]
    if not ok:
        lines.append(L(HINT))
    return ok, lines
