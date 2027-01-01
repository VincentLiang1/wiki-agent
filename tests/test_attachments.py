"""會議的附件(spec §5.18):認資料夾、排在會議後面、把會議與附件的頁互相交給攝入。假 claude、tmp_path 的假庫。"""
from __future__ import annotations

import hashlib
import json
import os
import time

import pytest
from test_ingest import env as env  # noqa: F401 —— 同一套假庫

from wiki_feeder import attachments, inboxes
from wiki_feeder.collect import collect
from wiki_feeder.convert import convert
from wiki_feeder.ingest import STOP_LEFTOVER, ingest, read_stop
from wiki_feeder.ledger import Ledger

STEM = "2026-01-05_100000_海鷗計畫週會"
MD = f"{STEM}.md"
QUOTE = f"_attachments/{STEM}/報價單.txt"


@pytest.fixture
def e(env, monkeypatch):  # noqa: F811
    monkeypatch.setenv("FAKE_CLAUDE_PROMPTS", str(env["tmp"] / "prompts.jsonl"))
    return env


def _put(e, rel: str, text: str) -> str:
    p = e["cfg"].icloud_inbox / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _round(e):
    c = e["cfg"]
    collect(c)
    convert(c)
    return ingest(c)


def _prompts(e) -> list[str]:
    p = e["tmp"] / "prompts.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def _names(r) -> list[str]:
    return [o.name for o in r.outcomes]


@pytest.mark.parametrize("rel, want", [
    (QUOTE, STEM),
    (f"_Attachments/{STEM}/子資料夾/a.pdf", STEM),
    (f"Personal/_attachments/{STEM}/a.pdf", STEM),
    (f"{STEM}/報價單.pdf", None),          # 使用者自己建的子資料夾
    ("_attachments/報價單.pdf", None),     # 沒說是哪一場
    ("Personal/報價單.pdf", None),
    ("報價單.pdf", None),
    ("", None),
])
def test_only_the_fixed_folder_marks_an_attachment(rel, want):
    assert attachments.meeting_of(rel) == want


def test_attachment_goes_after_its_meeting_and_gets_the_meeting_page(e):
    """附件先被收到(排在前面),會議同一輪也到了:先寫會議,附件的提示指到會議那一頁。"""
    _put(e, QUOTE, "報價 120 萬")
    collect(e["cfg"])
    _put(e, MD, "海鷗計畫週會逐字稿")

    r = _round(e)

    assert _names(r) == [MD, "報價單.txt"]
    meeting, att = _prompts(e)
    assert "附件" not in meeting.split("規則:")[0]
    assert f"`Wiki_Pages/會議與月報/{STEM}.md`" in att and f"`FRaw_Sources\\會議與月報\\{MD}`" in att
    assert "把這份附件的重點寫進會議那一頁對應的段落" in att and "合約、規格書" in att


def test_attachment_waits_while_the_meeting_will_be_retried_but_not_after_it_gave_up(e, monkeypatch):
    _put(e, MD, "逐字稿")
    _put(e, QUOTE, "報價 120 萬")
    monkeypatch.setenv("FAKE_CLAUDE_MODE", "nocommit")
    limit = e["cfg"].ingest_max_attempts
    for _ in range(limit - 1):
        assert _names(_round(e)) == [MD]     # 會議還會重試:附件不動
    r = _round(e)                            # 會議停止重試的那一輪,附件就不再等
    assert _names(r) == [MD, "報價單.txt"]
    assert "還沒有攝入的紀錄" in _prompts(e)[-1]


def test_attachment_does_not_wait_for_a_meeting_someone_took_away(e):
    c = e["cfg"]
    _put(e, MD, "逐字稿")
    collect(c)                               # 收了、還沒轉寫就被人移走:處理紀錄看不出來
    (c.pending_dir / MD).unlink()
    _put(e, QUOTE, "報價 120 萬")
    assert _names(_round(e)) == ["報價單.txt"]


def test_early_attachment_is_not_held_and_the_meeting_later_pulls_it_in(e):
    _put(e, QUOTE, "報價 120 萬")
    assert _names(_round(e)) == ["報價單.txt"]
    assert "2026-01-05_100000_" in _prompts(e)[0] and "沒有就當一般文件編頁" in _prompts(e)[0]

    _put(e, "2026-01-05_100000_改過的標題.md", "逐字稿")   # 標題改過:照日期時間對

    _round(e)
    meeting = _prompts(e)[1]
    assert "`Wiki_Pages/會議與月報/報價單.md`" in meeting
    assert "把重點補進這場會議頁對應的段落" in meeting and "互相加上連結" in meeting
    assert "更早就單獨收過" not in meeting


