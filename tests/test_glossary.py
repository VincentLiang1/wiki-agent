"""名詞對照表(glossary.py,spec §5.14):知識庫的名詞校正 → 手機用的 name-corrections.json。

全部在 tmp_path:假的庫、假的同步資料夾,絕不碰真的 iCloud 雲碟。
"""
from __future__ import annotations

import json
import os
import random
import time
from dataclasses import replace
from pathlib import Path

import pytest
from conftest import git
from test_single_repo import _cloud_commit, _feed, gated, single  # noqa: F401 —— 朋友版的 fixture

from wiki_feeder import glossary
from wiki_feeder.config import Config, ConfigError, RepoConfig
from wiki_feeder.ingest import IngestReport, _prompt, ingest, post_summary

SYNC_DIR = "_ScribeSync"   # 安裝程式建議的 scribe2md 同步資料夾名;朋友自己選、寫進設定檔

TABLE = """# 名詞校正

| 聽錯的寫法 | 正確寫法 | 分組 |
| --- | --- | --- |
| 王曉名、王小明 | 王筱明 | |
| 林大 | 林達 | |
| 林大 | 林達 | 業務週會 |
| Jon Smyth, John Smith | Jon Smith | |
| 張三丰 | 張珊? | |
"""


def _entries(doc: dict, group: str | None = None) -> dict[str, list[str]]:
    es = doc["common"] if group is None else doc["groups"][group]
    return {e["right"]: e["wrong"] for e in es}


def test_table_skips_header_and_unsure_rows_and_two_char_common():
    """朋友的表格:表頭(下一行是分隔列)與分隔列不算;正確寫法帶問號的不收;兩個字的中文只在分組裡收。"""
    skipped: list[str] = []
    common, groups = glossary.parse_table(TABLE, skipped)
    doc = {"common": glossary.to_entries(common), "groups": {k: glossary.to_entries(v) for k, v in groups.items()}}
    assert _entries(doc) == {"王筱明": ["王小明", "王曉名"], "Jon Smith": ["John Smith", "Jon Smyth"]}
    assert _entries(doc, "業務週會") == {"林達": ["林大"]}
    assert "聽錯的寫法" not in json.dumps(doc, ensure_ascii=False)
    assert any("張珊?" in s for s in skipped) and any("林大" in s for s in skipped)


def test_table_header_in_any_language():
    """表頭寫英文也一樣(只看欄位位置)。"""
    text = "| Misheard | Correct | Group |\n|:--|:--:|--:|\n| Acme Corp | Akme Corp | |\n"
    common, groups = glossary.parse_table(text, [])
    assert common == {"Akme Corp": {"Acme Corp"}} and groups == {}


def _fwiki(tmp_path: Path) -> Path:
    repo = tmp_path / "公事庫"
    (repo / "memory").mkdir(parents=True)
    (repo / glossary.FWIKI_MEMORY).write_text(
        "# 語音辨識誤譯\n\n"
        "- 人名:「王曉名」「王小明」＝**王筱明**;「林大」＝**林達**\n"
        "- 業務週會 0824 逐字稿判讀:「林大」＝**林達**;「陳某」＝**陳茂（疑）**\n", encoding="utf-8")
    pages = repo / "Wiki_Pages" / "會議"
    pages.mkdir(parents=True)
    (pages / "研發例會-2026-10-01.md").write_text(
        "# 研發例會\n\n## 名詞與人名校正\n\n| 逐字稿音 | 判讀 | 依據 |\n| --- | --- | --- |\n| 黃小 | **黃筱** | 名單 |\n\n"
        "## 其他\n\n「亂寫」＝**不該收**\n", encoding="utf-8")
    (pages / "面談-2026-10-02.md").write_text(
        "# 面談\n\n## 名詞校正\n\n周杰倫／周傑倫＝**周潔倫**;趙一＝**趙依**\n", encoding="utf-8")
    return repo


def test_fwiki_memory_pages_and_rules(tmp_path):
    """公事庫的寫法:memory 檔(通用不收兩字)、`- 系列 MMDD` 開頭的分組、整理頁「名詞與人名校正」一節;
    分組規則 merge／toCommon,沒列到的新分組回報出來。"""
    repo = _fwiki(tmp_path)
    rules = tmp_path / "rules.json"
    rules.write_text(json.dumps({"merge": {"例會": ["研發例會"]}, "toCommon": ["面談"]}, ensure_ascii=False),
                     encoding="utf-8")
    doc, skipped, unruled = glossary.build(repo, True, rules)
    assert _entries(doc) == {"王筱明": ["王小明", "王曉名"], "周潔倫": ["周傑倫", "周杰倫"]}
    assert sorted(doc["groups"]) == ["例會", "業務週會"]
    assert _entries(doc, "例會") == {"黃筱": ["黃小"]}
    assert _entries(doc, "業務週會") == {"林達": ["林大"]}
    assert unruled == ["業務週會"]
    assert "不該收" not in json.dumps(doc, ensure_ascii=False)
    assert any("陳茂" in s for s in skipped)   # 帶「疑」的不收


