"""知識庫規則異動提醒(rulewatch.py,使用者 2026-12-06):兩庫 CLAUDE.md 有新 commit,在下一封摘要信提醒一次。

2026-12-06 個人庫規則改成每次攝入畫 SVG,回填只收 .md,判成純個人的那筆連三次被退回才被發現。
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from conftest import git

from wiki_feeder import rulewatch
from wiki_feeder.config import Config, RepoConfig
from wiki_feeder.ingest import IngestReport, ingest, post_summary


def _lib(tmp_path: Path, name: str) -> tuple[Path, Path]:
    """(工作目錄, 別人推送用的另一份 clone):本機那份只 fetch、不動,像沒有待攝入檔時的常駐程式。"""
    remote = tmp_path / f"{name}.git"
    git("init", "--bare", "-q", "-b", "master", str(remote), cwd=tmp_path)
    other = tmp_path / f"{name}-other"
    git("clone", "-q", str(remote), str(other), cwd=tmp_path)
    git("checkout", "-q", "-b", "master", cwd=other)
    (other / "CLAUDE.md").write_text("# 規則\n", encoding="utf-8")
    (other / "Wiki_Pages").mkdir()
    (other / "Wiki_Pages" / "index.md").write_text("# index\n", encoding="utf-8")
    git("add", "-A", cwd=other)
    git("commit", "-q", "-m", "init", cwd=other)
    git("push", "-q", "origin", "master", cwd=other)
    mine = tmp_path / name
    git("clone", "-q", str(remote), str(mine), cwd=tmp_path)
    return mine, other


def _push(other: Path, rel: str, text: str, msg: str) -> None:
    p = other / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    git("add", "-A", cwd=other)
    git("commit", "-q", "-m", msg, cwd=other)
    git("push", "-q", "origin", "master", cwd=other)


def _cfg(tmp_path: Path) -> tuple[Config, Path, Path]:
    fwiki, f_other = _lib(tmp_path, "FWIKI")
    wiki, w_other = _lib(tmp_path, "WIKI")
    inbox = tmp_path / "iCloud" / "_WikiBox"
    inbox.mkdir(parents=True)
    raw, fraw = tmp_path / "Raw_Sources", tmp_path / "FRaw_Sources"
    for r in (raw, fraw):
        (r / "_待處理").mkdir(parents=True)
    c = Config(pending_dir=raw / "_待處理", state_dir=tmp_path / "state", icloud_inbox=inbox, onedrive_inbox=None,
               futures=None, raw_roots=(raw, fraw),
               repos=(RepoConfig("company", "公事庫", fwiki, fraw, ""), RepoConfig("personal", "個人庫", wiki, raw, "")),
               rules_watch=True)
    c.state_dir.mkdir()
    return c, f_other, w_other


def test_a_rule_change_is_mentioned_once_in_the_next_summary(tmp_path):
    c, f_other, w_other = _cfg(tmp_path)
    rulewatch.check(c, 1000)                      # 第一次只記基準
    assert rulewatch.pending(c) == {}
    _push(w_other, "CLAUDE.md", "# 規則\n每次攝入畫 SVG\n", "docs(claude): 攝入畫 SVG")
    _push(w_other, "Wiki_Pages/index.md", "# index\n- 新頁\n", "攝入:不相干")
    rulewatch.check(c, 1000 + rulewatch.CHECK_EVERY - 1)   # 還沒到時間:不 fetch
    assert rulewatch.pending(c) == {}
    rulewatch.check(c, 1000 + rulewatch.CHECK_EVERY)
    got = rulewatch.pending(c)
    assert list(got) == ["personal"] and len(got["personal"]) == 1 and "攝入畫 SVG" in got["personal"][0]
    # 本機工作目錄沒被動到(只 fetch):有沒 commit 的修改、別人正在改都不受影響
    assert "SVG" not in (c.repo(c.backfill_repo).repo_dir / "CLAUDE.md").read_text(encoding="utf-8")

    post_summary(c, IngestReport())
    post_summary(c, IngestReport())
    text = next(c.summaries_dir.iterdir()).read_text(encoding="utf-8")
    assert text.count("知識庫規則異動") == 1 and "個人庫 WIKI 的 CLAUDE.md 改了" in text
    assert "攝入:不相干" not in text
    assert rulewatch.pending(c) == {}


def test_subfolder_claude_md_counts_too(tmp_path):
    c, f_other, _ = _cfg(tmp_path)
    rulewatch.check(c, 0)
    _push(f_other, "Wiki_Pages/財務/CLAUDE.md", "# 子規則\n", "docs: 財務群組子規則")
    rulewatch.check(c, rulewatch.CHECK_EVERY)
    assert "財務群組子規則" in rulewatch.pending(c)["company"][0]


def test_a_rules_change_alone_sends_a_mail_without_the_alarm(tmp_path, monkeypatch):
    """沒有待攝入的檔也寄:要在下一筆撞上新規則之前就讓人知道;主旨不加 🚨、不寫「警示」。"""
    c, f_other, _ = _cfg(tmp_path)
    c = replace(c, mail_from="feeder", mail_to="me")
    sent: list[str] = []
    monkeypatch.setattr("wiki_feeder.notify.send", lambda cfg, subject, body: sent.append(subject))
    monkeypatch.setattr(rulewatch, "CHECK_EVERY", 0)
    ingest(c)                                     # 第一次:只記基準、不寄
    assert sent == []
    _push(f_other, "CLAUDE.md", "# 規則\n圖一律畫 SVG\n", "docs(claude): 圖一律畫 SVG")
    ingest(c)
    assert len(sent) == 1 and "知識庫規則異動" in sent[0] and "🚨" not in sent[0]
    ingest(c)                                     # 提過了:不再寄
    assert len(sent) == 1


def test_mail_failure_keeps_it_for_the_next_one(tmp_path, monkeypatch):
    from wiki_feeder.notify import MailError
    c, f_other, _ = _cfg(tmp_path)
    c = replace(c, mail_from="feeder", mail_to="me")
    rulewatch.check(c, 0)
    _push(f_other, "CLAUDE.md", "# 新規則\n", "docs(claude): 新規則")
    rulewatch.check(c, rulewatch.CHECK_EVERY)

    def boom(*a, **k):
        raise MailError("寄不出去")
    monkeypatch.setattr("wiki_feeder.notify.send", boom)
    post_summary(c, IngestReport())
    assert rulewatch.pending(c)


def test_friends_never_get_it(tmp_path):
    c, f_other, _ = _cfg(tmp_path)
    c = replace(c, rules_watch=False)
    rulewatch.check(c, 0)
    _push(f_other, "CLAUDE.md", "# 新規則\n", "docs: 新規則")
    rulewatch.check(c, rulewatch.CHECK_EVERY)
    assert rulewatch.pending(c) == {}
    assert not c.rules_watch_path.exists()


def test_fetch_failure_is_quiet(tmp_path):
    c, _, _ = _cfg(tmp_path)
    git("remote", "set-url", "origin", str(tmp_path / "沒有這個.git"), cwd=c.repo(c.target_repo).repo_dir)
    rulewatch.check(c, 0)
    assert rulewatch.pending(c) == {}
