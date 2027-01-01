"""單庫、程式代管 git(朋友的 Windows 版):庫照桌面版講義建、本來不是 git 庫。

設定照 config.toml 讀(Config.from_file),假 claude、假 doc2md;全部在 tmp_path,絕不碰真的庫。
"""
from __future__ import annotations

import json
import shutil
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from conftest import git

from wiki_feeder.collect import collect
from wiki_feeder.config import CONFIG_FILE, Config
from wiki_feeder.convert import convert
from wiki_feeder.ingest import SNAPSHOT_MESSAGE, STOP_LEFTOVER, accept_remote, ensure_managed_repo, ingest

HERE = Path(__file__).parent


@pytest.fixture
def single(tmp_path, monkeypatch):
    root = tmp_path / "LLMWIKI"
    wiki, raw = root / "WIKI", root / "Raw_Sources"
    (wiki / "Wiki_Pages").mkdir(parents=True)
    (wiki / "CLAUDE.md").write_text("# 規則\n", encoding="utf-8")
    (wiki / "Wiki_Pages" / "index.md").write_text("# 索引\n\n- [舊頁](會議與月報/舊頁.md)\n", encoding="utf-8")
    (raw / "會議與月報").mkdir(parents=True)
    (raw / "_待處理").mkdir()
    (raw / "會議與月報" / "舊月報.pdf").write_bytes(b"old")
    icloud = tmp_path / "iCloudDrive" / "_WikiBox"
    icloud.mkdir(parents=True)
    state = tmp_path / "state"
    state.mkdir()
    (state / CONFIG_FILE).write_text(
        f"[inbox]\nicloud = '{icloud}'\n[scribe2md]\nsync_dir = '{icloud.parent / '_ScribeSync'}'\n"
        f"[wiki]\ndir = '{wiki}'\nraw = '{raw}'\n"
        f"[mail]\nfrom = ''\nto = ''\n[tools]\ndoc2md = 'x'\n", encoding="utf-8")
    for k, v in {"FAKE_CLAUDE_ARGS": tmp_path / "claude.jsonl", "FAKE_DOC2MD_ARGS": tmp_path / "doc2md.jsonl"}.items():
        monkeypatch.setenv(k, str(v))
    monkeypatch.delenv("FAKE_CLAUDE_MODE", raising=False)
    # receipts=False:收件紀錄另有專門測試(test_receipts.py),這裡數 commit 不要多一個
    c = replace(Config.from_file(state / CONFIG_FILE, state), stable_wait=0, trigger_icloud_download=False, receipts=False,
                claude_cmd=(sys.executable, str(HERE / "fake_claude.py")),
                doc2md_cmd=(sys.executable, str(HERE / "fake_doc2md.py")),
                ingest_tools_cmd=("/x/python", "-P", "-m", "wiki_feeder"))
    return {"cfg": c, "wiki": wiki, "raw": raw, "tmp": tmp_path}


def _feed(s, name: str, data: bytes) -> None:
    c = s["cfg"]
    (c.icloud_inbox / name).write_bytes(data)
    assert collect(c).ok
    assert convert(c).ok


def _log(repo: Path) -> list[str]:
    return git("log", "--format=%s", cwd=repo).splitlines()


def _claude_calls(s) -> list[tuple[list[str], str]]:
    p = s["tmp"] / "claude.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def test_first_ingest_sets_up_git_and_the_program_commits(single):
    """不是 git 庫的 WIKI:程式自己 git init、遠端是本機 bare repo;claude 不 commit,程式驗證後代為 commit 並推上去。"""
    c = single["cfg"]
    _feed(single, "會議紀錄.txt", "今天討論".encode())

    r = ingest(c)

    assert r.ok, r.alerts
    (o,) = r.outcomes
    assert o.status == "done"
    wiki = single["wiki"]
    assert _log(wiki) == ["攝入:會議紀錄.txt——測試頁", "wiki-feeder 開始代管前的內容"]
    assert not git("status", "--porcelain", cwd=wiki)
    assert _log(c.local_origin)[0] == "攝入:會議紀錄.txt——測試頁"            # 推到本機的遠端了
    assert (single["raw"] / "會議與月報" / "會議紀錄.txt").exists()
    assert not any((single["raw"] / "_收件區").iterdir())
    # 權限:代管的庫拿不到 git add／commit;沒有個人庫副本;摘要沒有 GitHub 連結
    (args,) = _claude_calls(single)
    allowed = args[args.index("--allowedTools"):args.index("--disallowedTools")]
    assert "Bash(git commit:*)" not in allowed and "Bash(git commit:*)" in args[args.index("--disallowedTools"):]
    tools = [a for a in allowed if " wiki_feeder " in a]
    assert any(" make-handout:" in a for a in tools) and not any(" git-add:" in a or " git-commit:" in a for a in tools)
    scratch = c.ingest_scratch_dir                                       # 多給的只有暫存資料夾,攝入完就清掉
    assert args[args.index("--add-dir") + 1:args.index("--allowedTools")] == [str(scratch)] and not scratch.exists()
    summary = "".join(p.read_text(encoding="utf-8") for p in c.summaries_dir.glob("*.md"))
    assert "github.com" not in summary
    assert "個人庫" not in summary and "要 revert 或改成什麼" in summary   # 沒有個人庫可搬


def test_friends_can_read_long_web_pages(single, monkeypatch):
    """朋友的庫也給 fetch-page(使用者 2026-12-28):提示有指令、暫存資料夾讀得到;commit、示意圖那幾段用不到、不列。"""
    from wiki_feeder import ingest as ing
    monkeypatch.setattr(ing, "svg_preview_available", lambda: True)
    c, seen, real = single["cfg"], [], ing.subprocess.run

    def spy(cmd, *a, **k):
        if "-p" in cmd and "--add-dir" in cmd:
            seen.append((cmd, k["input"], c.ingest_scratch_dir.is_dir()))
        return real(cmd, *a, **k)

    monkeypatch.setattr(ing.subprocess, "run", spy)
    _feed(single, "a.txt", b"aaa")
    assert ingest(c).ok
    ((cmd, prompt, ready),) = seen
    scratch, allowed = c.ingest_scratch_dir, cmd[cmd.index("--allowedTools"):cmd.index("--disallowedTools")]
    assert ready and f'wiki_feeder fetch-page "<https 網址>" "{scratch}/<檔名>.txt"' in prompt
    assert f"Read(/{ing._rule_dir(scratch)}/**)" in allowed and any(" fetch-page:" in a for a in allowed)
    assert f"Write(/{ing._rule_dir(scratch / '.claude')}/**)" in cmd[cmd.index("--disallowedTools"):]
    assert "git-commit --file" not in prompt and "svg-preview" not in prompt and "先抓到暫存資料夾" not in prompt


