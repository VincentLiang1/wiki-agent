"""進門檢查:程式代管 git 的庫接 GitHub 時,遠端抓下來的 commit 先檢查、才進工作目錄(spec §5.13「進門檢查」)。

使用者 2026-12-24 要會議助手 2.0 做到手機與電腦互換(同一個 GitHub 私人 repo,一下由雲端排程整理、一下由
Wiki Agent 整理)。代管模式原本攝入前 `fetch` + `merge --ff-only`,遠端的 commit 不檢查就收——「只認自己驗過的」
管的是本機還沒推的 commit。接上 GitHub 之後,遠端會有讀過不可信 `_inbox/` 的雲端 Claude 寫的 commit:
攝入的 claude 帶 `--setting-sources user,project`,遠端塞一個 `.claude/settings.json` 加 hook,就是在朋友的電腦上
執行任意指令;symlink 讓「只寫 Wiki_Pages/」變成寫到庫外。所以合併之前:

- 本機 HEAD 到遠端之間的**每一筆** commit 都看(先加再刪的也看得到),再看一次整段差異(merge commit 自己帶的改動)
- 擋下:不在允許範圍的路徑(只收 `Wiki_Pages/`、`_inbox/`、`memory/`、根目錄的 `CLAUDE.md`、`_filing.jsonl`、
  `.gitignore`)、任何一層叫 `.claude`、`.mcp.json`、`CLAUDE.local.md`、`.gitmodules`、`.gitattributes` 的、
  子資料夾裡的 `CLAUDE.md`(讀到那裡時載入,使用者看不到)、symlink(120000)與 submodule(160000)
- 擋下:大量刪減既有內容(門檻同攝入後的驗證,§5.4;`_inbox/`、`_filing.jsonl` 本來就會被雲端排程清掉,不算)
- **整棵樹再查一次**會被當成設定執行的檔與 symlink:逐筆差異看不到 merge commit 自己夾帶的,遠端歷史又可以改寫
  (先推「夾帶進來、下一筆拿掉」騙本機快轉,再 force push 一條從夾帶那筆長出來的,分岔點本來就含惡意檔、差異看不到;
  2026-12-24 資安審查用假庫重現)
- **本機 HEAD 沒看過的也要查**(`vet_head`):朋友剛 clone 下來的庫,HEAD 就等於遠端,上面那些都看不到新的 commit
- 根目錄的 `CLAUDE.md` 改了照收(App 的「給 Claude 的攝入規則」就是改它;它本來就當不可信的文字看,防線在權限)

擋下 = 不合併、這輪不攝入、寄警示;本機什麼都不動,人看過、執行 `accept-remote <雜湊>` 放行後下一輪自己恢復
(在 GitHub 上 revert 之後也要放行一次:有問題的那一筆還在歷史裡)。
代管的庫 origin 不是程式建的本機 bare repo 才跑(或 `Config.remote_gate` 強制打開):使用者本人的 FWIKI、WIKI
不是代管,只用本機遠端的朋友庫也照舊。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

from .config import Config, RepoConfig
from .i18n import L
from .ingest import GUARDED_NAMES

ALLOWED_DIRS = ("wiki_pages/", "_inbox/", "memory/")
ALLOWED_FILES = ("claude.md", "_filing.jsonl", "_receipts.jsonl", ".gitignore")
# 攝入後驗證守的檔名(ingest.GUARDED_NAMES)加上這裡多擋的兩個;CLAUDE.md 另外判斷(根目錄的照收)
BANNED_PARTS = tuple(x for x in GUARDED_NAMES if x != "claude.md") + (".claude", ".gitattributes")
# Windows 的 8.3 短檔名:磁碟上已經有 .claude 時,git 取出 CLAUDE~1/settings.json 就寫進 .claude/(2026-12-25 Windows 實測,
# git 不擋)。短檔名=原名前幾碼(或前兩碼加四碼雜湊)加 ~數字,所以只認前兩碼對得上 BANNED_PARTS 的,「10~12.md」照收
SHORT_NAME = re.compile("(?:" + "|".join(sorted({x.lstrip(".")[:2] for x in BANNED_PARTS}))
                        + r")[a-z0-9_]{0,4}~\d+(?:\.[^.]{0,3})?")
SHRINK_SKIP = ("_inbox/", "_filing.jsonl")
MAX_LISTED = 5
MAX_SHOWN = 160
SHORT = 12     # 警示上的雜湊寫幾碼:要照著打進 accept-remote,7 碼有機會湊得出另一筆


class GateError(Exception):
    pass


def _git(repo: Path, *args: str, stdin: str | None = None) -> str:
    r = subprocess.run(["git", *args], cwd=repo, capture_output=True, encoding="utf-8", errors="replace", input=stdin)
    if r.returncode != 0:
        raise GateError(L("進門檢查跑 git {args} 失敗:{err}", args=" ".join(args), err=r.stderr.strip()))
    return r.stdout


def _ancestor(repo: Path, a: str, b: str) -> bool:
    return subprocess.run(["git", "merge-base", "--is-ancestor", a, b], cwd=repo,
                          capture_output=True).returncode == 0


def banned(path: str) -> str | None:
    """會被 Claude Code 或 git 當成設定照著執行的路徑,回傳原因。比對不分大小寫:Mac、Windows 的磁碟不分。
    結尾的點與空白、冒號以後(NTFS 資料流)、反斜線、短檔名照 Windows 開檔時的看法還原再比。"""
    parts = [x.split(":")[0].rstrip(". ") for x in re.split(r"[/\\]", path.casefold())]
    if any(x in BANNED_PARTS or SHORT_NAME.fullmatch(x) for x in parts):
        return L("{path}(會被 Claude Code 或 git 當成設定、照著執行)", path=path)
    if len(parts) > 1 and parts[-1] == "claude.md":
        return L("{path}(子資料夾的規則檔:讀到那裡時載入,使用者看不到)", path=path)
    return None


def path_problem(path: str) -> str | None:
    """這個路徑不准從遠端進來的話回傳原因:banned 加上允許範圍。"""
    p = path.casefold()
    why = banned(path)
    if why or p in ALLOWED_FILES or p.startswith(ALLOWED_DIRS):
        return why
    return L("{path}(不在允許的範圍:只收 Wiki_Pages/、_inbox/、memory/、CLAUDE.md)", path=path)


def _mode_problem(mode: str, path: str) -> str | None:
    if mode == "120000":
        return L("{path}(symlink)", path=path)
    if mode == "160000":
        return L("{path}(submodule)", path=path)
    return None


def _tree(repo: Path, rev: str) -> dict[str, str]:
    """rev 整棵樹裡會被當成設定執行的檔、symlink、submodule:{路徑: "mode type 雜湊"}。"""
    out = {}
    for e in _git(repo, "ls-tree", "-r", "-z", "--full-tree", rev).split("\0"):
        meta, _, path = e.partition("\t")
        if path and (banned(path) or _mode_problem(meta.split(" ")[0], path)):
            out[path] = meta
    return out


def disk_problems(root: Path) -> list[str]:
    """磁碟上這個資料夾裡會被當成設定執行的檔與 symlink(安裝時用:Download ZIP 下載的沒有 .git,看不了樹)。
    .claude/settings.local.json 不算:程式叫 claude 時不讀那一層(--setting-sources user,project),桌面版常常自己建。"""
    out = []
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x.casefold() != ".git"]
        for name in [*files, *(x for x in dirs if os.path.islink(os.path.join(d, x)))]:
            full = Path(d) / name
            rel = full.relative_to(root).as_posix()
            why = banned(rel) or (_mode_problem("120000", rel) if full.is_symlink() else None)
            if why and rel != ".claude/settings.local.json":
                out.append(why)
    return sorted(out)


def tree_problems(repo: Path, rev: str, known: tuple[str | None, ...] = ()) -> dict[str, str]:
    """rev 整棵樹裡不該有的東西 {路徑: 原因}。known 那幾筆裡一模一樣(同內容)的不算:看過了。"""
    seen: set[tuple[str, str]] = set()
    for k in known:
        if k:
            seen |= set(_tree(repo, k).items())
    return {p: banned(p) or _mode_problem(m.split(" ")[0], p) or p
            for p, m in _tree(repo, rev).items() if (p, m) not in seen}


def _raw(repo: Path, *spec: str, stdin: str | None = None) -> list[tuple[str, str, str]]:
    """git diff-tree --raw -z → [(新的 mode, 狀態, 路徑)]。"""
    toks = _git(repo, "diff-tree", "-r", "-z", "--raw", "--no-renames", "--no-commit-id", *spec,
                stdin=stdin).split("\0")
    out, i = [], 0
    while i + 1 < len(toks):
        meta = toks[i]
        if not meta.startswith(":"):
            i += 1
            continue
        f = meta[1:].split(" ")
        out.append((f[1], f[4], toks[i + 1]))
        i += 2
    return out


def problems(repo: Path, base: str, target: str, shrank=None, accepted: str | None = None) -> list[str]:
    """base 到 target 之間不准進來的東西。accepted:人放行過的那一筆,它與它之前的不再看。
    shrank(base, target) 是大量刪減的檢查(ingest.diff_lines 的包裝);None 就不查。"""
    # 從分岔點算:本機有、遠端沒有的(攝入前的快照、還沒推的攝入)不可算成遠端刪掉的
    # (2026-12-24 隔離實測:安裝補的 .gitignore 存成快照後,被當成遠端「整個刪掉」而擋下)
    base = _git(repo, "merge-base", base, target).strip()
    if accepted and _ancestor(repo, accepted, target) and _ancestor(repo, base, accepted):
        base = accepted
    commits = _git(repo, "rev-list", "--reverse", f"{base}..{target}")
    if not commits.strip():
        return []                                    # 遠端沒有新的 commit
    # 每一筆各自跟它的上一筆比,一次餵給同一個 git(逐筆開行程的話,擋著的時候每分鐘重查一次整段)
    entries = _raw(repo, "--root", "--stdin", stdin=commits)
    entries += _raw(repo, base, target)              # merge commit 自己帶的改動,逐筆看不到
    found: list[str] = []
    for mode, status, path in entries:
        why = path_problem(path) or (_mode_problem(mode, path) if status != "D" else None)
        if why and why not in found:
            found.append(why)
    if shrank is not None:
        found += [L("大量刪減:{item}", item=s) for s in shrank(base, target)]
    return found


def _load(path: Path) -> dict[str, str]:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _save(path: Path, data: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _recorded(path: Path, rc: RepoConfig) -> str | None:
    """記下的那一筆;庫重新 clone 過、那一筆不在了 → None(當成沒記過)。"""
    sha = _load(path).get(rc.key)
    if not sha:
        return None
    r = subprocess.run(["git", "cat-file", "-e", f"{sha}^{{commit}}"], cwd=rc.repo_dir, capture_output=True)
    return sha if r.returncode == 0 else None


def listed(found: list[str]) -> dict[str, str]:
    """檔名是遠端給的、會印進信裡與畫面上:拿掉反引號、換行、控制字元並截短,免得檔名裡夾一句假的「請執行 `…`」。
    只列前幾項,more 寫總共幾項(不寫的話,人看前五個都是自己的就放行了)。"""
    return {"items": L("、").join("".join(c if c.isprintable() and c != "`" else "?" for c in x)[:MAX_SHOWN]
                                 for x in found[:MAX_LISTED]),
            "more": L("⋯(共 {n} 項)", n=len(found)) if len(found) > MAX_LISTED else ""}


def _accept_command(cfg: Config, sha: str) -> str:
    """警示裡直接貼得上去的完整指令:朋友那台沒有 `wiki-feeder` 這個指令(程式在 wiki-agent 資料夾的 venv 裡)。"""
    parts = (*(cfg.ingest_tools_cmd or ("wiki-feeder",)), "accept-remote", sha)
    return " ".join(x if re.fullmatch(r"[\w./:\\~-]+", x) else f'"{x}"' for x in parts)


def check(cfg: Config, rc: RepoConfig, base: str, target: str, shrank=None) -> str | None:
    """合併 target 之前呼叫。沒問題回 None;有問題回警示全文(只含遠端那一筆的雜湊,遠端沒變就一字不變,一天報一次)。"""
    repo = rc.repo_dir
    head = _git(repo, "rev-parse", target).strip()
    base = _git(repo, "rev-parse", base).strip()
    accepted = _recorded(cfg.remote_accepted_path, rc)
    found = list(tree_problems(repo, head, (base, accepted)).values())      # 最要緊的排最前面
    found += [x for x in problems(repo, base, head, shrank, accepted) if x not in found]
    if not found:
        return None
    return L("{repo} 遠端({sha})有不准從遠端進來的修改,沒有合併、這輪不攝入:{items}{more}。"
             "不是你要的就先在 GitHub 上 revert;看過沒問題(revert 之後也要)再到終端機或命令提示字元執行這一行放行:`{cmd}`",
             repo=repo.name, sha=head[:SHORT], cmd=_accept_command(cfg, head[:SHORT]), **listed(found))


def vet_head(cfg: Config, rc: RepoConfig) -> str | None:
    """叫 claude 之前:本機 HEAD 是不是程式看過的(進門檢查過、或使用者在這台改的)。不是(剛 clone 下來的庫)就把
    整棵樹查一次。磁碟上已經刪掉的不算:照警示刪掉檔案,下一輪就過、刪除跟著手動修改快照推上去。"""
    repo = rc.repo_dir
    head = _git(repo, "rev-parse", "HEAD").strip()
    seen = _recorded(cfg.remote_vetted_path, rc)
    if seen == head:
        return None
    found = [why for p, why in tree_problems(repo, head, (seen, _recorded(cfg.remote_accepted_path, rc))).items()
             if os.path.lexists(repo / p)]
    if not found:
        return None
    return L("{repo} 裡有會被當成設定執行的檔,不確定是不是你放的,這輪不攝入:{items}{more}。"
             "不是你放的就把它刪掉;看過沒問題就到終端機或命令提示字元執行這一行放行:`{cmd}`",
             repo=repo.name, cmd=_accept_command(cfg, head[:SHORT]), **listed(found))


def mark_vetted(cfg: Config, rc: RepoConfig) -> None:
    """目前的 HEAD 看過了(vet_head 過了、遠端進門檢查過了、或剛存的手動修改快照)。"""
    head = _git(rc.repo_dir, "rev-parse", "HEAD").strip()
    data = _load(cfg.remote_vetted_path)
    if data.get(rc.key) != head:
        _save(cfg.remote_vetted_path, data | {rc.key: head})


def accept(cfg: Config, rc: RepoConfig, sha: str) -> str:
    """人看過之後放行警示上寫的那一筆:它與它之前的不再檢查,之後推上來的照樣檢查。回傳完整雜湊。

    一定要指名:只放行「遠端目前那一筆」的話,人在看的時候遠端又多一筆、背景那輪抓了下來,放行的就是沒看過的
    (2026-12-24 資安審查重現)。"""
    if not re.fullmatch(r"[0-9a-f]{7,64}", sha):
        raise GateError(L("{sha} 不是 commit 的雜湊:照警示上寫的那一串打", sha=sha))
    full = _git(rc.repo_dir, "rev-parse", "--verify", "-q", f"{sha}^{{commit}}").strip()
    if not full.startswith(sha):
        # 名字剛好是這串雜湊的標籤、分支,git 會先取它:遠端推得出來,放行的就變成別筆(2026-12-24 資安複查重現)
        raise GateError(L("{repo} 有一個名字跟雜湊 {sha} 一樣的標籤或分支,指到別的地方:先刪掉它再放行(在知識庫資料夾執行 `git tag -d {sha}`;是分支的話 `git branch -D {sha}`)",
                          repo=rc.repo_dir.name, sha=sha))
    if not any(_ancestor(rc.repo_dir, full, x) for x in (f"refs/remotes/origin/{rc.branch}", "HEAD")):
        raise GateError(L("{sha} 不在 {repo} 的遠端或本機分支上:遠端被改寫過的話,照最新一封警示上的雜湊再執行一次",
                          sha=sha, repo=rc.repo_dir.name))
    _save(cfg.remote_accepted_path, _load(cfg.remote_accepted_path) | {rc.key: full})
    return full