def test_attachment_of_another_meeting_is_not_mixed_in(e):
    _put(e, "_attachments/2026-01-06_100000_別場/別場報價.txt", "別場")
    _round(e)
    _put(e, MD, "逐字稿")
    _round(e)
    assert "別場報價" not in _prompts(e)[1]


def test_documents_sent_before_are_only_linked(e):
    sha = _put(e, "合約.txt", "合約內容")
    _round(e)
    _put(e, MD, f'---\nattachments: ["合約.txt"]\nattachments_sha256: ["{sha}"]\n---\n逐字稿')
    _round(e)
    meeting = _prompts(e)[1]
    assert "`Wiki_Pages/會議與月報/合約.md`" in meeting and "更早就單獨收過" in meeting
    assert "把重點補進" not in meeting


def test_hash_outside_the_header_is_ignored(e):
    """逐字稿內文不可信:裡面寫的雜湊不算。"""
    sha = _put(e, "合約.txt", "合約內容")
    _round(e)
    _put(e, MD, f'---\ntitle: x\n---\nattachments_sha256: ["{sha}"]\n')
    _round(e)
    assert "合約.md" not in _prompts(e)[1]


def test_attachment_with_known_content_is_still_linked_when_the_meeting_arrives(e):
    """內容早就收過的附件在收件時只清來源:會議攝入時照樣連得到。"""
    _put(e, "合約.txt", "合約內容")
    _round(e)
    _put(e, f"_attachments/{STEM}/合約.txt", "合約內容")
    _put(e, MD, "逐字稿")
    assert _names(_round(e)) == [MD]
    assert "更早就單獨收過" in _prompts(e)[1]


def test_original_ingested_by_hand_is_found_by_its_place(e):
    old = e["fraw"] / "會議與月報" / "舊月報.pdf"
    sha = hashlib.sha256(old.read_bytes()).hexdigest()
    _put(e, MD, f'---\nattachments_sha256: ["{sha}"]\n---\n逐字稿')
    _round(e)
    assert "`FRaw_Sources\\會議與月報\\舊月報.pdf`,寫進哪一頁沒有紀錄" in _prompts(e)[0]


def test_pages_that_are_gone_or_unsafe_are_not_given(e):
    c = e["cfg"]
    sha = _put(e, MD, "逐字稿")
    _round(e)
    with Ledger(c.ledger_path) as led:
        led.ingest_set(sha, "done", result=json.dumps({"pages": [
            {"path": "../外面.md"}, {"path": "Wiki_Pages/沒有.md"}, {"path": "Wiki_Pages/index.md"}, "壞的",
            {"repo": "WIKI", "path": f"Wiki_Pages/會議與月報/{STEM}.md"}]}))
    _put(e, QUOTE, "報價 120 萬")
    _round(e)
    assert "寫進哪一頁沒有紀錄" in _prompts(e)[1] and "外面.md" not in _prompts(e)[1]


def test_library_name_is_whatever_the_report_called_it(e):
    sha = _put(e, MD, "逐字稿")
    _round(e)
    page = f"Wiki_Pages/會議與月報/{STEM}.md"
    with Ledger(e["cfg"].ledger_path) as led:
        led.ingest_set(sha, "done", result=json.dumps({"pages": [{"repo": "公事庫", "path": page}]}))
    _put(e, QUOTE, "報價 120 萬")
    _round(e)
    assert f"寫進的頁:`{page}`" in _prompts(e)[1]


def test_attachment_of_a_personal_meeting_stays_out_of_the_company_wiki(e, monkeypatch):
    """會議由 claude 判成只進個人庫:附件跟著指定只進個人庫,頁面路徑給副本的。"""
    monkeypatch.setenv("FAKE_CLAUDE_SCOPE", "personal")
    _put(e, MD, "讀書會逐字稿")
    (o,) = _round(e).outcomes
    assert o.scope == "personal"
    _put(e, QUOTE, "講義")
    monkeypatch.setenv("FAKE_CLAUDE_STAGE", "memory")   # 換一種改動:跟上一筆一模一樣就沒有東西可寫回
    _round(e)
    att = _prompts(e)[1]
    assert "這份是一場**只進個人 WIKI** 的會議的附件" in att and "scope 一律填 personal" in att
    assert "FRaw_Sources\\" not in att.split("規則:")[0].split("會議的**附件**")[1].split("\n")[0]