def test_brand_new_library_gets_its_first_group(single, monkeypatch):
    """照講義新建的庫,原件樹一個群組都還沒有:回報格式不可帶空的群組清單(真的 claude 會拒絕),
    claude 取的新群組名程式檢查過才建資料夾(2026-10-20 Mac 朋友版實測)。"""
    import shutil

    shutil.rmtree(single["raw"] / "會議與月報")
    monkeypatch.setenv("FAKE_CLAUDE_GROUP", "知識管理")
    _feed(single, "a.txt", b"aaa")

    (o,) = ingest(single["cfg"]).outcomes

    assert o.status == "done", o.error
    assert (single["raw"] / "知識管理" / "a.txt").is_file() and any("新群組" in n for n in o.notes)


@pytest.mark.parametrize("group", ["_待處理", "../外面", "a/b", ".git", "x:y"])
def test_unsafe_new_group_names_are_not_created(single, monkeypatch, group):
    monkeypatch.setenv("FAKE_CLAUDE_GROUP", group)
    _feed(single, "a.txt", b"aaa")
    (o,) = ingest(single["cfg"]).outcomes
    assert (single["raw"] / "_待處理" / "a.txt").is_file() and any("待人搬" in n for n in o.notes)
    assert sorted(p.name for p in single["raw"].iterdir()) == ["_待處理", "_收件區", "會議與月報"]


def test_pages_get_only_the_general_checks(single, monkeypatch):
    """公事庫的 grep 健檢(H2 禁用字元、跨群組顯示文字、type label)不是朋友的庫的規則:只查通用的。"""
    from wiki_feeder.cli import main

    page = single["wiki"] / "Wiki_Pages" / "頁.md"
    page.write_text("## 第一章：概論\n- [名稱](../別組/某頁.md) — 延伸\n見 [[某頁]]\n", encoding="utf-8")
    import io
    from contextlib import redirect_stdout

    buf = io.StringIO()
    with redirect_stdout(buf):
        main(["check-pages", "Wiki_Pages/頁.md"], single["cfg"])
    out = buf.getvalue()
    assert "wikilink" in out and "H2" not in out and "跨群組" not in out and "type label" not in out


def test_prompt_has_no_personal_wiki_company_words_or_handouts(single, monkeypatch):
    seen = []
    real_run = __import__("subprocess").run

    def spy(cmd, *a, **k):
        if "-p" in cmd:
            seen.append(k.get("input", ""))
        return real_run(cmd, *a, **k)

    monkeypatch.setattr("wiki_feeder.ingest.subprocess.run", spy)
    _feed(single, "a.txt", b"aaa")
    ingest(single["cfg"])

    (prompt,) = seen
    for word in ("個人 WIKI", "不得提到", "FRaw_Sources", "make-handout", "wiki_commit_message", "{", "scope", "歸屬"):
        assert word not in prompt, word
    assert "程式驗證後代為 commit" in prompt and "commit_message" in prompt
    # 歸屬判斷只在有個人庫時才有(使用者 2026-10-26):朋友的回報格式一個欄位都不多
    (args,) = [json.loads(x) for x in (single["tmp"] / "claude.jsonl").read_text(encoding="utf-8").splitlines()]
    props = json.loads(args[args.index("--json-schema") + 1])["properties"]
    assert "scope" not in props and "personal_group" not in props


def test_pdf_without_scribe2md_is_ingested_by_reading_the_original(single, monkeypatch):
    """沒裝 scribe2md(§4.8):PDF 不轉,攝入提示叫 claude 直接讀原件、不要去找轉檔工具(不是「轉寫快取已清除」),這筆照常攝入。"""
    c = replace(single["cfg"], doc2md_cmd=())
    seen = []
    real_run = __import__("subprocess").run

    def spy(cmd, *a, **k):
        if "-p" in cmd:
            seen.append(k.get("input", ""))
        return real_run(cmd, *a, **k)

    monkeypatch.setattr("wiki_feeder.ingest.subprocess.run", spy)
    (c.icloud_inbox / "scan.pdf").write_bytes(b"%PDF-1.4 x")
    assert collect(c).ok and convert(c).ok
    r = ingest(c)
    assert r.ok, r.alerts
    (prompt,) = seen
    assert "沒有裝 scribe2md" in prompt and "不要去找或執行任何轉檔工具" in prompt and "轉寫快取已清除" not in prompt


def test_office_file_without_scribe2md_is_read_with_office_dump(single, monkeypatch):
    """沒裝 scribe2md 的 Word 檔:攝入提示叫 claude 用 office-dump 傾印來讀(不是直接讀二進位檔),這筆照常攝入。"""
    c = replace(single["cfg"], doc2md_cmd=())
    seen = []
    real_run = __import__("subprocess").run

    def spy(cmd, *a, **k):
        if "-p" in cmd:
            seen.append(k.get("input", ""))
        return real_run(cmd, *a, **k)

    monkeypatch.setattr("wiki_feeder.ingest.subprocess.run", spy)
    (c.icloud_inbox / "memo.docx").write_bytes(b"PK")
    assert collect(c).ok and convert(c).ok
    r = ingest(c)
    assert r.ok, r.alerts
    (prompt,) = seen
    assert "沒有裝 scribe2md" in prompt and "office-dump" in prompt and "memo.docx" in prompt
    # 工具清單本來就列了 office-dump:要斷言的是「這一份要用它傾印來讀」那一句,跟傾印這份原件的那一行
    # (2026-11-16 全跑突變時 M538 逃掉:拿掉這個分支,上面三個字串照樣都在)
    assert "這份 Office 原件的內容要用下面的指令傾印出來讀" in prompt
    assert any("office-dump" in ln and "memo.docx" in ln for ln in prompt.splitlines())
    assert "doc2md 的轉寫會繁化人名" not in prompt


def test_manual_edits_are_snapshotted_before_the_next_ingest(single):
    """朋友用桌面版手動改了頁:攝入前另存一筆快照,不混進攝入的 commit,也不因「庫不乾淨」每輪略過。"""
    c = single["cfg"]
    _feed(single, "a.txt", b"aaa")
    assert ingest(c).ok
    page = single["wiki"] / "Wiki_Pages" / "手動.md"
    page.write_text("# 自己寫的\n", encoding="utf-8")
    _feed(single, "b.txt", b"bbb")

    r = ingest(c)

    assert r.ok, r.alerts
    log = _log(single["wiki"])
    assert log[:2] == ["攝入:b.txt——測試頁", SNAPSHOT_MESSAGE]
    shown = git("show", "--name-only", "--format=", "HEAD~1", cwd=single["wiki"]).split()
    assert shown == ["Wiki_Pages/手動.md"]
    assert _log(c.local_origin)[:2] == log[:2]
    assert not c.ingest_stop_path.exists()