def test_fwiki_table_replaces_the_old_file_but_keeps_pages_and_rules(tmp_path):
    """公事庫換成表格以後(使用者 2026-12-30:「舊的以後就不要維護，改維護新的」):只讀新表,舊檔還在也不讀——
    在新表刪掉的更正不可從舊檔跑回來;整理頁那一節與分組規則照舊。直接寫併好的組名不算沒列到的新分組。"""
    repo = _fwiki(tmp_path)
    (repo / glossary.TABLE_FILE).write_text(
        "# 名詞校正\n\n| 聽錯的寫法 | 正確寫法 | 分組 |\n| --- | --- | --- |\n| 陳大名、陳大明 | 陳達明 | |\n"
        "| 林大 | 林達 | 業務週會 |\n| 何大 | 何達 | 週會 |\n| 吳大 | 吳達 | 面談 |\n", encoding="utf-8")
    rules = tmp_path / "rules.json"
    rules.write_text(json.dumps({"merge": {"週會": ["業務週會"]}, "toCommon": ["面談"]}, ensure_ascii=False),
                     encoding="utf-8")
    doc, skipped, unruled = glossary.build(repo, True, rules)
    assert _entries(doc) == {"陳達明": ["陳大名", "陳大明"], "周潔倫": ["周傑倫", "周杰倫"]}
    assert _entries(doc, "週會") == {"林達": ["林大"], "何達": ["何大"]}
    assert _entries(doc, "研發例會") == {"黃筱": ["黃小"]}
    assert unruled == ["研發例會"]
    assert any("吳大" in s for s in skipped)       # 併進通用:兩個字的不收


def test_fwiki_switching_to_the_table_is_noticed_without_a_commit(tmp_path):
    """新表一出現、之後每次改(還沒 commit 也算)下一輪就重產;舊檔再改不必理會。"""
    out = tmp_path / SYNC_DIR
    out.mkdir()
    c = replace(_cfg(tmp_path, out), glossary_fwiki=True)
    memory = c.repos[0].repo_dir / "memory"
    (memory / "name-corrections.md").unlink()
    (memory / "asr-name-corrections.md").write_text("- 人名:「王小明」＝**王筱明**\n", encoding="utf-8")

    def rights() -> list[str]:
        assert glossary.refresh(c) == []
        return [e["right"] for e in json.loads(_out_file(out).read_text(encoding="utf-8"))["common"]]

    assert rights() == ["王筱明"]
    (memory / "name-corrections.md").write_text("| a | b | c |\n|---|---|---|\n| 陳大明 | 陳達明 | |\n", encoding="utf-8")
    assert rights() == ["陳達明"]
    (memory / "name-corrections.md").write_text("| a | b | c |\n|---|---|---|\n| 陳大明 | 陳達銘先生 | |\n",
                                                encoding="utf-8")
    assert rights() == ["陳達銘先生"]


def test_fwiki_before_drops_later_pages(tmp_path):
    """評測用的 --before:那天以後的整理頁不算(會前不可能有的對照)。"""
    doc, _, _ = glossary.build(_fwiki(tmp_path), True, None, before="2026-10-01")
    assert "研發例會" not in doc["groups"]


def test_write_keeps_shape_and_skips_unchanged(tmp_path):
    """手機的 NameCorrections 解得開的形狀;內容沒變不重寫(不吵 iCloud),寫的時候先寫「.」開頭的暫存名。"""
    doc = {"common": [{"wrong": ["王小明"], "right": "王筱明"}], "groups": {}}
    assert glossary.write(tmp_path, doc)
    out = tmp_path / glossary.OUT_NAME
    data = json.loads(out.read_text(encoding="utf-8"))
    assert set(data) == {"common", "groups", "generatedAt"}
    os.utime(out, (1, 1))
    assert not glossary.write(tmp_path, doc)
    assert out.stat().st_mtime == 1
    assert not (tmp_path / ("." + glossary.OUT_NAME)).exists()


def _cfg(tmp_path: Path, out: Path) -> Config:
    repo = tmp_path / "wiki"
    (repo / "memory").mkdir(parents=True)
    (repo / glossary.TABLE_FILE).write_text(TABLE, encoding="utf-8")
    git("init", "-q", cwd=repo)
    git("add", "-A", cwd=repo)
    git("commit", "-q", "-m", "x", cwd=repo)
    inbox = tmp_path / "iCloud" / "_WikiBox"
    inbox.mkdir(parents=True)
    return Config(pending_dir=tmp_path / "raw" / "_Inbox", state_dir=tmp_path / "state", icloud_inbox=inbox,
                  onedrive_inbox=None, futures=None, raw_roots=(tmp_path / "raw",),
                  repos=(RepoConfig("main", "庫", repo, tmp_path / "raw", ""),), target_repo="main",
                  glossary_dir=out)


def test_refresh_refuses_output_inside_inbox(tmp_path):
    """輸出資料夾在收件匣裡:不寫、發警示——對照表含真名,寫進去會被收走、攝入。"""
    out = tmp_path / "iCloud" / "_WikiBox" / "sync"
    c = _cfg(tmp_path, out)
    out.mkdir()
    (c.state_dir).mkdir()
    alerts = glossary.refresh(c)
    assert alerts and "重疊" in alerts[0]
    assert not (out / glossary.OUT_NAME).exists()
    assert glossary.unsafe_out(c, c.repos[0].repo_dir / "x") is not None   # 知識庫裡也不行
    assert glossary.unsafe_out(c, tmp_path / "iCloud") is not None        # 包著收件匣也不行
    assert glossary.unsafe_out(c, tmp_path / "iCloud" / SYNC_DIR) is None