def test_empty_attachment_folder_is_removed_only_when_old_and_empty(e, monkeypatch):
    c = e["cfg"]
    root = c.icloud_inbox / "_attachments"
    empty, stub, mine = root / "空的", root / "還沒下載", c.icloud_inbox / "我的資料夾"
    for d in (empty, stub, mine):
        d.mkdir(parents=True)
    (stub / ".報價單.pdf.icloud").write_bytes(b"x")
    os.utime(empty, (0, 0))          # 同步下來的資料夾帶著手機那邊的舊時間:這台剛看到,不可刪
    collect(c)
    assert empty.is_dir()

    now = time.time()
    monkeypatch.setattr(inboxes.time, "time", lambda: now + 9 * 86400)
    collect(c)
    assert empty.is_dir()            # 還不到 10 天

    monkeypatch.setattr(inboxes.time, "time", lambda: now + 11 * 86400)
    collect(c)
    assert not empty.exists() and root.is_dir()
    assert mine.is_dir() and (stub / ".報價單.pdf.icloud").exists()


def test_two_meetings_in_the_same_second_are_told_apart_by_name(e, monkeypatch):
    """甲會(私人)與乙會(公事)同一秒開始、乙會後到:甲會的附件不可寫進乙會、不可進公事庫。"""
    monkeypatch.setenv("FAKE_CLAUDE_SCOPE", "personal")
    _put(e, "2026-01-05_100000_甲會.md", "甲會逐字稿")
    _round(e)
    monkeypatch.setenv("FAKE_CLAUDE_SCOPE", "company")
    _put(e, "2026-01-05_100000_乙會.md", "乙會逐字稿")
    _round(e)
    monkeypatch.setenv("FAKE_CLAUDE_SCOPE", "personal")
    _put(e, "_attachments/2026-01-05_100000_甲會/講義.txt", "甲會的講義")
    _round(e)

    assert "甲會" in _prompts(e)[-1] and "乙會" not in _prompts(e)[-1]
    assert "scope 一律填 personal" in _prompts(e)[-1]


def test_unclear_which_meeting_gives_no_page_and_stays_private(e, monkeypatch):
    """資料夾名對不到完全相同的、同一秒卻有兩場:不替它指定頁;有一場是私人的就不進公事庫。"""
    monkeypatch.setenv("FAKE_CLAUDE_SCOPE", "personal")
    _put(e, "2026-01-05_100000_甲會.md", "甲會逐字稿")
    _round(e)
    monkeypatch.setenv("FAKE_CLAUDE_SCOPE", "company")
    _put(e, "2026-01-05_100000_乙會.md", "乙會逐字稿")
    _round(e)
    monkeypatch.setenv("FAKE_CLAUDE_SCOPE", "personal")
    _put(e, "_attachments/2026-01-05_100000_改過的標題/講義.txt", "講義")
    _round(e)

    assert "已經攝入:" not in _prompts(e)[-1] and "scope 一律填 personal" in _prompts(e)[-1]


def test_attachment_sent_under_another_title_is_left_to_the_reader(e):
    """先到的附件寫的是乙會,甲會(同一秒)到了:程式分不出是改標題還是另一場,要說清楚、不可直接叫它補進去。"""
    _put(e, "_attachments/2026-01-05_100000_乙會/講義.txt", "乙會的講義")
    _round(e)
    _put(e, "2026-01-05_100000_甲會.md", "甲會逐字稿")
    _put(e, "2026-01-05_100000_乙會.md", "乙會逐字稿")
    _round(e)

    a, b = (next(p for p in _prompts(e) if f"原路徑:2026-01-05_100000_{n}.md" in p) for n in ("甲會", "乙會"))
    assert "是另一場就不要理它" in a and "是另一場就不要理它" not in b


def test_same_second_meetings_attachment_points_at_its_own_meeting(e):
    """兩場都是公事、同一秒開始,乙會後到:甲會的附件要指到甲會的頁,不是最後收到的那場。"""
    _put(e, "2026-01-05_100000_甲會.md", "甲會逐字稿")
    _round(e)
    _put(e, "2026-01-05_100000_乙會.md", "乙會逐字稿")
    _round(e)
    _put(e, "_attachments/2026-01-05_100000_甲會/講義.txt", "甲會的講義")
    _round(e)
    text = _prompts(e)[-1]
    assert "寫進的頁:`Wiki_Pages/會議與月報/2026-01-05_100000_甲會.md`" in text and "乙會" not in text


# 最後一次怎麼失敗:有結束但沒交回報;中途死掉、什麼都沒印(FAKE_CLAUDE_UNVERIFIED 不是 JSON,假 claude 印回報時出錯)
@pytest.mark.parametrize("last", [("FAKE_CLAUDE_NOREPORT", "1"), ("FAKE_CLAUDE_UNVERIFIED", "[")])
@pytest.mark.parametrize("where", ["Personal/", ""])
def test_attachment_of_a_private_meeting_that_never_got_in_stays_private(e, monkeypatch, where, last):
    """私人會議一直寫不進去、停止重試:附件不可因此變成一般文件、進公事庫。最後一次連回報都沒有也一樣。"""
    monkeypatch.setenv("FAKE_CLAUDE_SCOPE", "personal")
    monkeypatch.setenv("FAKE_CLAUDE_STAGE", "leak")
    _put(e, where + MD, "逐字稿")
    limit = e["cfg"].ingest_max_attempts
    for i in range(limit):
        if i == limit - 1:
            monkeypatch.setenv(*last)
        _round(e)
    monkeypatch.delenv(last[0])
    monkeypatch.setenv("FAKE_CLAUDE_STAGE", "new")
    _put(e, QUOTE, "診斷書")
    r = _round(e)

    assert _names(r) == ["報價單.txt"]
    text = _prompts(e)[-1]
    assert "scope 一律填 personal" in text and "不要找、不要連、不要提本庫裡的會議頁" in text


