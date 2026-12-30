"""收件紀錄 `_receipts.jsonl`(receipts.py,spec §5.16):手機送來的檔寫進哪幾頁。全部在 tmp_path 的假庫。"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import replace
from pathlib import Path

import pytest
from conftest import git
from test_ingest import _diverge, _feed, _remote_log, env  # noqa: F401 —— env 是 fixture
from test_single_repo import single  # noqa: F401 —— fixture

from wiki_feeder import receipts
from wiki_feeder.collect import collect
from wiki_feeder.config import CONFIG_FILE, Config
from wiki_feeder.convert import convert
from wiki_feeder.ingest import IngestError, finish_stopped, ingest, quarantine, resume
from wiki_feeder.ledger import Ledger


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _rows(repo: Path) -> list[dict]:
    p = repo / receipts.FILE
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


@pytest.fixture
def on(env):  # noqa: F811
    env["off"], env["cfg"] = env["cfg"], replace(env["cfg"], receipts=True)
    env["wiki"] = env["cfg"].repos[1].repo_dir
    return env


def test_switched_off_writes_nothing(env):  # noqa: F811
    _feed(env, "a.txt", b"aaa")
    assert ingest(env["cfg"]).ok
    assert not (env["fwiki"] / receipts.FILE).exists() and not (env["cfg"].state_dir / receipts.PENDING_FILE).exists()


def test_friend_records_only_once_the_wiki_is_on_github(single, tmp_path):  # noqa: F811
    """朋友版:只在本機的庫不寫(手機從 GitHub 讀,寫了沒人看);之後接上 GitHub,以前的那時才補。"""
    from test_single_repo import _feed as feed
    c = replace(single["cfg"], receipts=True)
    assert Config.from_file(c.state_dir / CONFIG_FILE, c.state_dir).receipts is True
    feed(single, "舊.txt", b"old1")
    assert ingest(c).ok and ingest(c).ok
    assert not (single["wiki"] / receipts.FILE).exists() and not (c.state_dir / receipts.CHECKED_FILE).exists()
    hub = tmp_path / "hub.git"
    git("clone", "-q", "--bare", str(c.local_origin), str(hub), cwd=tmp_path)
    git("remote", "set-url", "origin", str(hub), cwd=single["wiki"])
    feed(single, "新.txt", b"new1")
    assert ingest(c).ok
    assert {r["sha256"] for r in _rows(single["wiki"]) if "sha256" in r} == {_sha(b"old1"), _sha(b"new1")}
    assert git("show", f"master:{receipts.FILE}", cwd=hub) == (single["wiki"] / receipts.FILE).read_text(encoding="utf-8")


def test_phone_file_gets_one_line_with_original_sha_and_pages(on):
    """收件當下的 sha256、這次寫進的頁;跟筆記一起推上去;摘要的 commit 只列筆記那一個。"""
    _feed(on, "a.txt", b"aaa")
    r = ingest(on["cfg"])
    assert r.ok and [c["subject"] for c in r.outcomes[0].commits] == ["docs(ingest): a"]
    (row,) = _rows(on["fwiki"])
    assert row["sha256"] == _sha(b"aaa") and row["pages"] == ["Wiki_Pages/會議與月報/a.md"] and set(row) == {"sha256", "pages", "at"}
    assert git("show", f"master:{receipts.FILE}", cwd=on["f_remote"]) == (on["fwiki"] / receipts.FILE).read_text(encoding="utf-8")
    assert not _rows(on["wiki"])                    # 個人庫沒寫頁就沒有
    before = _remote_log(on["f_remote"])
    assert ingest(on["cfg"]).ok and _remote_log(on["f_remote"]) == before      # 之後每輪都不再 commit


def test_company_and_onedrive_files_are_not_recorded(on):
    c = replace(on["cfg"], onedrive_inbox=on["tmp"] / "onedrive" / "_WikiBox")
    (c.onedrive_inbox / "b.txt").write_bytes(b"bbb")
    assert collect(c).ok and convert(c).ok and ingest(c).ok
    assert not (on["fwiki"] / receipts.FILE).exists()


def test_personal_only_file_is_recorded_in_the_personal_repo(on, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_SCOPE", "personal")
    _feed(on, "p.txt", b"ppp")
    assert ingest(on["cfg"]).ok
    (row,) = _rows(on["wiki"])
    assert row["sha256"] == _sha(b"ppp") and row["pages"] and not _rows(on["fwiki"])
    assert all((on["wiki"] / p).is_file() for p in row["pages"])


def test_only_pages_the_commit_really_changed_and_never_the_index(on):
    rc = on["cfg"].repos[0]
    before = git("rev-parse", "HEAD", cwd=on["fwiki"]).strip()
    for rel in ("Wiki_Pages/g/a.md", "Wiki_Pages/g/順手改.md", "Wiki_Pages/g/README.md", "Wiki_Pages/index.md", "memory/x.md"):
        (on["fwiki"] / rel).parent.mkdir(parents=True, exist_ok=True)
        (on["fwiki"] / rel).write_text("x", encoding="utf-8")
    git("add", "-A", cwd=on["fwiki"])
    git("commit", "-q", "-m", "x", cwd=on["fwiki"])
    said = [{"path": "Wiki_Pages\\g\\a.md"}, {"path": "Wiki_Pages/g/沒有這頁.md"}, {"path": "Wiki_Pages/index.md"}]
    assert receipts.changed_pages(rc, before, said) == ["Wiki_Pages/g/a.md"]
    assert sorted(receipts.changed_pages(rc, before, [])) == sorted(["Wiki_Pages/g/a.md", "Wiki_Pages/g/順手改.md"])


def test_the_page_that_gained_most_lines_comes_first(on):
    """手機照 pages 的順序列:主要的那頁(加最多行)在最上面,一樣多的照路徑順序;檔名是中文也算得對。
    刪很多行、只加一行的不算主要(2026-12-29:字母序把只補一行連結的頁排在新建的那頁前面)。"""
    repo, rc = on["fwiki"], on["cfg"].repos[0]

    def write(name: str, lines: int) -> None:
        (repo / "Wiki_Pages/g").mkdir(parents=True, exist_ok=True)
        (repo / f"Wiki_Pages/g/{name}.md").write_text("".join(f"{name}{i}\n" for i in range(lines)), encoding="utf-8")

    write("a刪很多", 50)
    git("add", "-A", cwd=repo)
    git("commit", "-q", "-m", "x", cwd=repo)
    before = git("rev-parse", "HEAD", cwd=repo).strip()
    (repo / "Wiki_Pages/g/a刪很多.md").write_text("改成一行\n", encoding="utf-8")
    for name, n in (("b", 9), ("c", 1), ("主要", 91)):
        write(name, n)
    (repo / "Wiki_Pages/g/怪檔.md").write_bytes(b"\0\0")       # git 當成二進位,行數寫 `-`
    (repo / "Wiki_Pages/g/d.md").write_bytes("中文內容\n".encode("big5"))      # 不是 UTF-8:整筆紀錄不可因此寫不成
    git("add", "-A", cwd=repo)
    git("commit", "-q", "-m", "y", cwd=repo)
    want = [f"Wiki_Pages/g/{n}.md" for n in ("主要", "b", "a刪很多", "c", "d", "怪檔")]
    assert receipts.changed_pages(rc, before, []) == want
    assert receipts.changed_pages(rc, before, [{"path": p} for p in sorted(want)]) == want


LINKS = ["- [主要](主要.md) — 進階：這次新建的那場", "- ★ [g/主要](../g/主要.md#一節) — 對比：同一件事", "- [主要](主要.md)",
         "- [Main](main.md) - further: a later meeting", "- [主要](主要.md) — 进阶：后来那场"]
CONTENT = ["- **12/23 年末展望會**改到下午,見[主要](主要.md)", "- [主要](主要.md) 決定改用新合約,金額 30 萬", "一段新的內文"]


@pytest.mark.parametrize("line, listed", [(x, False) for x in LINKS] + [(x, True) for x in CONTENT])
def test_pages_that_only_gained_a_related_link_come_last(on, line, listed):
    """只補了相關連結的頁也列、排最後;條列內文夾連結的是內容、照行數排。檔名含 [ ] 的不會連別頁(a1)的改動一起算。"""
    repo, rc = on["fwiki"], on["cfg"].repos[0]
    g = repo / "Wiki_Pages/g"
    g.mkdir(parents=True, exist_ok=True)
    (g / "a[1].md").write_text("# a\n\n更新日期：2026-12-01\n\n內文\n", encoding="utf-8")
    git("add", "-A", cwd=repo)
    git("commit", "-q", "-m", "x", cwd=repo)
    before = git("rev-parse", "HEAD", cwd=repo).strip()
    (g / "a[1].md").write_text(f"# a\n\n更新日期：2026-12-29\n\n內文\n\n## 相關頁面\n\n{line}\n", encoding="utf-8")
    (g / "主要.md").write_text("主要\n" * 30, encoding="utf-8")
    (g / "a1.md").write_text("新的一頁\n", encoding="utf-8")
    git("add", "-A", cwd=repo)
    git("commit", "-q", "-m", "y", cwd=repo)
    rest = ["Wiki_Pages/g/a[1].md", "Wiki_Pages/g/a1.md"]
    assert receipts.changed_pages(rc, before, []) == ["Wiki_Pages/g/主要.md", *(rest if listed else rest[::-1])]


def test_all_links_keeps_the_order_and_deleted_text_counts_as_content(on):
    """每一頁都只有連結:照行數排;刪掉一段內文的是改了內容,排前面。"""
    repo, rc = on["fwiki"], on["cfg"].repos[0]
    g = repo / "Wiki_Pages/g"
    g.mkdir(parents=True, exist_ok=True)
    for n in "ab":
        (g / f"{n}.md").write_text("一段內文\n", encoding="utf-8")
    git("add", "-A", cwd=repo)
    git("commit", "-q", "-m", "x", cwd=repo)
    before = git("rev-parse", "HEAD", cwd=repo).strip()
    (g / "a.md").write_text("一段內文\n- [x](x.md)\n", encoding="utf-8")
    (g / "b.md").write_text("一段內文\n- [x](x.md)\n- [y](y.md)\n", encoding="utf-8")
    git("commit", "-q", "-am", "y", cwd=repo)
    assert receipts.changed_pages(rc, before, []) == ["Wiki_Pages/g/b.md", "Wiki_Pages/g/a.md"]
    (g / "a.md").write_text("- [x](x.md)\n", encoding="utf-8")
    git("commit", "-q", "-am", "z", cwd=repo)
    assert receipts.changed_pages(rc, before, []) == ["Wiki_Pages/g/a.md", "Wiki_Pages/g/b.md"]


def test_a_page_with_only_links_never_outranks_the_edited_one(on):
    """補了五行連結的頁比只改一行金額的那頁加得多:它排最後,主要的是改了內容的那頁。特製的超長行很快就看完。"""
    repo, rc = on["fwiki"], on["cfg"].repos[0]
    g = repo / "Wiki_Pages/g"
    g.mkdir(parents=True, exist_ok=True)
    for n in ("主要", "旁邊", "長行"):
        (g / f"{n}.md").write_text("金額 100\n", encoding="utf-8")
    git("add", "-A", cwd=repo)
    git("commit", "-q", "-m", "x", cwd=repo)
    before = git("rev-parse", "HEAD", cwd=repo).strip()
    (g / "主要.md").write_text("金額 200\n", encoding="utf-8")
    (g / "旁邊.md").write_text("金額 100\n" + "".join(f"- [x](x{i}.md)\n" for i in range(5)), encoding="utf-8")
    (g / "怪檔.md").write_bytes(b"\0\0")            # 二進位的看不出改了什麼:當成改了內容
    git("add", "-A", cwd=repo)
    (g / "長行.md").write_text("金額 100\n- [a](" + ".md#" * 60000 + "\n", encoding="utf-8")
    git("commit", "-q", "-am", "y", cwd=repo)
    began = time.monotonic()
    assert receipts.changed_pages(rc, before, []) == [f"Wiki_Pages/g/{n}.md" for n in ("主要", "長行", "怪檔", "旁邊")]
    assert time.monotonic() - began < 5


def test_failed_write_does_not_fail_the_ingest_and_is_retried(on, monkeypatch):
    """紀錄寫不成:那筆照樣完成、庫回到乾淨(不然下一輪整輪不攝入),下一輪補上、不重複。"""
    import wiki_feeder.ingest as ing
    real = ing.git

    def broken(repo, *a, **k):
        if a[:1] == ("commit",):
            raise IngestError("index.lock")
        return real(repo, *a, **k)
    _feed(on, "a.txt", b"aaa")
    monkeypatch.setattr(ing, "git", broken)
    r = ingest(on["cfg"])
    assert r.ok and r.outcomes[0].status == "done"
    assert not git("status", "--porcelain", cwd=on["fwiki"]) and not _rows(on["fwiki"])
    monkeypatch.setattr(ing, "git", real)
    assert ingest(on["cfg"]).ok and [x["sha256"] for x in _rows(on["fwiki"])] == [_sha(b"aaa")]
    assert receipts.FILE in git("ls-tree", "--name-only", "master", cwd=on["f_remote"])


def test_stopped_item_finished_by_hand_only_queues_until_resume(on, monkeypatch):
    """STOP 期間多一個 commit,自動解除就不成立:補完時只排著,resume 之後那一輪才寫。"""
    c = on["cfg"]
    monkeypatch.setenv("FAKE_CLAUDE_MODE", "dirty")
    _feed(on, "s.txt", b"sss")
    assert ingest(c).outcomes[0].error.startswith("STOP:")
    monkeypatch.delenv("FAKE_CLAUDE_MODE")
    quarantine(c, "暫存.txt")
    head = git("rev-parse", "HEAD", cwd=on["fwiki"])
    finish_stopped(c, "s.txt")
    assert git("rev-parse", "HEAD", cwd=on["fwiki"]) == head and not _rows(on["fwiki"])
    resume(c)
    assert ingest(c).ok
    assert [x["sha256"] for x in _rows(on["fwiki"])] == [_sha(b"sss")]


def test_unverified_commit_blocks_the_write(on):
    """本機有沒驗證過的 commit:寫紀錄會把它一起記成已驗證、推上主線,所以不寫。"""
    c, rc = on["cfg"], on["cfg"].repos[0]
    (on["fwiki"] / "x.md").write_text("x", encoding="utf-8")
    git("add", "-A", cwd=on["fwiki"])
    git("commit", "-q", "-m", "別人的", cwd=on["fwiki"])
    with pytest.raises(IngestError):
        receipts._commit(c, rc, ["{}"], "m")
    assert not (on["fwiki"] / receipts.FILE).exists() and not c.verified_heads_path.exists()


MEETING = """---
source_file: "{name}.wav"
recorded_at: "2026-12-09T14:04:14+08:00"
---