def test_refresh_only_reparses_when_something_changed(tmp_path, monkeypatch):
    """每輪都叫:庫的 HEAD、校正檔、規則都沒變就不解析;沒有聲紋同步資料夾就什麼都不做。"""
    out = tmp_path / "iCloud" / SYNC_DIR
    c = _cfg(tmp_path, out)
    c.state_dir.mkdir()
    assert glossary.refresh(c) == [] and not out.exists()       # 朋友沒做第 7 節
    out.mkdir()
    calls = []
    real = glossary.build
    monkeypatch.setattr(glossary, "build", lambda *a, **k: calls.append(a) or real(*a, **k))
    glossary.refresh(c)
    glossary.refresh(c)
    assert len(calls) == 1
    assert "王筱明" in (out / glossary.OUT_NAME).read_text(encoding="utf-8")
    src = c.repos[0].repo_dir / glossary.TABLE_FILE
    src.write_text(TABLE + "| 李四 | 李肆 | 業務週會 |\n", encoding="utf-8")
    glossary.refresh(c)
    assert len(calls) == 2
    assert "李肆" in (out / glossary.OUT_NAME).read_text(encoding="utf-8")


def _out_file(d: Path) -> Path:
    return d / glossary.OUT_NAME


def test_extra_dirs_get_the_same_bytes(tmp_path):
    """電腦版 meeting-scribe 從 OneDrive 的聲紋同步資料夾讀(2026-10-29):iCloud 那份與 OneDrive 那份都寫、逐位元相同;
    內容沒變兩份都不重寫;寫法同主輸出(不留「.」開頭的暫存檔)。"""
    icloud = tmp_path / "iCloud" / SYNC_DIR
    onedrive = tmp_path / "OneDrive" / SYNC_DIR
    icloud.mkdir(parents=True)
    onedrive.mkdir(parents=True)
    c = replace(_cfg(tmp_path, icloud), glossary_extra_dirs=(onedrive,))
    c.state_dir.mkdir()
    assert glossary.refresh(c) == []
    a, b = _out_file(icloud), _out_file(onedrive)
    assert a.read_bytes() == b.read_bytes()
    assert "王筱明" in b.read_text(encoding="utf-8")
    assert not (onedrive / ("." + glossary.OUT_NAME)).exists()
    os.utime(a, (1, 1))
    os.utime(b, (1, 1))
    assert glossary.refresh(c) == []                      # 戳記沒變:不解析
    (c.state_dir / "glossary.json").write_text("{}", encoding="utf-8")
    assert glossary.refresh(c) == []                      # 解析了但內容沒變:兩份都不重寫
    assert a.stat().st_mtime == 1 and b.stat().st_mtime == 1


def test_missing_extra_dir_is_skipped_quietly(tmp_path):
    """沒裝 OneDrive、沒建 _聲紋同步 是正常狀況:iCloud 那份照寫,沒警示、不建資料夾。"""
    icloud = tmp_path / "iCloud" / SYNC_DIR
    icloud.mkdir(parents=True)
    onedrive = tmp_path / "OneDrive" / SYNC_DIR
    c = replace(_cfg(tmp_path, icloud), glossary_extra_dirs=(onedrive,))
    c.state_dir.mkdir()
    assert glossary.refresh(c) == []
    assert _out_file(icloud).exists() and not onedrive.exists()


def test_extra_dir_inside_inbox_is_refused_but_main_still_written(tmp_path):
    """額外那份在收件匣底下:那一份不寫、回警示;iCloud 那份照寫(一份沒寫成不影響別份)。"""
    icloud = tmp_path / "iCloud" / SYNC_DIR
    bad = tmp_path / "iCloud" / "_WikiBox" / "sync"
    c = replace(_cfg(tmp_path, icloud), glossary_extra_dirs=(bad,))
    icloud.mkdir()
    bad.mkdir()
    c.state_dir.mkdir()
    alerts = glossary.refresh(c)
    assert len(alerts) == 1 and "重疊" in alerts[0] and str(bad) in alerts[0]
    assert _out_file(icloud).exists() and not _out_file(bad).exists()


def test_extra_dir_written_even_when_main_dir_is_missing(tmp_path):
    """主輸出(iCloud 那個資料夾)不存在時,額外那份仍照自己的條件寫。"""
    icloud = tmp_path / "iCloud" / SYNC_DIR          # 不建
    onedrive = tmp_path / "OneDrive" / SYNC_DIR
    onedrive.mkdir(parents=True)
    c = replace(_cfg(tmp_path, icloud), glossary_extra_dirs=(onedrive,))
    c.state_dir.mkdir()
    assert glossary.refresh(c) == []
    assert _out_file(onedrive).exists() and not icloud.exists()