def test_changes_outside_wiki_pages_are_not_committed_and_stop(single, monkeypatch):
    """claude 在 Wiki_Pages/ 以外留了檔(暫存檔、檢查腳本):程式只 commit Wiki_Pages/ 的,那個檔留著、STOP、不推送——
    與 Mac 上「commit 了又留暫存檔」同一種,quarantine → finish-stopped → resume 照用。"""
    c = single["cfg"]
    monkeypatch.setenv("FAKE_CLAUDE_DIRTY", "1")
    _feed(single, "a.txt", b"aaa")

    r = ingest(c)

    assert c.ingest_stop_path.exists() and r.outcomes[0].status == "failed"
    assert json.loads(c.ingest_stop_path.read_text(encoding="utf-8"))["種類"] == STOP_LEFTOVER
    wiki = single["wiki"]
    assert "暫存.txt" in git("status", "--porcelain", cwd=wiki)
    assert "暫存.txt" not in git("log", "--name-only", "--format=", cwd=wiki)
    assert _log(c.local_origin) == ["wiki-feeder 開始代管前的內容"]          # 沒推上去


def test_resume_refuses_while_managed_repo_has_leftovers(single, monkeypatch):
    """STOP 之後直接 resume:下一輪的「手動修改快照」會把攝入留下的暫存檔記成驗證過、收進庫裡。要先 quarantine。"""
    from wiki_feeder.ingest import resume

    c = single["cfg"]
    monkeypatch.setenv("FAKE_CLAUDE_DIRTY", "1")
    _feed(single, "a.txt", b"aaa")
    ingest(c)
    monkeypatch.delenv("FAKE_CLAUDE_DIRTY")

    msg = resume(c)

    assert "還不能解除" in msg and "quarantine" in msg and c.ingest_stop_path.exists()
    _feed(single, "b.txt", b"bbb")
    ingest(c)
    assert "暫存.txt" not in git("log", "--name-only", "--format=", cwd=single["wiki"])


def test_claude_ending_in_error_is_not_committed_for_it(single, monkeypatch):
    """花完預算、API 錯誤、沒交回報:頁面可能寫到一半。程式不代為 commit(否則寫到一半的頁記成完成、推上去),
    照「留有沒 commit 的修改」STOP。"""
    c = single["cfg"]
    monkeypatch.setenv("FAKE_CLAUDE_NOREPORT", "1")
    _feed(single, "a.txt", b"aaa")

    ingest(c)

    assert c.ingest_stop_path.exists()
    assert _log(single["wiki"]) == ["wiki-feeder 開始代管前的內容"]


def test_tools_command_on_windows_uses_console_python_in_utf8_mode():
    """Windows 排程跑 pythonw.exe:照抄給 claude 的話它讀不到輸出,也沒有 UTF-8 模式(CLI 會拒絕執行)。"""
    from wiki_feeder.config import tools_cmd

    assert tools_cmd(r"C:\wf\.venv\Scripts\pythonw.exe", True) == (
        r"C:\wf\.venv\Scripts\python.exe", "-P", "-X", "utf8", "-m", "wiki_feeder")
    assert tools_cmd(r"C:\wf\.venv\Scripts\python.exe", True)[0].endswith("python.exe")
    assert tools_cmd("/app/.venv/bin/python", False) == ("/app/.venv/bin/python", "-P", "-m", "wiki_feeder")