## 會議逐字稿 — {name}

{body}
"""


@pytest.mark.parametrize("how, linked", [("same", True), ("other_words", False), ("other_time", False),
                                         ("page_gone", False), ("first_unknown", False), ("company", False)])
def test_renamed_and_sent_again_links_to_the_first_ones_pages(on, monkeypatch, how, linked):
    """App 改標題再送一次、被判為重複:用後一份的 sha256 記一行,頁照第一份的。
    內容有一點不同、找不到第一份寫進哪幾頁、不是手機送的,都不記(寧可點不到,不可點到別場)。"""
    c = on["cfg"]
    first, again = (MEETING.format(name=n, body="甲:開始。").encode() for n in ("連線控管", "資安暨資訊會議"))
    if how == "other_words":
        again = again.replace("開始".encode(), "結束".encode())
    if how == "other_time":
        again = again.replace(b"14:04:14", b"15:04:14")
    _feed({**on, "cfg": on["off"]} if how == "first_unknown" else on, "a.md", first)
    assert ingest(on["off"] if how == "first_unknown" else c).ok
    if how == "first_unknown":
        (on["fwiki"] / receipts.FILE).write_text('{"backfilled":"x"}\n', encoding="utf-8")
    if how == "page_gone":
        git("mv", "Wiki_Pages/會議與月報/a.md", "Wiki_Pages/會議與月報/改名.md", cwd=on["fwiki"])
    if how in ("first_unknown", "page_gone"):
        git("add", "-A", cwd=on["fwiki"])
        git("commit", "-q", "-m", "x", cwd=on["fwiki"])
        git("push", "-q", "origin", "HEAD", cwd=on["fwiki"])
    monkeypatch.setenv("FAKE_CLAUDE_MODE", "skip")
    if how == "company":
        monkeypatch.setattr(Ledger, "item_source", lambda *_: "FUTURES")
    _feed(on, "b.md", again)
    r = ingest(c)
    assert r.outcomes[0].status == "discarded" and not r.alerts, r.alerts
    rows = [x for x in _rows(on["fwiki"]) if x.get("sha256") == _sha(again)]
    assert [x["pages"] for x in rows] == ([["Wiki_Pages/會議與月報/a.md"]] if linked else [])
    if linked:
        assert _sha(again) in git("show", f"master:{receipts.FILE}", cwd=on["f_remote"])
        n = len(_rows(on["fwiki"]))
        assert ingest(c).ok and len(_rows(on["fwiki"])) == n


# -- 寫到一半、有人同時在用(2026-12-27 程式審查、資安審查重現) ------------------------------

def _queued(on, *repos: str) -> None:
    rows = [{"repo": k, "row": {"sha256": _sha(k.encode()), "pages": ["Wiki_Pages/x.md"], "at": "2026-12-27T08:00:00+08:00"}}
            for k in repos]
    on["cfg"].state_dir.mkdir(parents=True, exist_ok=True)
    (on["cfg"].state_dir / receipts.PENDING_FILE).write_text(json.dumps(rows), encoding="utf-8")


def _hook_git(monkeypatch, cmd: str, before=None, after=None):
    """在程式跑某個 git 子命令的前後插一件事。"""
    import wiki_feeder.ingest as ing
    real = ing.git

    def spy(repo, *a, **k):
        if a[:1] == (cmd,) and before:
            before()
        out = real(repo, *a, **k)
        if a[:1] == (cmd,) and after:
            after()
        return out
    monkeypatch.setattr(ing, "git", spy)
    return lambda: monkeypatch.setattr(ing, "git", real)


def test_locked_index_during_commit_recovers_next_round(on, monkeypatch):
    """別的 git 正好占著 index.lock:commit 與還原都失敗。鎖放掉之後下一輪自己收拾、照常攝入新檔。"""
    lock = on["fwiki"] / ".git" / "index.lock"
    _feed(on, "a.txt", b"aaa")
    undo = _hook_git(monkeypatch, "add", after=lambda: lock.write_text(""))
    assert ingest(on["cfg"]).outcomes[0].status == "done"
    undo()
    lock.unlink()
    assert git("status", "--porcelain", cwd=on["fwiki"])            # 真的留下半成品,才驗得到收拾
    _feed(on, "b.txt", b"bbb")
    r = ingest(on["cfg"])
    assert r.ok and r.outcomes[0].status == "done", r.alerts
    assert {x["sha256"] for x in _rows(on["fwiki"])} == {_sha(b"aaa"), _sha(b"bbb")}
    assert not git("status", "--porcelain", cwd=on["fwiki"])


@pytest.mark.parametrize("cmd", ["add", "commit"])
def test_killed_half_way_recovers_next_round(on, monkeypatch, cmd):
    """補寫時關機:add 之後(留下沒 commit 的檔)、commit 之後(沒記已驗證)都不可以讓攝入停住等人。"""
    def die():
        raise KeyboardInterrupt
    _queued(on, "company")
    undo = _hook_git(monkeypatch, cmd, after=die)
    with pytest.raises(KeyboardInterrupt):
        ingest(on["cfg"])
    undo()
    _feed(on, "b.txt", b"bbb")
    r = ingest(on["cfg"])
    assert r.ok and r.outcomes[0].status == "done" and not on["cfg"].ingest_stop_path.exists(), r.alerts
    assert sorted(x["sha256"] for x in _rows(on["fwiki"])) == sorted([_sha(b"company"), _sha(b"bbb")])     # 不重複
    assert git("show", f"master:{receipts.FILE}", cwd=on["f_remote"])


def test_someone_elses_staged_file_is_not_swept_in(on, monkeypatch):
    """檢查乾淨之後別人才 git add 的半成品,不可進收件紀錄那個 commit。"""
    def other():
        (on["fwiki"] / "user.md").write_text("寫到一半", encoding="utf-8")
        git("add", "user.md", cwd=on["fwiki"])
    _hook_git(monkeypatch, "add", before=other)
    receipts._commit(on["cfg"], on["cfg"].repos[0], ["{}"], "m")
    assert git("show", "--name-only", "--format=", "HEAD", cwd=on["fwiki"]).split() == [receipts.FILE]
    assert git("status", "--porcelain", cwd=on["fwiki"]).split() == ["A", "user.md"]


def test_someone_elses_commit_in_between_is_not_approved(on, monkeypatch):
    """檢查之後別人剛好 commit:不可以連它一起記成已驗證、推上主線。"""
    def other():
        (on["fwiki"] / "user.md").write_text("別人的", encoding="utf-8")
        git("add", "user.md", cwd=on["fwiki"])
        git("commit", "-q", "-m", "別人的", cwd=on["fwiki"])
    _hook_git(monkeypatch, "add", before=other)
    with pytest.raises(IngestError):
        receipts._commit(on["cfg"], on["cfg"].repos[0], ["{}"], "m")
    assert not on["cfg"].verified_heads_path.exists()


def test_ignored_by_the_repo_is_still_written(on):
    """庫的 .gitignore 是遠端來的:寫了這個檔名也要加得進去。"""
    (on["fwiki"] / ".gitignore").write_text(receipts.FILE + "\n", encoding="utf-8")
    git("add", "-A", cwd=on["fwiki"])
    git("commit", "-q", "-m", "ignore", cwd=on["fwiki"])
    git("push", "-q", "origin", "HEAD", cwd=on["fwiki"])
    _feed(on, "a.txt", b"aaa")
    assert ingest(on["cfg"]).ok and [x["sha256"] for x in _rows(on["fwiki"])] == [_sha(b"aaa")]


def test_only_repos_this_item_committed_to_are_written_right_away(on, monkeypatch):
    """別的庫排著的留給每輪最後那一步(它會自己推):當場寫了沒推,下一筆 STOP 就不能自動解除。"""
    _queued(on, "personal")
    monkeypatch.setattr(receipts, "catch_up", lambda *a: [])
    _feed(on, "a.txt", b"aaa")
    assert ingest(on["cfg"]).ok
    assert _rows(on["fwiki"]) and not _rows(on["wiki"])


def test_page_list_failure_still_queues_the_reported_pages(on, monkeypatch):
    """查 commit 改了哪些頁時 git 出錯:用回報裡真的存在的頁,不然這筆永遠沒有紀錄。"""
    def broken(*a):
        raise IngestError("git diff")
    monkeypatch.setattr(receipts, "changed_pages", broken)
    _feed(on, "a.txt", b"aaa")
    assert ingest(on["cfg"]).ok
    assert [x["pages"] for x in _rows(on["fwiki"])] == [["Wiki_Pages/會議與月報/a.md"]]


@pytest.mark.parametrize("bad", ["link", "big"])
def test_not_a_plain_file_or_too_big_is_never_read_and_alerts_after_a_day(on, monkeypatch, bad):
    """遠端來的檔不可信:連結(會讀到庫外)、太大的不讀不寫;排了一天還寫不進去要寄信,文字每輪一樣。"""
    f = on["fwiki"] / receipts.FILE
    if bad == "link":
        (on["tmp"] / "庫外.txt").write_text("{}", encoding="utf-8")
        try:
            f.symlink_to(on["tmp"] / "庫外.txt")
        except OSError:
            pytest.skip("這台不准建立連結(Windows 沒開開發人員模式)")
    else:
        monkeypatch.setattr(receipts, "MAX_BYTES", 10)
        f.write_text('{"sha256":"ab"}\n', encoding="utf-8")
    git("add", "-A", cwd=on["fwiki"])
    git("commit", "-q", "-m", "x", cwd=on["fwiki"])
    git("push", "-q", "origin", "HEAD", cwd=on["fwiki"])
    with pytest.raises(OSError):
        receipts.read(on["fwiki"])
    _feed(on, "a.txt", b"aaa")
    assert ingest(on["cfg"]).ok                                     # 攝入照常;還不到一天不吵
    _queued(on, "company")
    p = on["cfg"].state_dir / receipts.PENDING_FILE
    p.write_text(p.read_text(encoding="utf-8").replace("2026-12-27", "2026-12-01"), encoding="utf-8")
    first, second = ingest(on["cfg"]).alerts, ingest(on["cfg"]).alerts
    assert first == second and len(first) == 1 and receipts.FILE in first[0]


def _old(on, *names: str) -> None:
    """開關打開之前收過、攝入過的檔。"""
    for n in names:
        _feed({**on, "cfg": on["off"]}, n, n.encode())
        assert ingest(on["off"]).ok


def test_old_files_are_added_once_and_never_again(on):
    """以前的補一次:內容與記號同一個 commit;之後每輪、換一台(狀態全新)都不再補。"""
    _old(on, "a.txt", "b.txt")
    n = len(_remote_log(on["f_remote"]))
    assert ingest(on["cfg"]).ok
    *rows, mark = _rows(on["fwiki"])
    assert {r["sha256"]: r["pages"] for r in rows} == {_sha(b"a.txt"): ["Wiki_Pages/會議與月報/a.md"],
                                                       _sha(b"b.txt"): ["Wiki_Pages/會議與月報/b.md"]}
    assert set(mark) == {"backfilled"} and len(_remote_log(on["f_remote"])) == n + 1
    (on["cfg"].state_dir / receipts.CHECKED_FILE).unlink(missing_ok=True)
    _old(on, "c.txt")          # 有記號了:這台還有沒補到的也不再補(兩台都收過檔時,只補先做的那台)
    text = (on["fwiki"] / receipts.FILE).read_text(encoding="utf-8")
    assert ingest(on["cfg"]).ok and ingest(on["cfg"]).ok
    assert (on["fwiki"] / receipts.FILE).read_text(encoding="utf-8") == text


def test_nothing_old_is_remembered_only_on_this_computer(on, monkeypatch):
    """新電腦帳本是空的:記號寫進庫的話,真正有紀錄的那台就補不了。"""
    assert ingest(on["cfg"]).ok
    assert not (on["fwiki"] / receipts.FILE).exists() and len(_remote_log(on["f_remote"])) == 1
    monkeypatch.setattr(receipts, "old_rows", lambda *a: pytest.fail("查過就不再查"))
    assert ingest(on["cfg"]).ok


def test_old_pages_are_found_by_whole_path_or_a_unique_name(on):
    """`2.pdf` 不可認成 `12.pdf`;檔名在原件樹裡有兩份就不靠檔名認。"""
    _old(on, "2.txt", "同名.txt", "改過路徑.txt")
    pages, fraw = on["fwiki"] / "Wiki_Pages" / "會議與月報", on["fraw"]
    (fraw / "戰略與治理" / "同名.txt").write_bytes("別份".encode())
    (pages / "2.md").write_text("來源:`FRaw_Sources\\會議與月報\\12.txt`、`12.txt`", encoding="utf-8")
    (pages / "同名.md").write_text("來源:`FRaw_Sources\\舊群組\\同名.txt`", encoding="utf-8")
    (pages / "改過路徑.md").write_text("來源:`FRaw_Sources\\舊群組\\改過路徑.txt`", encoding="utf-8")
    with Ledger(on["cfg"].ledger_path) as led:
        led.refresh_raw_index((fraw,), on["cfg"].raw_skip_dirs)
        rows = receipts.old_rows(on["cfg"], on["cfg"].repos[0], led)
    assert [r["pages"] for r in rows] == [["Wiki_Pages/會議與月報/改過路徑.md"]]


def test_both_computers_appending_is_merged(on):
    a, b, base = '{"sha256":"a"}\n', '{"sha256":"b"}\n', '{"sha256":"0"}\n'
    _diverge(on, receipts.FILE, base, lambda t: t + a, lambda t: t + b)
    assert not any("待人處理" in x for x in ingest(on["cfg"]).alerts)
    assert git("show", f"master:{receipts.FILE}", cwd=on["f_remote"]) == base + a + b


def test_both_computers_creating_the_file_is_merged(on):
    """兩台同時第一次寫:沒有共同的舊版,也要兩邊都留、不等人。"""
    from wiki_feeder.ingest import mark_verified
    c, other = on["cfg"], on["tmp"] / "other"
    git("clone", "-q", str(on["f_remote"]), str(other), cwd=on["tmp"])
    for repo, text in ((other, '{"sha256":"a"}\n'), (on["fwiki"], '{"sha256":"b"}\n')):
        (repo / receipts.FILE).write_text(text, encoding="utf-8")
        git("add", "-A", cwd=repo)
        git("commit", "-q", "-m", "x", cwd=repo)
    git("push", "-q", "origin", "master", cwd=other)
    mark_verified(c, c.repos[0])
    assert not any("待人處理" in x for x in ingest(c).alerts)
    assert git("show", f"master:{receipts.FILE}", cwd=on["f_remote"]) == '{"sha256":"a"}\n{"sha256":"b"}\n'


def test_reader_skips_bad_lines_and_a_missing_newline_is_repaired(on):
    c, rc = on["cfg"], on["cfg"].repos[0]
    (on["fwiki"] / receipts.FILE).write_text('壞行\n[]\n{"x":1}\n{"sha256":"0"}', encoding="utf-8")
    assert receipts.read(on["fwiki"]) == ([{"sha256": "0"}], False)
    git("add", "-A", cwd=on["fwiki"])
    git("commit", "-q", "-m", "x", cwd=on["fwiki"])
    git("push", "-q", "origin", "master", cwd=on["fwiki"])
    receipts._commit(c, rc, ['{"backfilled":"t"}'], "m")
    assert receipts.read(on["fwiki"]) == ([{"sha256": "0"}], True)


def test_reader_survives_a_deeply_nested_line(tmp_path):
    """一行上萬個 `[` 會讓 json 丟 RecursionError:只跳過那一行。"""
    (tmp_path / receipts.FILE).write_text("[" * 100_000 + '\n{"sha256":"ab","pages":[],"at":"x"}\n', encoding="utf-8")
    assert [r["sha256"] for r in receipts.read(tmp_path)[0]] == ["ab"]


@pytest.mark.parametrize("bad", [1, None, ["x"], "Wiki_Pages/\\\\host\\share\\a.md", "Wiki_Pages/C:/a.md",
                                 "Wiki_Pages/../../a.md", "/etc/a.md"])
def test_page_paths_from_the_remote_file_are_checked_before_touching_the_disk(on, monkeypatch, bad):
    """收件紀錄跟著 git 從遠端來:Windows 上查一個 `\\\\主機\\…` 在不在就會連出去;一行壞資料也不可讓整個功能失效。"""
    rc, touched = on["cfg"].repos[0], []
    monkeypatch.setattr(Path, "is_file", lambda self: touched.append(self) or True)
    assert receipts._exists(rc, bad) is False and not touched
    assert receipts._exists(rc, "Wiki_Pages/會議與月報/a.md") and touched


def test_impossible_page_names_are_just_not_there(on):
    assert not receipts._exists(on["cfg"].repos[0], f"Wiki_Pages/{'長' * 2000}.md")
    assert not receipts._exists(on["cfg"].repos[0], "Wiki_Pages/\ud800.md")


def test_one_bad_line_does_not_stop_the_link(on, monkeypatch):
    c = on["cfg"]
    first, again = (MEETING.format(name=n, body="甲:開始。").encode() for n in ("連線控管", "資安暨資訊會議"))
    _feed(on, "a.md", first)
    assert ingest(c).ok
    f = on["fwiki"] / receipts.FILE
    rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()]
    for x in rows:
        if x.get("sha256") == _sha(first):
            x["pages"] = [1, *x["pages"]]
    rows.insert(0, {"sha256": "\\ud800", "pages": ["Wiki_Pages/會議與月報/a.md"], "at": "x"})
    f.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows).replace("\\\\ud800", "\\ud800"), encoding="utf-8")
    git("add", "-A", cwd=on["fwiki"])
    git("commit", "-q", "-m", "x", cwd=on["fwiki"])
    git("push", "-q", "origin", "HEAD", cwd=on["fwiki"])
    monkeypatch.setenv("FAKE_CLAUDE_MODE", "skip")
    _feed(on, "b.md", again)
    ingest(c)
    assert [x["pages"] for x in _rows(on["fwiki"]) if x.get("sha256") == _sha(again)] == [["Wiki_Pages/會議與月報/a.md"]]