def test_extra_copy_is_restored_after_deletion_and_on_first_rollout(tmp_path):
    """第一次上線時 iCloud 那份已是最新的、戳記也記過了:OneDrive 那份還不存在要觸發一次寫入,而且照抄 iCloud 那份
    (不重寫 iCloud、兩份逐位元相同)。之後 OneDrive 那份被刪掉,下一輪補回來。"""
    icloud = tmp_path / "iCloud" / SYNC_DIR
    icloud.mkdir(parents=True)
    c0 = _cfg(tmp_path, icloud)
    c0.state_dir.mkdir()
    glossary.refresh(c0)                                   # 只有 iCloud 那份的舊版上線過
    a = _out_file(icloud)
    data = json.loads(a.read_text(encoding="utf-8"))
    data["generatedAt"] = "2000-01-01T00:00:00+08:00"      # 舊的產生時間:新產生一份一定不同,只有照抄才會相同
    a.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    before = a.read_bytes()
    os.utime(a, (1, 1))
    onedrive = tmp_path / "OneDrive" / SYNC_DIR
    onedrive.mkdir(parents=True)
    c = replace(c0, glossary_extra_dirs=(onedrive,))
    assert glossary.refresh(c) == []
    b = _out_file(onedrive)
    assert b.read_bytes() == before and a.stat().st_mtime == 1
    b.unlink()
    assert glossary.refresh(c) == []
    assert b.read_bytes() == before


def test_cli_glossary_writes_every_configured_dir(tmp_path, capsys):
    """`wiki-feeder glossary`(沒帶 --out)跟每輪攝入後一樣寫到設定的每一份;--out 只寫那一份。"""
    from wiki_feeder import cli

    icloud = tmp_path / "iCloud" / SYNC_DIR
    onedrive = tmp_path / "OneDrive" / SYNC_DIR
    icloud.mkdir(parents=True)
    onedrive.mkdir(parents=True)
    c = replace(_cfg(tmp_path, icloud), glossary_extra_dirs=(onedrive,))
    c.state_dir.mkdir()
    assert cli.main(["glossary"], cfg=c) == 0
    out = capsys.readouterr().out
    assert str(_out_file(icloud)) in out and str(_out_file(onedrive)) in out
    assert _out_file(icloud).read_bytes() == _out_file(onedrive).read_bytes()
    assert cli.main(["glossary"], cfg=c) == 0
    assert "沒寫" in capsys.readouterr().out
    other = tmp_path / "elsewhere"
    other.mkdir()
    assert cli.main(["glossary", "--out", str(other)], cfg=c) == 0
    assert _out_file(other).exists()


def test_friend_ingest_commits_table_and_updates_phone_file(single, monkeypatch):  # noqa: F811
    """朋友版:攝入的 claude 照提示寫 memory/name-corrections.md → 程式連同頁面一起 commit(不 STOP)、
    這輪結束就更新聲紋同步資料夾裡的對照表。"""
    c = single["cfg"]
    sync = single["tmp"] / "iCloudDrive" / SYNC_DIR
    sync.mkdir()
    assert c.glossary_dir == sync
    monkeypatch.setenv("FAKE_CLAUDE_GLOSSARY", TABLE)
    _feed(single, "會議紀錄.txt", "王曉名說".encode())
    r = ingest(c)
    assert r.ok, r.alerts
    wiki = single["wiki"]
    assert not git("status", "--porcelain", cwd=wiki)
    assert glossary.TABLE_FILE in git("show", "--name-only", "--format=", "HEAD", cwd=wiki)
    assert "王筱明" in (sync / glossary.OUT_NAME).read_text(encoding="utf-8")


def test_stop_keeps_unverified_table_off_the_phone(single):  # noqa: F811
    """STOP 中不更新:沒驗證過的內容不送到手機。"""
    c = single["cfg"]
    sync = single["tmp"] / "iCloudDrive" / SYNC_DIR
    sync.mkdir()
    (single["wiki"] / "memory").mkdir()
    (single["wiki"] / glossary.TABLE_FILE).write_text(TABLE, encoding="utf-8")
    c.ingest_stop_path.write_text("STOP", encoding="utf-8")
    ingest(c)
    assert not (sync / glossary.OUT_NAME).exists()


def test_prompt_rule_only_for_managed_repos(tmp_path):
    """名詞校正表的那條規則只給程式代管的庫(朋友);使用者本人的公事庫照它自己的規則,提示一字不差。"""
    raw = tmp_path / "raw"
    (raw / "_待處理").mkdir(parents=True)
    f = raw / "_待處理" / "a.txt"
    f.write_text("x", encoding="utf-8")
    args = ({"轉寫": {"類型": "文字"}}, "", ["會議"], ("py", "-m", "wiki_feeder"), None)
    own = _prompt(RepoConfig("company", "公事庫", tmp_path / "w", raw, ""), f, *args)
    friend = _prompt(RepoConfig("main", "庫", tmp_path / "w", raw, "", managed=True), f, *args)
    assert glossary.TABLE_FILE not in own
    assert glossary.TABLE_FILE in friend and "兩個字的中文詞只有填了分組,會議草稿才會自動換" in friend