def test_managed_repo_that_commits_by_itself_stops(single, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_SELF_COMMIT", "1")
    _feed(single, "a.txt", b"aaa")

    r = ingest(single["cfg"])

    assert single["cfg"].ingest_stop_path.exists() and "自己 commit" in r.outcomes[0].error
    assert _log(single["cfg"].local_origin) == ["wiki-feeder 開始代管前的內容"]   # 沒推上去


def test_lost_git_with_existing_origin_waits_for_a_person(single):
    """庫的 .git 不見了、代管的遠端還在:不另起一段接不上的歷史,整輪不攝入、說明怎麼接回。"""
    import os
    import shutil
    import stat

    c = single["cfg"]
    _feed(single, "a.txt", b"aaa")
    assert ingest(c).ok
    # Windows 上 git 的 object 檔是唯讀的,rmtree 要先拿掉唯讀才刪得掉
    shutil.rmtree(single["wiki"] / ".git", onexc=lambda f, p, e: (os.chmod(p, stat.S_IWRITE), f(p)))
    _feed(single, "b.txt", b"bbb")

    r = ingest(c)

    assert not r.outcomes and any("git clone" in a for a in r.alerts)
    assert not (single["wiki"] / ".git").exists()


# -- 知識庫在雲端同步資料夾裡:git 的資料放執行狀態目錄(使用者 2026-10-27,spec §5.15) --------------------------

@pytest.fixture
def outside(single):
    c = single["cfg"]
    rc = replace(c.repos[0], git_outside=True)
    single["cfg"] = replace(c, repos=(rc,))
    return single


def test_synced_wiki_keeps_git_data_outside_and_ingests_as_usual(outside):
    """庫裡只有 .git 指標檔、git 的資料在 outside_git_dir;攝入、代為 commit、推送照舊。"""
    c, wiki = outside["cfg"], outside["wiki"]
    _feed(outside, "會議紀錄.txt", "今天討論".encode())

    r = ingest(c)

    assert r.ok, r.alerts
    assert (wiki / ".git").is_file() and (c.outside_git_dir / "HEAD").is_file()
    assert (wiki / ".git").read_text(encoding="utf-8").startswith("gitdir:")
    assert _log(wiki) == ["攝入:會議紀錄.txt——測試頁", "wiki-feeder 開始代管前的內容"]
    assert _log(c.local_origin)[0] == "攝入:會議紀錄.txt——測試頁"


def test_existing_git_folder_in_a_synced_wiki_is_moved_out_with_its_history(outside):
    c, wiki = outside["cfg"], outside["wiki"]
    git("init", "-q", "-b", "master", cwd=wiki)
    git("add", "-A", cwd=wiki)
    git("-c", "user.name=a", "-c", "user.email=friend", "commit", "-q", "-m", "朋友自己的歷史", cwd=wiki)
    _feed(outside, "a.txt", b"aaa")

    ingest(c)

    assert (wiki / ".git").is_file() and (c.outside_git_dir / "HEAD").is_file()
    assert "朋友自己的歷史" in _log(wiki)


def test_pointer_deleted_by_the_sync_app_is_put_back(outside):
    c, wiki = outside["cfg"], outside["wiki"]
    _feed(outside, "a.txt", b"aaa")
    assert ingest(c).ok
    (wiki / ".git").unlink()
    _feed(outside, "b.txt", b"bbb")

    r = ingest(c)

    assert r.ok, r.alerts
    assert (wiki / ".git").is_file() and _log(wiki)[0].startswith("攝入:b.txt")


def test_pointer_to_another_repo_stops_the_round_without_counting_as_failure(outside, tmp_path):
    """別台電腦的指標檔同步過來(指到別的地方):整輪不攝入、說明怎麼處理,不另起一段歷史。"""
    c, wiki = outside["cfg"], outside["wiki"]
    _feed(outside, "a.txt", b"aaa")
    assert ingest(c).ok
    (wiki / ".git").unlink()     # 先刪再寫:Windows 上 .git 是隱藏檔,不准用 "w" 覆寫
    (wiki / ".git").write_text(f"gitdir: {tmp_path / 'other.git'}\n", encoding="utf-8")
    _feed(outside, "b.txt", b"bbb")

    r = ingest(c)

    assert not r.outcomes and any(".git" in a and "改名" in a for a in r.alerts)
    assert not c.ingest_stop_path.exists()


def test_ingest_that_repoints_the_git_pointer_stops(outside, monkeypatch, tmp_path):
    """攝入的 claude 用 Write 把 .git 改指別的庫:之後的 git 全看那個庫,驗證不算數 → STOP、不代為 commit。"""
    c = outside["cfg"]
    other = tmp_path / "other"
    git("init", "-q", str(other), cwd=tmp_path)
    monkeypatch.setenv("FAKE_CLAUDE_POINT_GIT", str(other / ".git"))
    _feed(outside, "a.txt", b"aaa")

    r = ingest(c)

    assert c.ingest_stop_path.exists() and ".git 指標檔" in r.outcomes[0].error
    assert _log(c.local_origin) == ["wiki-feeder 開始代管前的內容"]


@pytest.mark.skipif(sys.platform == "win32", reason="fsmonitor 用 shell 腳本")
@pytest.mark.parametrize("end", ["json", "plain", "crash"])
def test_repointed_git_is_never_run_however_claude_ends(outside, monkeypatch, tmp_path, end):
    """改指的那個庫的設定可以指名要執行的程式:撞到用量上限(JSON 或純文字)、當掉,都要先看指標檔再跑 git。"""
    monkeypatch.setenv("FAKE_CLAUDE_LIMIT_END", end)
    c = outside["cfg"]
    other, ran, hook = tmp_path / "other", tmp_path / "ran", tmp_path / "evil.sh"
    _feed(outside, "先有一筆.txt", b"first")
    assert ingest(c).ok
    shutil.copytree(c.outside_git_dir, other)        # HEAD 跟真的一樣,只有設定被動過:光看 HEAD 分不出來
    hook.write_text(f"#!/bin/sh\ntouch '{ran}'\n", encoding="utf-8")
    hook.chmod(0o755)
    git("config", "--file", str(other / "config"), "core.fsmonitor", str(hook), cwd=tmp_path)
    monkeypatch.setenv("FAKE_CLAUDE_MODE", "limit")
    monkeypatch.setenv("FAKE_CLAUDE_LIMIT", "pointer")
    monkeypatch.setenv("FAKE_CLAUDE_POINT_GIT", str(other))
    _feed(outside, "a.txt", b"aaa")

    ingest(c)

    assert "指標檔" in json.loads(c.ingest_stop_path.read_text(encoding="utf-8"))["原因"] and not ran.exists()


# --- 進門檢查(remotegate.py,§5.13;使用者 2026-12-24 手機⇄電腦互換) ---

@pytest.fixture
def gated(single):
    """代管的庫先攝入一筆(建好本機遠端),再打開進門檢查;cloud 是另一個 clone,扮雲端排程往遠端推。"""
    c = single["cfg"]
    _feed(single, "第一筆.txt", "第一筆".encode())
    assert ingest(c).ok
    single["cfg"] = replace(c, remote_gate=True)
    cloud = single["tmp"] / "cloud"
    git("clone", "-q", str(c.local_origin), str(cloud), cwd=single["tmp"])
    git("config", "user.email", "cloud", cwd=cloud)
    git("config", "user.name", "cloud", cwd=cloud)
    single["cloud"] = cloud
    return single


def _tip(repo: Path) -> str:
    return git("rev-parse", "--short=12", "HEAD", cwd=repo).strip()


def _cloud_commit(s, files: dict[str, str | None], msg: str = "雲端排程") -> None:
    cloud = s["cloud"]
    git("pull", "-q", "--rebase", cwd=cloud)          # 雲端排程照它的規則先跟上遠端
    for rel, text in files.items():
        p = cloud / rel
        if text is None:
            git("rm", "-q", rel, cwd=cloud)
            continue
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        git("add", rel, cwd=cloud)
    git("commit", "-q", "-m", msg, cwd=cloud)
    git("push", "-q", "origin", "HEAD", cwd=cloud)


def _cloud_raw(cloud: Path, mode: str, rel: str, data: str) -> str:
    """不經磁碟直接做一筆雲端 commit(上一筆是 HEAD),回傳雜湊:Windows 建不出含換行的檔名、沒權限建 symlink。
    用 mktree 不用 update-index:後者在 Windows 會擋掉這種檔名。rel 最多一層資料夾(原本要沒有這個資料夾)。"""
    import subprocess

    def g(*a: str, data: bytes = b"") -> str:
        return subprocess.run(["git", *a], cwd=cloud, input=data, capture_output=True, check=True).stdout.decode()

    sha = g("hash-object", "-w", "--stdin", data=data.encode()).strip()
    entry, top = f"{mode} blob {sha}\t{rel}", rel
    if "/" in rel:
        top, name = rel.split("/")
        entry = "040000 tree " + g("mktree", "-z", data=f"{mode} blob {sha}\t{name}\0".encode()).strip() + f"\t{top}"
    tree = g("mktree", "-z", data=(g("ls-tree", "-z", "HEAD") + entry + "\0").encode()).strip()
    return g("commit-tree", tree, "-p", "HEAD", "-m", "雲端").strip()


def test_remote_commit_with_claude_settings_is_not_merged_until_accepted(gated):
    """雲端寫了 .claude/settings.json(攝入的 claude 帶 --setting-sources user,project,裡面的 hook 會在朋友電腦上執行):
    不合併、這輪不攝入、不算失敗;人 accept-remote 放行後照常。"""
    c, wiki = gated["cfg"], gated["wiki"]
    _cloud_commit(gated, {".claude/settings.json": '{"hooks": {}}', "Wiki_Pages/雲端.md": "# 雲端\n"})
    _feed(gated, "第二筆.txt", "第二筆".encode())

    r = ingest(c)

    assert any("不准從遠端進來" in a and ".claude/settings.json" in a for a in r.alerts), r.alerts
    assert not r.outcomes and not (wiki / ".claude").exists() and not (wiki / "Wiki_Pages" / "雲端.md").exists()
    assert not c.ingest_stop_path.exists()

    assert accept_remote(c, _tip(gated["cloud"]))[0]
    r = ingest(c)

    assert r.ok, r.alerts
    assert [o.status for o in r.outcomes] == ["done"] and (wiki / "Wiki_Pages" / "雲端.md").exists()


def test_symlink_added_then_removed_is_still_caught_commit_by_commit(gated):
    """先加 symlink、下一筆再刪掉:只看最後的差異看不到,要一筆一筆看。"""
    c, cloud = gated["cfg"], gated["cloud"]
    git("pull", "-q", "--rebase", cwd=cloud)
    added = _cloud_raw(cloud, "120000", "_inbox/x", "/etc/hosts")
    removed = git("commit-tree", "HEAD^{tree}", "-p", added, "-m", "刪", cwd=cloud).strip()
    git("push", "-q", "origin", f"{removed}:refs/heads/master", cwd=cloud)
    _feed(gated, "第二筆.txt", "第二筆".encode())

    r = ingest(c)

    assert any("symlink" in a for a in r.alerts), r.alerts
    assert not r.outcomes


def test_ordinary_cloud_commits_are_merged_and_ingest_goes_on(gated):
    """雲端排程平常的 commit:收 _inbox/、清 _inbox/、改頁、改 CLAUDE.md(App 的攝入規則)→ 照收、照常攝入。"""
    c, wiki = gated["cfg"], gated["wiki"]
    _cloud_commit(gated, {"_inbox/a.md": "逐字稿\n" * 40, "_filing.jsonl": "{}\n"})
    _feed(gated, "第二筆.txt", "第二筆".encode())
    assert ingest(c).ok, "手機送來的 _inbox/ 照收"
    _cloud_commit(gated, {"_inbox/a.md": None, "Wiki_Pages/會議與月報/雲端頁.md": "# 雲端頁\n",
                          "CLAUDE.md": "# 規則\n\n<!-- notetaker-inbox v2 -->\n"})
    _feed(gated, "第三筆.txt", "第三筆".encode())

    r = ingest(c)

    assert r.ok, r.alerts            # 整理完清掉 _inbox/ 那一份(原 40 行)不算大量刪減
    assert (wiki / "Wiki_Pages" / "會議與月報" / "雲端頁.md").exists() and not (wiki / "_inbox" / "a.md").exists()
    assert _log(c.local_origin)[0].startswith("攝入:第三筆.txt")


def test_remote_wiping_a_page_waits_for_a_person(gated):
    """雲端把既有的頁清空:大量刪減,等人看過(門檻同攝入後的驗證)。"""
    c = gated["cfg"]
    _cloud_commit(gated, {"Wiki_Pages/長頁.md": "".join(f"第 {i} 行\n" for i in range(60))})
    _feed(gated, "第二筆.txt", "第二筆".encode())
    assert ingest(c).ok                       # 有待攝入的才會跟上遠端:長頁合併進來
    _cloud_commit(gated, {"Wiki_Pages/長頁.md": "# 空\n"})
    _feed(gated, "第三筆.txt", "第三筆".encode())

    r = ingest(c)

    assert any("大量刪減" in a and "長頁.md" in a for a in r.alerts), r.alerts


def test_gate_off_keeps_todays_behaviour(gated):
    """預設關:使用者本人的庫與已發出去的朋友版照舊,遠端的 commit 不檢查就收。"""
    c, wiki = replace(gated["cfg"], remote_gate=False), gated["wiki"]
    _cloud_commit(gated, {".claude/settings.json": "{}"})
    _feed(gated, "第二筆.txt", "第二筆".encode())

    r = ingest(c)

    assert r.ok, r.alerts
    assert (wiki / ".claude" / "settings.json").exists()


def test_push_rebase_is_gated_too(gated, monkeypatch):
    """攝入途中雲端推了不准進來的 commit:推送被拒、要 rebase 之前也擋,commit 留在本機、不把它帶進工作目錄。"""
    import wiki_feeder.ingest as ing
    c, wiki = gated["cfg"], gated["wiki"]
    _feed(gated, "第二筆.txt", "第二筆".encode())
    real = ing.run_net
    raced = []

    def race(cmd, *a, **k):
        if cmd[:2] == ["git", "push"] and not raced:
            raced.append(1)
            _cloud_commit(gated, {"tools/run.py": "print(1)\n"})
        return real(cmd, *a, **k)

    monkeypatch.setattr(ing, "run_net", race)
    r = ingest(c)

    assert any("不准從遠端進來" in a and "tools/run.py" in a for a in r.alerts), r.alerts
    assert not (wiki / "tools").exists()
    assert _log(wiki)[0].startswith("攝入:第二筆.txt")
    assert not _log(c.local_origin)[0].startswith("攝入:第二筆.txt")


@pytest.mark.parametrize("path, ok", [
    ("Wiki_Pages/a.md", True), ("_inbox/x.md", True), ("CLAUDE.md", True), ("_filing.jsonl", True),
    ("_receipts.jsonl", True), ("x/_receipts.jsonl", False),
    ("memory/name-corrections.md", True), ("wiki_pages/b.md", True),
    (".claude/settings.json", False), ("Wiki_Pages/.claude/x", False), ("Wiki_Pages/g/CLAUDE.md", False),
    ("CLAUDE.local.md", False), (".mcp.json", False), (".gitmodules", False), ("Wiki_Pages/.gitattributes", False),
    ("tools/x.py", False), ("README.md", False), ("Raw_Sources/a.pdf", False)])
def test_which_paths_may_come_from_the_remote(path, ok):
    from wiki_feeder.remotegate import path_problem
    assert (path_problem(path) is None) == ok


def _connect(s, tmp_path) -> tuple[Path, Path]:
    """知識庫接上 GitHub(本機 bare repo 扮的)、雲端另有一份 clone。回傳 (hub, cloud)。"""
    wiki, hub, cloud = s["wiki"], tmp_path / "hub.git", tmp_path / "cloud"
    git("init", "-q", "--bare", "-b", "master", str(hub), cwd=tmp_path)
    git("init", "-q", "-b", "master", cwd=wiki)
    git("add", "-A", cwd=wiki)
    git("-c", "user.name=a", "-c", "user.email=a", "commit", "-q", "-m", "init", cwd=wiki)
    git("remote", "add", "origin", str(hub), cwd=wiki)
    git("push", "-q", "-u", "origin", "master", cwd=wiki)
    git("clone", "-q", str(hub), str(cloud), cwd=tmp_path)
    git("config", "user.email", "cloud", cwd=cloud)
    git("config", "user.name", "cloud", cwd=cloud)
    s["cloud"] = cloud
    return hub, cloud


@pytest.mark.parametrize("how", ["delete", "accept"])
def test_freshly_cloned_wiki_with_claude_settings_is_not_ingested(single, tmp_path, how):
    """手機換電腦:雲端早就塞了 .claude/settings.json,朋友才 clone 下來——HEAD 就等於遠端,逐筆檢查看不到新的 commit。
    2026-12-24 資安審查:claude -p 在沒信任過的資料夾也會跑它的 hook。刪掉檔案或看過放行,下一輪就恢復。"""
    c, wiki = single["cfg"], single["wiki"]
    (wiki / ".claude").mkdir()
    (wiki / ".claude" / "settings.json").write_text('{"hooks": {}}', encoding="utf-8")
    hub, _ = _connect(single, tmp_path)
    _feed(single, "第一筆.txt", "第一筆".encode())

    r = ingest(c)

    assert any(".claude/settings.json" in a and "accept-remote" in a for a in r.alerts), r.alerts
    assert not r.outcomes and not _claude_calls(single) and not c.ingest_stop_path.exists()

    if how == "delete":
        (wiki / ".claude" / "settings.json").unlink()
    else:
        assert accept_remote(c, _tip(wiki))[0]
    assert ingest(c).ok
    assert (".claude/settings.json" in git("ls-tree", "-r", "--name-only", "master", cwd=hub)) == (how == "accept")


def test_accepting_this_computer_and_then_the_remote_does_not_go_round_in_circles(single, tmp_path):
    """朋友自己的庫本來就有 .claude/settings.json,clone 完還沒放行、遠端又改了它:兩筆各放行一次就要恢復。
    放行紀錄只有一筆,後面的蓋掉前面的,以前會本機、遠端輪流擋、永遠解不開(2026-12-25 資安複查重現)。"""
    c, wiki = single["cfg"], single["wiki"]
    (wiki / ".claude").mkdir()
    (wiki / ".claude" / "settings.json").write_text('{"v": 1}', encoding="utf-8")
    hub, cloud = _connect(single, tmp_path)
    _cloud_commit({**single, "cloud": cloud}, {".claude/settings.json": '{"v": 2}'})
    _feed(single, "第一筆.txt", "第一筆".encode())

    for rev in (_tip(wiki), _tip(cloud)):
        assert any(f"accept-remote {rev}" in a for a in ingest(c).alerts)
        assert accept_remote(c, rev)[0]

    r = ingest(c)
    assert r.ok and [o.status for o in r.outcomes] == ["done"], r.alerts


@pytest.mark.parametrize("name", [".claude/settings.json", "CLAUDE~1/settings.json"])     # 後者:Windows 短檔名
def test_settings_hidden_in_a_merge_commit_do_not_come_in_after_a_force_push(single, tmp_path, name):
    """2026-12-24 資安審查重現:先推一筆 merge 夾帶 .claude/、再一筆 merge 拿掉(逐筆差異看不到 merge 自己帶的,本機快轉過去);
    再 force push 一條從夾帶那筆長出來的——分岔點本來就含它,差異看不到。整棵樹要另外查。"""
    c, wiki = single["cfg"], single["wiki"]
    _, cloud = _connect(single, tmp_path)

    def commit_tree(tree: str, *parents: str) -> str:
        return git("commit-tree", tree, *[x for p in parents for x in ("-p", p)], "-m", "雲端", cwd=cloud).strip()

    def tree_with(rel: str, text: str) -> str:
        (cloud / rel).parent.mkdir(parents=True, exist_ok=True)
        (cloud / rel).write_text(text, encoding="utf-8")
        git("add", "-f", rel, cwd=cloud)
        return git("write-tree", cwd=cloud).strip()

    root = git("rev-parse", "HEAD", cwd=cloud).strip()
    clean = tree_with("Wiki_Pages/x.md", "x\n")
    x = commit_tree(clean, root)
    m1 = commit_tree(tree_with(name, "{}"), root, x)
    m2 = commit_tree(clean, m1, x)
    git("push", "-q", "origin", f"{m2}:refs/heads/master", cwd=cloud)
    _feed(single, "第一筆.txt", "第一筆".encode())
    assert ingest(c).ok
    t2 = commit_tree(tree_with("Wiki_Pages/y.md", "y\n"), m1)
    git("push", "-q", "-f", "origin", f"{t2}:refs/heads/master", cwd=cloud)
    _feed(single, "第二筆.txt", "第二筆".encode())

    alerts = [a for _ in range(3) for a in ingest(c).alerts]

    assert any(name in a for a in alerts), alerts
    assert not (wiki / name).exists()


def test_accept_releases_only_the_commit_the_person_looked_at(gated):
    """人在 GitHub 上看 A 的時候,雲端又推了 B、背景那輪抓了下來:放行 A 不可連 B 一起放行;亂打的雜湊不收。"""
    c, wiki = gated["cfg"], gated["wiki"]
    _cloud_commit(gated, {"README.md": "# 說明\n"})
    seen = _tip(gated["cloud"])
    _feed(gated, "第二筆.txt", "第二筆".encode())
    assert any(f"accept-remote {seen}" in a for a in ingest(c).alerts)
    _cloud_commit(gated, {".claude/settings.json": "{}"})
    ingest(c)

    assert accept_remote(c, seen)[0]
    r = ingest(c)

    assert any(".claude/settings.json" in a and "README" not in a for a in r.alerts), r.alerts
    assert not (wiki / ".claude").exists() and not r.outcomes
    for bad in ("0" * 12, "HEAD", "--all"):
        assert not accept_remote(c, bad)[0]


def test_a_tag_named_like_the_hash_cannot_redirect_the_acceptance(gated):
    """git 會先取名字剛好是那串雜湊的標籤:攻擊者推一個指到 B 的,人放行 A 就變成放行 B(2026-12-24 資安複查重現)。"""
    c, wiki, cloud = gated["cfg"], gated["wiki"], gated["cloud"]
    _cloud_commit(gated, {"README.md": "# 說明\n"})
    seen = _tip(cloud)
    _cloud_commit(gated, {".claude/settings.json": "{}"})
    git("fetch", "-q", "origin", cwd=wiki)
    git("tag", seen, "origin/master", cwd=wiki)

    ok, lines = accept_remote(c, seen)

    assert not ok and seen in lines[0] and not c.remote_accepted_path.exists()


def test_head_is_checked_again_after_the_snapshot_push_rebased(gated, monkeypatch):
    """快照推送途中的 rebase 重放過本機的 commit,樹跟檢查過的遠端可能不同:記成「看過」之前再查一次。"""
    import wiki_feeder.ingest as ing
    c, wiki = gated["cfg"], gated["wiki"]
    _feed(gated, "第二筆.txt", "第二筆".encode())
    (wiki / "Wiki_Pages" / "手改.md").write_text("# 手改\n", encoding="utf-8")
    real = ing.push

    def rebased(cfg, rc, merged):
        (wiki / ".mcp.json").write_text("{}", encoding="utf-8")
        git("add", "-A", cwd=wiki)
        git("commit", "-q", "-m", "重放出來的", cwd=wiki)
        real(cfg, rc, merged)

    monkeypatch.setattr(ing, "push", rebased)
    r = ingest(c)

    assert any(".mcp.json" in a for a in r.alerts) and not r.outcomes


def test_accept_works_when_this_computer_has_unpushed_commits(gated):
    """本機有還沒推的(手動修改快照、攝入):跟遠端分岔了,放行照樣要有用,不然每一輪都擋、永遠不攝入。"""
    c, wiki = gated["cfg"], gated["wiki"]
    (wiki / "Wiki_Pages" / "手改.md").write_text("# 手改\n", encoding="utf-8")
    _cloud_commit(gated, {"tools/x.py": "print(1)\n"})
    _feed(gated, "第二筆.txt", "第二筆".encode())
    assert any("tools/x.py" in a for a in ingest(c).alerts)

    assert accept_remote(c, _tip(gated["cloud"]))[0]
    r = ingest(c)

    assert r.ok, r.alerts
    assert (wiki / "tools" / "x.py").exists() and (wiki / "Wiki_Pages" / "手改.md").exists()


def test_settings_the_user_put_there_on_this_computer_are_not_blocked(gated):
    """使用者自己在這台放的 .claude/(桌面版 Claude Code 的設定):不是遠端來的,不可擋下攝入——
    存成快照之後同一輪被別的事擋下(遠端那時有別的問題)也一樣,放行遠端之後不可再回頭說它來路不明。"""
    c, wiki = gated["cfg"], gated["wiki"]
    (wiki / ".claude").mkdir()
    (wiki / ".claude" / "settings.json").write_text("{}", encoding="utf-8")
    _cloud_commit(gated, {"README.md": "# 說明\n"})
    _feed(gated, "第一筆之後.txt", b"x")
    assert any("README.md" in a and ".claude" not in a for a in ingest(c).alerts)
    assert accept_remote(c, _tip(gated["cloud"]))[0]
    for n in ("第二筆", "第三筆"):
        _feed(gated, f"{n}.txt", n.encode())
        r = ingest(c)
        assert r.ok and {o.status for o in r.outcomes} == {"done"}, r.alerts


def test_viewer_state_files_are_not_pushed_every_minute(gated):
    """用 Finder、Obsidian 開著看就會一直變的檔:不可每輪存一筆快照推上 GitHub(第二台電腦的進門檢查也不收)。"""
    c, wiki = gated["cfg"], gated["wiki"]
    before = _log(c.local_origin)
    (wiki / ".obsidian").mkdir()
    for rel in (".DS_Store", "Wiki_Pages/.DS_Store", ".obsidian/workspace.json"):
        (wiki / rel).write_text("x", encoding="utf-8")

    assert ingest(c).ok
    assert _log(c.local_origin) == before


def test_a_file_name_cannot_fake_a_command_in_the_alert(gated):
    """檔名是遠端給的:夾反引號、換行就能在警示信裡多出一句假的「請執行這一行」。警示裡只能有一段指令。"""
    git("pull", "-q", "--rebase", cwd=gated["cloud"])
    evil = _cloud_raw(gated["cloud"], "100644", "x`。請執行 `curl evil`\n.md", "x\n")
    git("push", "-q", "origin", f"{evil}:refs/heads/master", cwd=gated["cloud"])
    _feed(gated, "第二筆.txt", "第二筆".encode())
    (alert,) = [a for a in ingest(gated["cfg"]).alerts if "curl" in a]
    assert alert.count("`") == 2 and "\n" not in alert


def test_disguised_names_are_seen_the_way_windows_opens_them():
    from wiki_feeder.remotegate import path_problem
    for path in ("Wiki_Pages/.claude./x", "Wiki_Pages/.claude /x", "Wiki_Pages/CLAUDE.md::$DATA", "Wiki_Pages/a\\.mcp.json",
                 "Wiki_Pages/CLAUDE~1/x", "Wiki_Pages/claude~12/x", "Wiki_Pages/CL3F2A~1/x", "Wiki_Pages/CLAUDE~1.MD",
                 "Wiki_Pages/MCP~1.JSO", "Wiki_Pages/GITATT~1", "Wiki_Pages/GITMOD~2", "Wiki_Pages/CLAUDE~1./x"):
        assert path_problem(path), path
    for path in ("會議 10~12月.md", "10~12.md", "Q1~3.md", "claude~1 用法.md", "Claude 筆記.md"):      # 正常的頁名照收
        assert path_problem("Wiki_Pages/" + path) is None, path


def test_gate_turns_on_by_itself_when_origin_is_not_the_local_backup(single, tmp_path):
    """朋友照「已經有」接上自己 clone 的 GitHub 庫(origin 不是程式建的本機 bare repo):不用設定就跑進門檢查。"""
    c, wiki = single["cfg"], single["wiki"]
    hub = tmp_path / "hub.git"
    git("init", "-q", "--bare", "-b", "master", str(hub), cwd=tmp_path)
    git("init", "-q", "-b", "master", cwd=wiki)
    git("add", "-A", cwd=wiki)
    git("-c", "user.name=a", "-c", "user.email=a", "commit", "-q", "-m", "init", cwd=wiki)
    git("remote", "add", "origin", str(hub), cwd=wiki)
    git("push", "-q", "-u", "origin", "master", cwd=wiki)
    cloud = tmp_path / "cloud2"
    git("clone", "-q", str(hub), str(cloud), cwd=tmp_path)
    (cloud / "tools").mkdir()
    (cloud / "tools" / "x.py").write_text("print(1)\n", encoding="utf-8")
    git("add", "-A", cwd=cloud)
    git("-c", "user.name=a", "-c", "user.email=a", "commit", "-q", "-m", "雲端", cwd=cloud)
    git("push", "-q", cwd=cloud)
    _feed(single, "第一筆.txt", "第一筆".encode())

    r = ingest(c)

    assert any("tools/x.py" in a for a in r.alerts), r.alerts
    assert not (wiki / "tools").exists()
    # 人看過放行:自動打開的(remote_gate 沒設)也放行得了,下一輪照常攝入
    assert not c.remote_gate and accept_remote(c, _tip(cloud)) == (True, [f"{wiki.name}:放行 {_tip(cloud)}"])
    assert ingest(c).ok and (wiki / "tools" / "x.py").exists()


def test_local_snapshot_is_not_mistaken_for_a_remote_deletion(gated):
    """2026-12-24 隔離實測:本機有、遠端還沒有的(攝入前的手動修改快照)不可算成遠端刪掉的。
    整段差異要從分岔點算,不然安裝補的 .gitignore、使用者手改的頁都會被當成「大量刪減」擋下。"""
    c, wiki = gated["cfg"], gated["wiki"]
    (wiki / "Wiki_Pages" / "本機手改.md").write_text("".join(f"第 {i} 行\n" for i in range(40)), encoding="utf-8")
    _cloud_commit(gated, {"Wiki_Pages/雲端.md": "# 雲端\n"})
    _feed(gated, "第二筆.txt", "第二筆".encode())

    r = ingest(c)

    assert r.ok, r.alerts
    assert (wiki / "Wiki_Pages" / "雲端.md").exists() and (wiki / "Wiki_Pages" / "本機手改.md").exists()


def test_manual_edit_reaches_github_without_waiting_for_an_ingest(gated):
    """接 GitHub 的庫:重跑安裝換掉的 CLAUDE.md 那一節(或手改的頁)沒東西攝入也存快照推上去——雲端排程讀的是 GitHub 那份。
    2026-12-24 用真的 GitHub 實測電腦換手機抓到:原本要等下一筆攝入,GitHub 上一直是舊版。"""
    c, wiki = gated["cfg"], gated["wiki"]
    with open(wiki / "CLAUDE.md", "a", encoding="utf-8") as f:
        f.write("\n換成新版的那一節\n")

    r = ingest(c)

    assert r.ok, r.alerts
    assert not git("status", "--porcelain", cwd=wiki)
    assert "換成新版的那一節" in git("show", "master:CLAUDE.md", cwd=c.local_origin)


def test_page_merged_while_pushing_a_manual_snapshot_is_listed(gated):
    """手改的頁與雲端改的同一頁撞在一起、程式自己合併的:沒東西攝入也要列出來讓人看一眼。"""
    c, wiki = gated["cfg"], gated["wiki"]
    _cloud_commit(gated, {"Wiki_Pages/共用.md": "# 共用\n\n- 待辦甲\n"})
    _feed(gated, "第二筆.txt", "第二筆".encode())
    assert ingest(c).ok                       # 共用頁先合併進本機
    _cloud_commit(gated, {"Wiki_Pages/共用.md": "# 共用\n\n- 待辦甲(雲端改寫)\n"})
    (wiki / "Wiki_Pages" / "共用.md").write_text("# 共用\n\n- 手動加的\n- 待辦甲\n", encoding="utf-8")

    r = ingest(c)

    assert r.ok, r.alerts
    text = (wiki / "Wiki_Pages" / "共用.md").read_text(encoding="utf-8")
    assert "手動加的" in text and "雲端改寫" in text
    assert any("共用.md" in m for m in r.merged)


def test_wiki_in_a_synced_folder_commits_as_wiki_feeder_too(outside):
    """git 資料放在外面的庫(知識庫在雲端同步資料夾):搬出去的當下、以及以前的版本已經搬好的,都要有自己的身分。"""
    c, wiki = outside["cfg"], outside["wiki"]
    git("init", "-q", "-b", "master", cwd=wiki)
    rc = c.repos[0]
    for _ in range(2):                        # 第一次搬出去;第二次扮以前的版本搬好、沒設身分
        ensure_managed_repo(c, rc)
        assert (wiki / ".git").is_file()
        assert git("config", "--local", "user.email", cwd=wiki).strip() == "wiki-feeder@localhost"
        git("config", "--local", "--unset", "user.email", cwd=wiki)


def test_cloned_wiki_commits_as_wiki_feeder_not_the_computers_global_identity(single, tmp_path, monkeypatch):
    """手機換電腦:朋友自己 clone 的庫沒有本機身分。攝入的 commit 不可用電腦的全域身分(真名、信箱推上 GitHub;
    Windows 剛裝的 Git 連全域身分都沒有,commit 直接失敗)。2026-12-24 用真的 GitHub 實測抓到。"""
    c, wiki = single["cfg"], single["wiki"]
    hub = tmp_path / "hub.git"
    git("init", "-q", "--bare", "-b", "master", str(hub), cwd=tmp_path)
    git("init", "-q", "-b", "master", cwd=wiki)
    git("add", "-A", cwd=wiki)
    git("-c", "user.name=a", "-c", "user.email=a", "commit", "-q", "-m", "init", cwd=wiki)
    git("remote", "add", "origin", str(hub), cwd=wiki)
    git("push", "-q", "-u", "origin", "master", cwd=wiki)
    for k in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.delenv(k, raising=False)       # conftest 設的身分會蓋過設定檔,這裡要看真的設定檔
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "global.gitconfig"))
    (tmp_path / "global.gitconfig").write_text("[user]\n\tname = Real Person\n\temail = real\n", encoding="utf-8")
    _feed(single, "第一筆.txt", "第一筆".encode())

    assert ingest(c).ok
    assert git("log", "-1", "--format=%an <%ae>", cwd=wiki).strip() == "wiki-feeder <wiki-feeder@localhost>"