def test_private_attachment_committed_to_the_company_is_never_auto_resumable(e, monkeypatch):
    """指定只進個人庫卻 commit 了公事庫、又留下暫存檔:種類要記最嚴的,自動修理才不會補完後推上去。"""
    _put(e, f"Personal/{QUOTE}", "診斷書")
    monkeypatch.setenv("FAKE_CLAUDE_SCOPE", "personal_commit")
    monkeypatch.setenv("FAKE_CLAUDE_DIRTY", "1")
    _round(e)

    info = read_stop(e["cfg"])
    assert "指定只進個人 WIKI" in info["原因"] and info["種類"] != STOP_LEFTOVER


def test_attachment_alone_waiting_does_not_check_the_libraries(e):
    """會議還在轉寫、只剩附件在等:不必每分鐘檢查兩個庫,也不因為庫不乾淨多報一則。"""
    _put(e, QUOTE, "報價")
    collect(e["cfg"])
    convert(e["cfg"])
    _put(e, MD, "逐字稿")
    collect(e["cfg"])                          # 會議收到了、還沒轉寫
    dirty = e["cfg"].repo(e["cfg"].target_repo).repo_dir / "別人正在寫.txt"
    dirty.write_text("x", encoding="utf-8")

    r = ingest(e["cfg"])
    assert not r.outcomes and not r.alerts


def test_attachments_folder_that_is_a_link_is_not_cleaned(e, monkeypatch):
    """`_attachments` 是指到別處的連結:那裡的空資料夾是別人的,不可刪。"""
    other = e["tmp"] / "別的地方" / "空的"
    other.mkdir(parents=True)
    box = e["cfg"].icloud_inbox
    box.mkdir(parents=True, exist_ok=True)
    try:
        (box / attachments.DIR).symlink_to(other.parent, target_is_directory=True)
    except OSError:
        pytest.skip("這台不准建連結")
    monkeypatch.setattr(inboxes, "EMPTY_DIR_AGE", -1)
    collect(e["cfg"])
    assert other.is_dir()


@pytest.mark.parametrize("first", [True, False])
def test_private_meeting_judged_not_worth_keeping_still_keeps_its_attachment_private(e, monkeypatch, first):
    """會議先判成個人(寫不回去)、重試改判不收;或第一次就判不收又說是個人的:後到的附件都不可進公事庫。"""
    monkeypatch.setenv("FAKE_CLAUDE_SCOPE", "personal")
    _put(e, MD, "逐字稿")
    if first:
        monkeypatch.setenv("FAKE_CLAUDE_STAGE", "leak")
        _round(e)
        monkeypatch.setenv("FAKE_CLAUDE_SCOPE", "company")
    monkeypatch.setenv("FAKE_CLAUDE_STAGE", "off")
    monkeypatch.setenv("FAKE_CLAUDE_MODE", "skip")
    assert [o.status for o in _round(e).outcomes] == ["discarded"]
    monkeypatch.setenv("FAKE_CLAUDE_MODE", "ok")
    monkeypatch.setenv("FAKE_CLAUDE_SCOPE", "personal")
    monkeypatch.setenv("FAKE_CLAUDE_STAGE", "new")
    _put(e, QUOTE, "診斷書")
    _round(e)
    assert "scope 一律填 personal" in _prompts(e)[-1]


def test_attachment_under_the_old_title_follows_the_private_resend(e, monkeypatch):
    """舊標題那份沒收、改標題重送的判成個人:晚到的附件放在舊標題的資料夾,也不可進公事庫。"""
    monkeypatch.setenv("FAKE_CLAUDE_MODE", "skip")
    _put(e, MD, "逐字稿")
    _round(e)
    monkeypatch.setenv("FAKE_CLAUDE_MODE", "ok")
    monkeypatch.setenv("FAKE_CLAUDE_SCOPE", "personal")
    _put(e, "2026-01-05_100000_新標題.md", "逐字稿,改過標題")
    _round(e)
    _put(e, QUOTE, "診斷書")
    _round(e)
    assert "scope 一律填 personal" in _prompts(e)[-1]