def test_new_groups_go_into_the_summary_once(tmp_path):
    """分組規則沒列到的新分組:附在摘要信、同一組只提一次、不算警示(主旨不加「需要處理」)。"""
    c = replace(_cfg(tmp_path, tmp_path / "out"), glossary_rules=tmp_path / "rules.json")
    c.state_dir.mkdir()
    c.glossary_state_path.write_text(json.dumps({"unruled": ["業務週會"]}, ensure_ascii=False), encoding="utf-8")
    post_summary(c, IngestReport())
    post_summary(c, IngestReport())
    text = next(c.summaries_dir.iterdir()).read_text(encoding="utf-8")
    assert text.count("業務週會") == 1
    assert glossary.new_groups(c) == []
    # 沒設分組規則(朋友版)不提
    c2 = replace(c, glossary_rules=None)
    c2.glossary_state_path.write_text(json.dumps({"unruled": ["X"]}), encoding="utf-8")
    assert glossary.new_groups(c2) == []


def test_friend_config_reads_the_sync_folder_from_its_own_key(tmp_path):
    """朋友的設定檔:scribe2md 同步資料夾是安裝時自己選的 [scribe2md] sync_dir(使用者 2026-10-29:預設目錄不可以是中文、
    讓客戶自己選);沒填就沒有——即使收件匣旁邊有舊名的 _聲紋同步 也不推。"""
    state = tmp_path / "s"
    state.mkdir()
    p = state / "config.toml"
    base = f"[inbox]\nicloud = '{tmp_path / 'D' / '_WikiBox'}'\n[wiki]\ndir = '{tmp_path}/w'\nraw = '{tmp_path}/r'\n[tools]\ndoc2md = 'x'\n"
    p.write_text(base + f"[scribe2md]\nsync_dir = '{tmp_path / 'D' / SYNC_DIR}'\n", encoding="utf-8")
    assert Config.from_file(p, state).glossary_dir == tmp_path / "D" / SYNC_DIR
    (tmp_path / "D" / "_聲紋同步").mkdir(parents=True)
    p.write_text(base, encoding="utf-8")
    assert Config.from_file(p, state).glossary_dir is None
    p.write_text(base + "[scribe2md]\nsync_dir = 3\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        Config.from_file(p, state)
    p.write_text(f"[inbox]\nonedrive = '{tmp_path / 'O'}'\n[wiki]\ndir = '{tmp_path}/w'\nraw = '{tmp_path}/r'\n"
                 "[tools]\ndoc2md = 'x'\n", encoding="utf-8")
    assert Config.from_file(p, state).glossary_dir is None


# -- 兩邊同時改名詞校正表(ingest.merge_table,spec §6.5;使用者 2026-12-30) -------------------------

HEAD = "# 名詞校正\n\n| 聽錯的寫法 | 正確寫法 | 分組 |\n| --- | --- | --- |\n"
OLD = "| 王曉名 | 王筱明 |  |\n"
PHONE, HERE_ROW = "| 陳大名 | 陳達明 |  |\n", "| 林大 | 林達 | 業務週會 |\n"


def _both(gated, base: str | None, cloud: str, here: str):
    """雲端(手機、雲端排程)與這台電腦同時改校正表,然後跑一輪;回傳(報告, 遠端現在的表)。"""
    c, wiki = gated["cfg"], gated["wiki"]
    f = wiki / glossary.TABLE_FILE
    if base is not None:
        _cloud_commit(gated, {glossary.TABLE_FILE: base})
        _feed(gated, "第二筆.txt", "第二筆".encode())
        assert ingest(c).ok
        assert f.read_text(encoding="utf-8") == base
    _cloud_commit(gated, {glossary.TABLE_FILE: cloud})
    f.parent.mkdir(exist_ok=True)
    f.write_text(here, encoding="utf-8")
    r = ingest(c)
    return r, git("show", f"master:{glossary.TABLE_FILE}", cwd=c.local_origin)


def test_both_sides_adding_a_correction_is_merged(gated):  # noqa: F811
    """手機加一列、使用者在電腦上也請 Claude 加一列:兩列都留、推得上去、不等人,摘要列出來。"""
    r, table = _both(gated, HEAD + OLD, HEAD + OLD + PHONE, HEAD + OLD + HERE_ROW)
    assert r.ok, r.alerts
    assert table == HEAD + OLD + PHONE + HERE_ROW
    assert any(glossary.TABLE_FILE in m for m in r.merged)


def test_correction_added_while_ingesting_is_merged(gated, monkeypatch):  # noqa: F811
    """攝入的 claude 寫表的同時,雲端排程也推了一列(攝入前跟上遠端之後才推的)。"""
    from wiki_feeder import ingest as ing
    _cloud_commit(gated, {glossary.TABLE_FILE: HEAD + OLD})
    monkeypatch.setenv("FAKE_CLAUDE_GLOSSARY", HEAD + OLD + HERE_ROW)
    real = ing._managed_commit

    def commit(*a):
        real(*a)
        _cloud_commit(gated, {glossary.TABLE_FILE: HEAD + OLD + PHONE})

    monkeypatch.setattr(ing, "_managed_commit", commit)
    _feed(gated, "會議.txt", "會議".encode())
    r = ingest(gated["cfg"])
    assert r.ok, r.alerts
    assert git("show", f"master:{glossary.TABLE_FILE}", cwd=gated["cfg"].local_origin) == HEAD + OLD + PHONE + HERE_ROW


def test_both_sides_creating_the_table_is_merged(gated):  # noqa: F811
    """新的庫兩邊第一次同時寫:沒有共同的舊版。分隔列寫法、表頭語言不同也不可吃掉一列、或把表頭當成更正。"""
    mine = "# Name corrections\n\n| Misheard | Correct | Group |\n|---|---|---|\n" + HERE_ROW
    r, table = _both(gated, None, HEAD + PHONE, mine)
    assert r.ok, r.alerts
    assert table == HEAD + PHONE + HERE_ROW


def _mailed(gated) -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in gated["cfg"].summaries_dir.glob("*.md"))


def test_both_sides_changing_the_same_row_is_settled_and_mailed(gated):  # noqa: F811
    """兩邊改到同一列(使用者 2026-12-30「不希望停下來,可以自動處理,結果email给我」):留這台電腦的、推得上去,
    信裡寫留了哪個、沒用哪個;不算警示。之後照常攝入。"""
    r, table = _both(gated, HEAD + OLD, HEAD + "| 王曉名 | 王小明 |  |\n", HEAD + "| 王曉名、王小名 | 王曉明 |  |\n")
    assert table == HEAD + "| 王曉名、王小名 | 王曉明 |  |\n"
    assert not r.alerts and glossary.choices(gated["cfg"]) == []                    # 報過就清掉
    mailed = _mailed(gated)
    assert mailed.count("「王曉名」兩邊的正確寫法不同:留「王曉明」,沒用「王小明」") == 1
    _feed(gated, "第三筆.txt", "第三筆".encode())
    r = ingest(gated["cfg"])
    assert r.ok and r.outcomes, r.alerts


def test_the_cloud_version_winning_outright_does_not_stall_the_rebase(gated):  # noqa: F811
    """這台的還沒確定(帶問號)就用另一邊的:合出來跟遠端一模一樣、這筆 commit 變成空的,也不可停在 rebase 中。"""
    r, table = _both(gated, HEAD + OLD, HEAD + OLD + PHONE, HEAD + OLD + "| 陳大名 | 陳大銘? |  |\n")
    assert r.ok and table == HEAD + OLD + PHONE
    assert "沒用「陳大銘?」" in _mailed(gated)
    assert git("status", "--porcelain", cwd=gated["wiki"]) == ""


def test_deleting_the_whole_table_here_keeps_the_one_changed_in_the_cloud(gated):  # noqa: F811
    """反過來(雲端整個刪掉)照舊由進門檢查擋下、等人看(大量刪減)。"""
    c, f = gated["cfg"], gated["wiki"] / glossary.TABLE_FILE
    _cloud_commit(gated, {glossary.TABLE_FILE: HEAD + OLD})
    _feed(gated, "第二筆.txt", "第二筆".encode())
    assert ingest(c).ok
    _cloud_commit(gated, {glossary.TABLE_FILE: HEAD + OLD + PHONE})
    f.unlink()
    r = ingest(c)
    assert r.ok, r.alerts
    assert f.read_text(encoding="utf-8") == HEAD + OLD + PHONE                     # 沒停在衝突上:這台也拿回來了
    assert git("rev-list", "--count", "origin/master..HEAD", cwd=gated["wiki"]).strip() == "0"
    assert "留雲端的" in _mailed(gated)
    assert git("show", f"master:{glossary.TABLE_FILE}", cwd=c.local_origin) == HEAD + OLD + PHONE


def test_settling_only_touches_the_rows_that_differ():
    """一邊改了正確寫法、另一邊同一列補了聽錯的寫法:補的跟著新的正確寫法。別的列(含多出來的欄)一個字不動。"""
    note = "| 甲乙丙 | 甲乙炳 |  | 手寫的備註 |\n"
    base = HEAD + note + OLD
    phone, here = HEAD + note + "| 王曉名 | 王小明 |  |\n", HEAD + note + "| 王曉名、王小名 | 王筱明 |  |\n"
    done = HEAD + note + "| 王曉名、王小名 | 王小明 |  |\n"
    for up, mine in ((phone, here), (here, phone)):
        got = glossary.settle(base, up, mine)
        assert got is not None and glossary.table_fixes(got[0]) == glossary.table_fixes(done) and note in got[0]


def test_only_words_added_to_the_same_row_follow_a_changed_answer():
    """別的列剛好寫同一個正確寫法、或那一列被拆成兩種答案:各寫各的,不可變成沒有人寫過的第三個答案(2026-12-30 審查)。"""
    def rows(*r):
        return HEAD + "".join(f"| {w} | {x} |  |\n" for w, x in r)
    for base, up, mine, want in (
            (rows(("甲甲甲", "王一"), ("丁丁丁", "王二")), rows(("甲甲甲", "王二"), ("丁丁丁、戊戊戊", "王二")),
             rows(("甲甲甲", "王三"), ("丁丁丁", "王二")), ("戊戊戊", "", "王二")),
            (rows(("甲甲甲、乙乙乙", "王一")), rows(("甲甲甲", "王二"), ("乙乙乙", "王三")),
             rows(("甲甲甲、乙乙乙、丙丙丙", "王一")), ("丙丙丙", "", "王一")),
            (rows(("甲甲甲", "王一")), rows(("甲甲甲", "王二")), rows(("甲甲甲", "王一"), ("丙丙丙", "王一")),
             ("丙丙丙", "", "王一")),
            # 兩邊都補了丙丙丙、答案不同:照這台寫的,信裡講的也要是這台寫過的
            (rows(("甲甲甲", "王一")), rows(("甲甲甲", "王二"), ("丙丙丙", "王三")), rows(("甲甲甲、丙丙丙", "王一")),
             ("丙丙丙", "", "王一"))):
        got = glossary.settle(base, up, mine)
        assert got is not None and want in glossary.table_fixes(got[0]), got


def test_escaped_pipes_and_a_bom_survive_settling():
    base = HEAD + "| 甲甲甲 | A\\|B |  |\n"
    got = glossary.settle(base, HEAD + "| 甲甲甲、乙乙乙 | A\\|B |  |\n", "\ufeff" + HEAD + "| 甲甲甲、丙丙丙 | A\\|B |  |\n")
    assert got == (HEAD + "| 甲甲甲、乙乙乙、丙丙丙 | A\\|B |  |\n", [])
    assert glossary.parse_table(base, [])[0] == {"A|B": {"甲甲甲"}}


def test_a_huge_remote_table_neither_hangs_nor_floods_the_mail(cfg):
    """遠端的表不可信:一列塞兩萬個寫法也要很快合完,信裡只列前幾項、沒有控制字元與連結。"""
    words = "、".join(f"寫法{i}" for i in range(20000))
    began = time.monotonic()
    got = glossary.settle(HEAD + f"| {words} | 甲 |  |\n", HEAD + f"| {words} | [x](http://e.example)\u202e` |  |\n",
                          HEAD + f"| {words}、新的 | 乙 |  |\n")
    assert got is not None and time.monotonic() - began < 10
    glossary.note_choices(cfg, "WIKI", got[1])
    said = "\n".join(glossary.choices(cfg))
    assert len(glossary.choices(cfg)) == glossary.MAX_CHOICES + 1 and "共 20000 項" in said
    assert "://" not in said and "`" not in said and "\u202e" not in said


def test_an_oversized_table_is_left_for_a_person(gated, monkeypatch):  # noqa: F811
    monkeypatch.setattr(glossary, "MAX_BYTES", 60)
    r, table = _both(gated, None, HEAD + PHONE, HEAD + HERE_ROW)
    assert table == HEAD + PHONE and not r.merged


def test_the_choice_is_mailed_again_until_it_arrives(gated, monkeypatch):  # noqa: F811
    """信寄失敗:選了哪個下一封再講,寄到了才清;沒別的事也會隔一陣子自己重寄,不是每分鐘。"""
    from wiki_feeder import notify
    c = replace(gated["cfg"], mail_to="a", mail_from="b")
    gated["cfg"] = c
    sent: list[str] = []

    def down(*a):
        raise notify.MailError("寄不出去")
    monkeypatch.setattr(notify, "send", down)
    _both(gated, HEAD + OLD, HEAD + "| 王曉名 | 王小明 |  |\n", HEAD + "| 王曉名 | 王曉明 |  |\n")
    assert glossary.choices(c) and not glossary.choices_due(c)
    monkeypatch.setattr(notify, "send", lambda cfg, subject, body: sent.append(subject + body))
    monkeypatch.setattr(glossary, "CHOICE_RETRY", 0)
    ingest(c)
    ingest(c)
    assert sum("沒用「王小明」" in x for x in sent) == 1 and "自動合併" in sent[-1]


def test_the_choice_survives_being_killed_halfway(gated, monkeypatch):  # noqa: F811
    """選好、還沒做完 rebase 就被砍:下一輪接著做完,信裡照樣講。"""
    from wiki_feeder import ingest as ing
    real = glossary.note_choices

    def killed(*a):
        if real(*a):
            raise KeyboardInterrupt
        return []
    monkeypatch.setattr(glossary, "note_choices", killed)
    with pytest.raises(KeyboardInterrupt):
        _both(gated, HEAD + OLD, HEAD + "| 王曉名 | 王小明 |  |\n", HEAD + "| 王曉名 | 王曉明 |  |\n")
    monkeypatch.setattr(glossary, "note_choices", real)
    assert ing.ingest(gated["cfg"]).ok and _mailed(gated).count("沒用「王小明」") == 1


def test_a_merge_that_is_given_up_forgets_its_choices(gated, monkeypatch):  # noqa: F811
    """選好之後別的檔接不住、rebase 整個中止:沒有生效的選擇不可寫進信裡;以前還沒寄到的留著。"""
    from wiki_feeder import ingest as ing
    c = gated["cfg"]
    glossary.note_choices(c, "WIKI", ["上次的"])

    def resolve(cfg, rc, merged, chosen):
        chosen += glossary.note_choices(cfg, "WIKI", ["上次的", "這次的"])
        return False
    monkeypatch.setattr(ing, "_resolve_conflicts", resolve)
    assert not ing._finish_rebase_on_recent(c, c.repos[0])
    assert glossary.choices(c) == ["WIKI:上次的"]


def test_deleting_against_changing_keeps_the_change_and_says_so():
    base = HEAD + OLD
    got = glossary.settle(base, HEAD, HEAD + "| 王曉名 | 王小明 |  |\n")
    assert got is not None and got[0] == HEAD + "| 王曉名 | 王小明 |  |\n" and "刪掉" in got[1][0]


def test_a_settled_table_that_does_not_add_up_is_refused(monkeypatch):
    """寫出來的表跟該有的更正對不上就不收(照舊等人)。"""
    real = glossary._row
    monkeypatch.setattr(glossary, "_row", lambda ws, c: real(ws + ["多的字"], c))
    assert glossary.settle(HEAD + OLD, HEAD + OLD + PHONE, HEAD + OLD + HERE_ROW) is None


def test_settling_random_edits_never_waits_and_never_drops_an_untouched_row():
    """隨機改兩邊:一定合得出來;只有一邊加的都在,兩邊都沒動的都在,每個答案不同的都講得出來。"""
    rnd = random.Random(20261230)
    words, rights = [f"聽錯{c}" for c in "甲乙丙丁"], ["正甲", "正乙", "正丙?"]

    def table(rows):
        return HEAD + "".join(f"| {'、'.join(w)} | {r} | {g} |\n" for w, r, g in rows)

    def row():
        return rnd.sample(words, rnd.randint(1, 2)), rnd.choice(rights), rnd.choice(["", "週會"])

    def edit(rows):
        rows = [r for r in rows if rnd.random() > 0.2]
        return [row() if rnd.random() < 0.3 else r for r in rows] + [row() for _ in range(rnd.randint(0, 2))]

    for _ in range(3000):
        base = [row() for _ in range(rnd.randint(0, 3))]
        b, u, m = (table(x) for x in (base, edit(base), edit(base)))
        got = glossary.settle(b, u, m)
        assert got is not None, (b, u, m)
        fb, fu, fm, fg = (glossary.table_fixes(x) for x in (b, u, m, got[0]))
        assert fb & fu & fm <= fg or got[1], (b, u, m)
        had = {(w, g) for w, g, _ in (fu - fb) | (fm - fb)}
        assert had <= {(w, g) for w, g, _ in fg}, (b, u, m)
        assert {r for *_, r in fg} <= {r for *_, r in fb | fu | fm}
        keys_m = {(w, g) for w, g, _ in fm}
        lost = {f for f in fu - fb - fg if f[:2] in keys_m} | {f for f in fm - fb - fg if f[2] not in {x for *_, x in fb}}
        for w, g, r in lost:                               # 沒用到的答案信裡一定講過(只是在舊寫法上補字的不算)
            assert any(w in s and r in s for s in got[1]), (b, u, m)


def test_two_answers_for_one_misheard_name_keeps_this_computers():
    """兩邊同時加了同一個聽錯的寫法、正確寫法不同:兩列都留的話表自相矛盾,留這台的。分組不同就不算。"""
    from wiki_feeder.ingest import merge_table
    base = HEAD + OLD
    assert merge_table(base, base + PHONE, base + "| 陳大名 | 陳大銘 |  |\n") is None
    assert merge_table("", base + PHONE, HEAD + "| 陳大名 | 陳大銘 |  |\n") is None
    for old, new in ((base, base), ("", HEAD)):
        got = glossary.settle(old, base + PHONE, new + "| 陳大名 | 陳大銘 |  |\n")
        assert got is not None and got[0] == base + "| 陳大名 | 陳大銘 |  |\n" and "沒用「陳達明」" in got[1][0]
    other = "| 陳大名 | 陳大銘 | 月會 |\n"
    assert merge_table(base, base + PHONE, base + other) == base + PHONE + other


def test_one_side_deleting_or_extending_the_last_row_keeps_the_other_sides_new_row():
    from wiki_feeder.ingest import merge_table
    base = HEAD + PHONE + OLD
    more = "| 王曉名、王小名 | 王筱明 |  |\n"
    assert merge_table(base, HEAD + PHONE, base + HERE_ROW) == HEAD + PHONE + HERE_ROW
    assert merge_table(base, HEAD + PHONE + more, base + HERE_ROW) == HEAD + PHONE + more + HERE_ROW


def test_table_merge_never_loses_or_invents_a_row(monkeypatch):
    """合出來的跟兩邊對不上(少一條、多一條)就不收,等人。"""
    from wiki_feeder import ingest as ing
    base = HEAD + OLD
    args = (base, base + PHONE, base + HERE_ROW)
    for wrong in (base + PHONE, base + PHONE + HERE_ROW + "| 甲乙丙 | 丁 |  |\n"):
        monkeypatch.setattr(ing, "_merge_rest", lambda *a, wrong=wrong, **k: wrong)
        assert ing.merge_table(*args) is None


def test_new_tables_with_text_outside_the_table_keep_the_text():
    assert glossary.join_new_tables(HEAD + PHONE, HEAD + HERE_ROW + "\n另外記一下\n") is None
    assert glossary.join_new_tables("# 名詞校正\n", HEAD + HERE_ROW) is None
    half = "|  | 還沒想到 |  |\n"
    got = glossary.settle("", HEAD + PHONE, HEAD + HERE_ROW + half + "\n另外記一下\n")
    assert got == (HEAD + PHONE + HERE_ROW + half + "\n另外記一下\n", [])
    assert glossary.settle("", "# 名詞校正\n", HEAD + HERE_ROW) == (HEAD + HERE_ROW, [])
