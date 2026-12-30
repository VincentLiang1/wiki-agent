"""安裝問答的知識庫那一題(scripts/winsetup.py,Mac 的 macsetup.py 共用):預設值、照講義建庫、補上代管 git 的規則。

claude 一律換成假的(只建檔、不連網)。使用者 2026-10-20:每題都要有預設答案;目錄不存在就建、沒有 CLAUDE.md
照〈LLM Wiki 新手教學講義-桌面版〉建;已經有 CLAUDE.md 不覆蓋,頂多補上 git 那一節。
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]


def _mod(name: str):
    spec = importlib.util.spec_from_file_location(f"{name}_script", ROOT / "scripts" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


ws = _mod("winsetup")


def test_defaults_find_an_existing_wiki_and_build_new_ones_in_home_llmwiki(tmp_path):
    """預設值:找得到有 CLAUDE.md 的 WIKI 就用它(使用者本人的 SOURCE5 先找),找不到就新建在家目錄的 LLMWiki;
    寄件信箱用 claude 登入的 Gmail。"""
    assert ws.find_wiki(tmp_path) is None
    assert ws.default_wiki(tmp_path) == tmp_path / "LLMWiki" / "WIKI"
    (tmp_path / "LLMWiki" / "WIKI").mkdir(parents=True)
    (tmp_path / "LLMWiki" / "WIKI" / "CLAUDE.md").write_text("# 規則\n", encoding="utf-8")
    assert ws.find_wiki(tmp_path) == tmp_path / "LLMWiki" / "WIKI"
    (tmp_path / "SOURCE5" / "WIKI").mkdir(parents=True)
    (tmp_path / "SOURCE5" / "WIKI" / "CLAUDE.md").write_text("# 規則\n", encoding="utf-8")
    assert ws.find_wiki(tmp_path) == tmp_path / "SOURCE5" / "WIKI"
    assert ws.mail_default({"email": "Amy@Gmail.com"}) == "Amy@Gmail.com"
    assert ws.mail_default({"email": "amy@example.com"}) == ""      # 不是 Gmail:寄不出去,不當預設
    assert ws.mail_default({}) == ""


def test_new_wiki_gets_the_fixed_rules_without_claude(tmp_path):
    """新建知識庫:程式直接寫入固定範本(使用者 2026-12-24),內容每次一樣、不叫 claude、不花額度。"""
    wiki, raw = tmp_path / "LLMWIKI" / "WIKI", tmp_path / "LLMWIKI" / "Raw_Sources"
    raw.mkdir(parents=True)
    assert ws.scaffold_wiki(wiki, raw, "_Pending") == ["CLAUDE.md", "Wiki_Pages/index.md"]
    text = (wiki / "CLAUDE.md").read_text(encoding="utf-8")
    assert text.startswith("# LLM Wiki 的規則\n") and text.count(ws.GIT_HEADING) == 1      # 代管 git 那一節接在後面
    assert "`../Raw_Sources/_Pending/` 是新檔入口" in text and "Raw_Sources/群組/原件檔名" in text
    assert "## 最近異動" in (wiki / "Wiki_Pages" / "index.md").read_text(encoding="utf-8")
    again = tmp_path / "again"
    (again / "WIKI").mkdir(parents=True)
    ws.scaffold_wiki(again / "WIKI", again / "Raw_Sources", "_Pending")
    assert (again / "WIKI" / "CLAUDE.md").read_text(encoding="utf-8") == text                # 每次一樣


def test_scaffold_never_overwrites_what_was_already_there(tmp_path):
    """資料夾裡已經有東西(只是缺 CLAUDE.md):只補缺的,原本的一個位元組都不變。"""
    wiki, raw = tmp_path / "WIKI", tmp_path / "Raw_Sources"
    (wiki / "Wiki_Pages").mkdir(parents=True)
    mine = "# 我原本的索引\r\n".encode("utf-8")
    (wiki / "Wiki_Pages" / "index.md").write_bytes(mine)
    assert ws.scaffold_wiki(wiki, raw, "_Pending") == ["CLAUDE.md"]
    assert (wiki / "Wiki_Pages" / "index.md").read_bytes() == mine
    before = (wiki / "CLAUDE.md").read_bytes()
    assert ws.scaffold_wiki(wiki, raw, "_Pending") == []
    assert (wiki / "CLAUDE.md").read_bytes() == before


def test_git_section_is_appended_once_and_keeps_the_existing_rules(tmp_path):
    """已經有 CLAUDE.md 就用原本的:只在最後補上代管 git 的一節(朋友在桌面版自己 commit,攝入就會 STOP)。"""
    (tmp_path / "CLAUDE.md").write_text("# 原本的規則\n\n照我的分類。", encoding="utf-8")
    assert ws.add_git_section(tmp_path)
    assert not ws.add_git_section(tmp_path)
    text = (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")
    assert text.startswith("# 原本的規則\n\n照我的分類。\n") and text.count(ws.GIT_HEADING) == 1
    assert "不要自己執行 git" in text and "攝入:<原件檔名>——一句摘要" in text


def test_ask_wiki_builds_missing_folders_and_never_rebuilds_an_existing_claude_md(tmp_path, monkeypatch):
    """全部直接按 Enter:預設的資料夾不存在就建、寫入固定範本(含 git 那一節)。已經有 CLAUDE.md 的不再寫。"""
    asked = _answers(monkeypatch, "", "", "", "")       # 知識庫、建立、原件資料夾、建立;範本與 git 那一節不必再問
    wiki = ws.default_wiki(tmp_path)
    w, r = ws.ask_wiki(str(wiki))
    assert (w, r) == (str(wiki), str(tmp_path / "LLMWiki" / "Raw_Sources")) and len(asked) == 4
    assert (Path(r) / "_Pending").is_dir()
    assert ws.GIT_HEADING in (wiki / "CLAUDE.md").read_text(encoding="utf-8")

    (wiki / "CLAUDE.md").write_text("# 原本的\n", encoding="utf-8")
    _answers(monkeypatch, "", "", "")                   # 知識庫、原件資料夾、補 git 那一節(預設要)
    ws.ask_wiki(str(wiki))
    text = (wiki / "CLAUDE.md").read_text(encoding="utf-8")
    assert text.startswith("# 原本的\n") and text.count(ws.GIT_HEADING) == 1      # 不重寫,只在最後補 git 那一節


def test_the_phone_apps_originals_folder_is_refused(tmp_path, monkeypatch, capsys):
    """原件資料夾不可是手機 App 的(使用者 2026-12-24):App 用 _pending/ 暫放原件,不分大小寫的磁碟上就是這裡的 _Pending,
    自動攝入會把 App 還沒同步完的原件拿走。認得 App 的收據、原名剛好 _pending 的資料夾、App 的 iCloud 容器、
    雲端同步資料夾裡的 LLM_Wiki/Raw_Sources;電腦上自己建的 LLM_Wiki/Raw_Sources、只有 _Pending 的不算。"""
    monkeypatch.setattr(ws, "sync_kind_of", lambda p: None)
    app = tmp_path / "app"
    app.mkdir()
    assert not ws.app_originals(app)
    (app / "_Pending").mkdir()
    assert not ws.app_originals(app)                                 # 不分大小寫的磁碟上 is_dir("_pending") 也是真的
    (app / "_moved.jsonl").write_text("", encoding="utf-8")
    assert ws.app_originals(app)
    other = tmp_path / "other"
    (other / "_pending").mkdir(parents=True)
    assert ws.app_originals(other)
    local = tmp_path / "LLM_Wiki" / "Raw_Sources"
    local.mkdir(parents=True)
    assert not ws.app_originals(local)
    assert ws.app_originals(local, sync_kind=lambda p: "gdrive")
    assert ws.app_originals(tmp_path / "Mobile Documents" / "iCloud~tw~vli~scribe2md" / "Documents" / "x")

    wiki = tmp_path / "W" / "WIKI"
    good = tmp_path / "W" / "Raw_Sources"
    _answers(monkeypatch, "", "", str(other), str(good), "")       # 知識庫、建立、App 的(擋下)、另選、建立
    w, r = ws.ask_wiki(str(wiki))
    assert r == str(good) and os.listdir(other) == ["_pending"]           # App 的資料夾沒被動到
    assert "手機會議助手 App 的原件資料夾" in capsys.readouterr().out


def test_md_cache_is_kept_out_of_the_version_history(tmp_path):
    """講義的 .md_cache/ 在 WIKI 裡:不排除的話,程式代管 git 的「手動修改快照」會把轉檔產物整包收進去。"""
    (tmp_path / ".gitignore").write_text("*.tmp", encoding="utf-8")
    assert ws.ignore_md_cache(tmp_path) and not ws.ignore_md_cache(tmp_path)
    assert (tmp_path / ".gitignore").read_text(encoding="utf-8") == "*.tmp\n.md_cache/\n"


# -- 三種語言:知識庫用安裝時選的語言建;代管 git 那一節認得三種寫法的標題 ------------------------------

def test_english_install_writes_english_rules(tmp_path):
    """照安裝語言選範本:英文的那份(含接在後面的 git 一節)沒有中文字、沒有全形標點。"""
    from wiki_feeder import i18n
    i18n.set_lang("en")
    wiki, raw = tmp_path / "LLMWIKI" / "WIKI", tmp_path / "LLMWIKI" / "Raw_Sources"
    ws.scaffold_wiki(wiki, raw, "_Pending")
    text = (wiki / "CLAUDE.md").read_text(encoding="utf-8") + (wiki / "Wiki_Pages" / "index.md").read_text(encoding="utf-8")
    assert text.startswith("# LLM Wiki rules\n") and "`../Raw_Sources/_Pending/`" in text
    assert not re.search(r"[㐀-鿿！-｠　-〿]", text)


def test_english_git_section_uses_the_english_commit_format(tmp_path):
    """要等主代理合併 locales/en.json 才會過。"""
    from wiki_feeder import i18n
    i18n.set_lang("en")
    (tmp_path / "CLAUDE.md").write_text("# Rules\n", encoding="utf-8")
    assert ws.add_git_section(tmp_path)
    text = (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")
    assert "Ingest: <original file name> — one-line summary" in text and ws.L(ws.GIT_HEADING) in text
    assert not any("一" <= ch <= "鿿" for ch in text) and "`_Pending`" in text
    assert "(pending)" not in text                                           # 2026-11-10 實跑看到資料夾名後面多一個直譯


def test_glossary_section_reads_right_in_english_and_simplified_chinese(tmp_path):
    """2026-11-10 用英文實跑建庫看到的:「兩個字的中文詞」那條是中文專用的,英文版不寫;
    簡中的表格「一列」在大陸是直的一欄,寫「一行」。"""
    from wiki_feeder import glossary, i18n
    for lang in ("en", "zh-Hans"):
        i18n.set_lang(lang)
        (tmp_path / "CLAUDE.md").write_text("# Rules\n", encoding="utf-8")
        assert ws.add_glossary_section(tmp_path)
        text = (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")
        assert glossary.TABLE_FILE in text
        if lang == "en":
            assert "Chinese" not in text and not any("一" <= ch <= "鿿" for ch in text)
        else:
            assert "两个字的中文词" in text and "一列" not in text and "那一行" in text and "辨识" not in text


def test_git_section_heading_in_any_language_counts_as_present(tmp_path, monkeypatch):
    """用英文裝過、改用繁中重跑安裝:CLAUDE.md 已經有英文標題,不可再補一節中文的。"""
    from wiki_feeder import i18n
    en_heading = "## Version history (git managed by wiki-feeder)"
    monkeypatch.setitem(i18n._catalogs, "en", {**i18n.catalog("en"), ws.GIT_HEADING: en_heading})
    wiki = tmp_path / "WIKI"
    wiki.mkdir()
    (wiki / "CLAUDE.md").write_text(f"# Rules\n\n{en_heading}\n\nDon't run git.\n", encoding="utf-8")
    assert i18n.get_lang() == "zh-Hant" and not ws.add_git_section(wiki)
    assert ws.GIT_HEADING not in (wiki / "CLAUDE.md").read_text(encoding="utf-8")
    monkeypatch.setattr("builtins.input", lambda *_: "")                     # ask_wiki 也不再問要不要補
    ws.ask_wiki(str(wiki))
    assert ws.GIT_HEADING not in (wiki / "CLAUDE.md").read_text(encoding="utf-8")


def test_rules_that_only_mention_the_mark_are_still_asked_about(tmp_path, monkeypatch):
    """App 代建的庫,CLAUDE.md 內文提到「`<!-- wiki-agent:git` 那段」(沒有版本):不算已經有那一節。
    2026-12-30 用 App 三語的真範本實跑:當成已經有、一次都沒問,後面換新版時卻自己補上。"""
    monkeypatch.setattr(ws, "say", lambda *a: None)
    rules = "# 規則\n\n- 這份規則裡有 `<!-- wiki-agent:git` 那段時,git 由 Wiki Agent 代管\n"
    for answer, sections in ((False, 0), (True, 1)):
        (tmp_path / "CLAUDE.md").write_text(rules, encoding="utf-8")
        asked: list[str] = []
        monkeypatch.setattr(ws, "yes", lambda q, *a, ans=answer, log=asked: (log.append(q), ans)[1])
        ws.finish_wiki(tmp_path, "_Pending")
        ws.refresh_git_section(tmp_path, "_Pending")
        text = (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")
        assert len(asked) == 1 and text.startswith(rules) and text.count(ws.GIT_END) == sections


def test_glossary_section_is_appended_once_in_the_install_language(tmp_path):
    """名詞校正表那一節(spec §5.14):朋友開 Claude 桌面版說「這場會議的某某寫錯了」時讀的是 CLAUDE.md,
    沒有這一節就只改頁面、不記進表。補一次就好,換了語言重跑安裝也不再補;照安裝時的語言寫。"""
    from wiki_feeder import glossary, i18n
    (tmp_path / "CLAUDE.md").write_text("# 原本的規則\n\n照我的分類。", encoding="utf-8")
    assert ws.add_glossary_section(tmp_path)
    assert not ws.add_glossary_section(tmp_path)
    text = (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")
    assert text.startswith("# 原本的規則\n\n照我的分類。\n") and text.count(glossary.RULE_HEADING) == 1
    assert glossary.TABLE_FILE in text and "使用者指出哪場會議哪裡寫錯時" in text
    i18n.set_lang("en")
    assert not ws.add_glossary_section(tmp_path)        # 已經有繁中那一節
    en = tmp_path / "en"
    en.mkdir()
    (en / "CLAUDE.md").write_text("# Rules\n", encoding="utf-8")
    assert ws.add_glossary_section(en)
    text = (en / "CLAUDE.md").read_text(encoding="utf-8")
    assert i18n.L(glossary.RULE_HEADING) in text and glossary.RULE_HEADING not in text


def test_section_with_the_heading_used_before_december_30_still_counts():
    """標題 2026-12-30 改過:已經裝好的朋友重跑安裝,不可因此多補一節。"""
    from wiki_feeder import glossary
    for old in ("## 名詞校正表(手機的會議草稿用)", "## 名词校正表(手机的会议草稿用)",
                "## Name-correction table (for the phone's meeting drafts)"):
        assert glossary.has_rule(f"# Rules\n\n{old}\n\n…\n"), old


def test_glossary_section_is_offered_even_when_the_old_config_is_kept(tmp_path, monkeypatch):
    """沿用舊設定檔重跑安裝也會問(安裝說明叫「當時沒補的話重跑一次安裝」);已經有就不問。"""
    from wiki_feeder import glossary
    (tmp_path / "CLAUDE.md").write_text("# Rules\n", encoding="utf-8")
    asked = []
    monkeypatch.setattr("builtins.input", lambda *a: asked.append(a) or "")
    ws.offer_glossary_section(tmp_path)
    ws.offer_glossary_section(tmp_path)
    assert len(asked) == 1 and glossary.has_rule((tmp_path / "CLAUDE.md").read_text(encoding="utf-8"))


# -- 已經有知識庫:照它的 CLAUDE.md(使用者 2026-10-27) ----------------------------------------

def _library(root: Path, rules: str, raw: str = "Raw_Sources", wiki: str = "WIKI") -> tuple[Path, Path]:
    w, r = root / wiki, root / raw
    (w / "Wiki_Pages").mkdir(parents=True)
    r.mkdir(parents=True, exist_ok=True)
    (w / "CLAUDE.md").write_text(rules, encoding="utf-8")
    return w, r


def _answers(monkeypatch, *answers: str) -> list:
    """依序回答;問完了還在問就是多問了(測試失敗)。"""
    it, asked = iter(answers), []
    monkeypatch.setattr("builtins.input", lambda *a: (asked.append(a[0] if a else ""), next(it))[1])
    return asked


def _no_claude(*a, **k):
    raise AssertionError("程式看得出來就不該叫 claude")


def test_handout_claude_md_is_read_by_the_program(tmp_path):
    """講義建的 CLAUDE.md:原件在 ../Raw_Sources/,入口寫 _待處理/——照它(三個都用舊名),不看磁碟猜英文。"""
    w, r = _library(tmp_path, "# 規則\n原始資料在 ../Raw_Sources/(我放、你只讀不改),底下的 _待處理/ 是統一入口。\n"
                              "頁面放 Wiki_Pages/,來源寫 Raw_Sources/會議/x.pdf\n")
    assert ws.raw_candidates(w, (w / "CLAUDE.md").read_text(encoding="utf-8")) == [r.resolve()]
    names, md = ws.claude_md_folders(r, w, (w / "CLAUDE.md").read_text(encoding="utf-8"))
    assert names[ws.PENDING] == "_待處理" and names[ws.DISCARD] == "_捨棄候選" and md == "_待處理"


def test_raw_inside_the_wiki_absolute_paths_and_glued_cjk_are_understood(tmp_path):
    w, r = _library(tmp_path, "", raw="Wiki/raw", wiki="Wiki")
    (w / "Wiki_Pages" / "sources").mkdir()                   # 頁面底下的群組,名字像原件也不算
    text = "Sources live in `raw/` and new files go to `raw/_Pending/`. Pages: `Wiki_Pages/sources/`.\n"
    assert ws.raw_candidates(w, text) == [r.resolve()]
    assert ws.claude_md_folders(r, w, text)[0][ws.PENDING] == "_Pending"
    assert ws.raw_candidates(w, f"原件放在{r}/裡面") == [r.resolve()]       # 中文緊貼在絕對路徑前後
    assert ws.raw_candidates(w, "原始資料在../raw/裡") == []                # 寫了但不存在的不算
    assert ws.raw_candidates(w, "原始資料在 raw/會議/裡") == [r.resolve()]   # 往上找到存在的那層


def test_inbox_named_in_claude_md_is_used_even_without_underscore(tmp_path):
    """已經有知識庫的,入口不限定系統名(使用者 2026-10-27:「目錄本來就不應該限定」);捨棄、收件區照系統名。
    寫的入口跟收件區只差大小寫(磁碟上是同一個):收件區換成另一套名字。"""
    w, r = _library(tmp_path, "")
    (r / "inbox").mkdir()
    names, md = ws.claude_md_folders(r, w, "新檔先放 ../Raw_Sources/inbox/ 再分類")
    assert md == "inbox" and names == {ws.PENDING: "inbox", ws.DISCARD: "_Discarded", ws.INTAKE: "_Inbox"}
    (r / "_inbox").mkdir()
    names, md = ws.claude_md_folders(r, w, "新檔先放 ../Raw_Sources/_inbox/")
    assert names == {ws.PENDING: "_inbox", ws.DISCARD: "_Discarded", ws.INTAKE: "_收件區"}
    cfg = ws.write_config(ws.render_config({"icloud": str(tmp_path / "i"), "wiki": str(w), "raw": str(r),
                                            "doc2md": "/x/doc2md", "folders": names}), tmp_path / "state")
    assert cfg.pending_name == "_inbox" and cfg.pending_dir == r / "_收件區"


def test_existing_wiki_takes_everything_from_claude_md_with_one_confirmation(tmp_path, monkeypatch):
    w, r = _library(tmp_path, "原始資料在 ../Raw_Sources/,入口 ../Raw_Sources/_待處理/\n")
    monkeypatch.setattr(ws, "claude_find_raw", _no_claude)
    asked = _answers(monkeypatch, "", "", "", "")            # 有知識庫、CLAUDE.md 用預設、對、補 git 那一節
    got = ws.ask_library(str(tmp_path / "new"), w, Path("/x/claude"))
    assert got == (str(w.resolve()), str(r.resolve()), {k: v for k, v in ws.LEGACY.items()})
    assert (r / "_待處理").is_dir() and not (r / "_Pending").exists()
    assert len(asked) == 4 and ws.GIT_HEADING in (w / "CLAUDE.md").read_text(encoding="utf-8")
    assert not (tmp_path / "new").exists()


def test_a_different_answer_is_asked_again_and_claude_md_wins_by_default(tmp_path, monkeypatch):
    w, r = _library(tmp_path, "原始資料在 ../Raw_Sources/\n")
    mine = tmp_path / "Mine"
    mine.mkdir()
    monkeypatch.setattr(ws, "claude_find_raw", _no_claude)
    # 不對 → 選別的 → 改用 CLAUDE.md 的?Enter → 入口照預設 → 不補 git 一節
    _answers(monkeypatch, "", "", "n", str(mine), "", "", "n")
    assert ws.ask_library("", w, None)[1] == str(r.resolve())
    _answers(monkeypatch, "", "", "n", str(mine), "n", "", "n")    # 堅持用自己的
    assert ws.ask_library("", w, None)[1] == str(mine.resolve())
    asked = _answers(monkeypatch, "", "", "n", str(r), "", "n")    # 改來改去還是選回 CLAUDE.md 的:不必再確認
    assert ws.ask_library("", w, None)[1] == str(r.resolve()) and len(asked) == 6


def test_a_different_inbox_is_asked_again_and_claude_md_wins_by_default(tmp_path, monkeypatch):
    w, r = _library(tmp_path, "原始資料在 ../Raw_Sources/,新檔放 ../Raw_Sources/inbox/\n")
    monkeypatch.setattr(ws, "claude_find_raw", _no_claude)
    # 不對 → 原件資料夾照舊 → 入口打 new → 改用 CLAUDE.md 的 inbox?Enter → 不補 git
    _answers(monkeypatch, "", "", "n", "", "new", "", "n")
    assert ws.ask_library("", w, None)[2][ws.PENDING] == "inbox"
    assert (r / "inbox").is_dir() and not (r / "new").exists()
    _answers(monkeypatch, "", "", "n", "", "../x", "new", "n", "n")   # 打錯再問;堅持用 new
    assert ws.ask_library("", w, None)[2][ws.PENDING] == "new" and (r / "new").is_dir()


def test_claude_reads_claude_md_only_when_the_program_cannot(tmp_path, monkeypatch):
    w, r = _library(tmp_path, "原始資料請看 README", raw="Docs/Inputs")
    seen = []

    def fake(args, cwd, input, **k):
        seen.append(args)
        return subprocess.CompletedProcess(args, 0, json.dumps({"result": '好的 {"raw": "../Docs/Inputs"}'}), "")
    assert ws.claude_find_raw(Path("/x/claude"), w, run=fake) == r.resolve()
    (args,) = seen
    assert args[args.index("--tools") + 1] == "Read,Glob,Grep" and "--permission-mode" not in args
    assert args[args.index("--setting-sources") + 1] == "user,project"
    gone = lambda *a, **k: subprocess.CompletedProcess(a, 0, json.dumps({"result": '{"raw": "../Nope"}'}), "")
    assert ws.claude_find_raw(Path("/x/claude"), w, run=gone) is None         # 不存在的不收
    junk = lambda *a, **k: subprocess.CompletedProcess(a, 1, "壞掉", "")
    assert ws.claude_find_raw(Path("/x/claude"), w, run=junk) is None

    monkeypatch.setattr(ws, "claude_find_raw", lambda claude, wiki: r.resolve())
    _answers(monkeypatch, "", "", "", "")
    assert ws.ask_library("", w, Path("/x/claude"))[1] == str(r.resolve())


def test_no_wiki_yet_goes_to_the_new_wiki_questions(tmp_path, monkeypatch):
    """找不到現成的知識庫:第一題預設「沒有」,直接走新建(寫入固定範本)。"""
    monkeypatch.setattr("builtins.input", lambda *_: "")
    w, r, names = ws.ask_library(str(ws.default_wiki(tmp_path)), None, Path("/x/claude"))
    assert (w, names) == (str(tmp_path / "LLMWiki" / "WIKI"), None) and (Path(r) / "_Pending").is_dir()


def test_two_possible_originals_folders_are_left_to_claude(tmp_path, monkeypatch):
    """CLAUDE.md 提到兩個都存在的原件資料夾:程式不猜,請 claude 讀;claude 也說不出來就請他自己選。"""
    w, r = _library(tmp_path, "原始資料在 ../Raw_Sources/,舊的在 ../Old_Sources/\n")
    (tmp_path / "Old_Sources").mkdir()
    asked_claude = []
    monkeypatch.setattr(ws, "claude_find_raw", lambda claude, wiki: asked_claude.append(wiki))
    _answers(monkeypatch, "", "", str(r), "", "")             # 有知識庫、CLAUDE.md 預設、自己選原件資料夾、對、補 git
    assert ws.ask_library("", w, Path("/x/claude"))[1] == str(r.resolve()) and asked_claude


def test_existing_wiki_whose_rules_point_at_the_phone_apps_folder_asks_for_another(tmp_path, monkeypatch, capsys):
    """已經有知識庫、CLAUDE.md 寫的原件資料夾卻是手機 App 的:一樣擋下、請他另選,不再勸他改回 CLAUDE.md 寫的那個。"""
    monkeypatch.setattr(ws, "sync_kind_of", lambda p: None)
    w, r = _library(tmp_path, "原始資料在 ../Raw_Sources/\n")
    (r / "_moved.jsonl").write_text("", encoding="utf-8")
    good = tmp_path / "Mine"
    good.mkdir()
    _answers(monkeypatch, "", str(good), "", "")         # CLAUDE.md 預設、另選、對、補 git
    got = ws.ask_existing_wiki(str(w / "CLAUDE.md"), None)
    assert got is not None and got[1] == str(good.resolve())
    assert "手機會議助手 App 的原件資料夾" in capsys.readouterr().out
    assert sorted(os.listdir(r)) == ["_moved.jsonl"]

    # CLAUDE.md 寫的沒問題,他自己改選成 App 的:一樣擋下
    w2, r2 = _library(tmp_path / "b", "原始資料在 ../Raw_Sources/\n")
    _answers(monkeypatch, "", "n", str(r), "n", "", str(good), "")   # CLAUDE.md、不對、改選 App 的、堅持、入口、擋下後另選、補 git
    got = ws.ask_existing_wiki(str(w2 / "CLAUDE.md"), None)
    assert got is not None and got[1] == str(good.resolve())


def _g(*a: str, cwd: Path) -> None:
    subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True)


@pytest.mark.parametrize("branch", ["main", "master"])
def test_existing_git_wiki_writes_the_remotes_default_branch(tmp_path, branch):
    """朋友自己 clone 的 GitHub 庫(手機⇄電腦互換):設定檔寫遠端的預設分支,main、master 都要能接。
    2026-12-24 隔離實測:沒寫的話預設 master,接 App 建的 main 庫每輪都「查不出本機哪些 commit 驗證過」、不攝入。"""
    hub, seed, wiki = tmp_path / "hub.git", tmp_path / "seed", tmp_path / "WIKI"
    _g("init", "-q", "--bare", "-b", branch, str(hub), cwd=tmp_path)
    _g("init", "-q", "-b", branch, str(seed), cwd=tmp_path)
    (seed / "CLAUDE.md").write_text("# 規則\n", encoding="utf-8")
    _g("add", "-A", cwd=seed)
    _g("-c", "user.name=a", "-c", "user.email=a", "commit", "-q", "-m", "一", cwd=seed)
    _g("push", "-q", str(hub), branch, cwd=seed)
    _g("clone", "-q", str(hub), str(wiki), cwd=tmp_path)
    (tmp_path / "Raw_Sources").mkdir()

    text = ws.render_config({"wiki": str(wiki), "raw": str(tmp_path / "Raw_Sources"), "lang": "zh-Hant"})

    assert f'branch = "{branch}"' in text
    assert ws.wiki_branch(tmp_path / "Raw_Sources") is None       # 不是 git 庫:不寫,程式自己 init(預設 master)


APP_BLOCK = "\n<!-- notetaker-inbox v2 -->\n## 從手機來的檔\n\n只給雲端排程用。\n<!-- /notetaker-inbox -->\n"


def _legacy(pending: str = "_Pending") -> str:
    return "\n" + ws.GIT_HEADING + "\n\n" + ws.L(ws.LEGACY_GIT_BODY, pending=pending)


def test_git_section_has_paired_marks_and_says_where_it_applies(tmp_path):
    """手機⇄電腦互換(2026-12-24 跟 scribe2md-ios 約定):同一份 CLAUDE.md 也給雲端排程讀,這一節要寫明只限
    裝了 Wiki Agent 的電腦、成對記號帶版本;已經是 git 庫、遠端在外面的不寫 git init 與本機備份。"""
    local = ws.git_section("_Pending")
    assert local.lstrip("\n").startswith("<!-- wiki-agent:git v1 -->") and local.rstrip().endswith(ws.GIT_END)
    assert "雲端排程" in local and "`git init`" in local
    shared = ws.git_section("_Pending", "main")
    assert "`main`" in shared and "git init" not in shared and "備份" not in shared


def test_rerun_upgrades_an_untouched_old_section_and_leaves_the_app_block_alone(tmp_path):
    """今天以前補的那一節(沒有記號)原樣沒改過:重跑安裝換成新版;App 那段一個位元組都不動。"""
    (tmp_path / "CLAUDE.md").write_text("# 原本的規則\n" + _legacy() + APP_BLOCK, encoding="utf-8")

    assert ws.add_git_section(tmp_path, "_Pending")

    text = (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")
    assert text.startswith("# 原本的規則\n") and text.endswith(APP_BLOCK)
    assert text.count("<!-- wiki-agent:git v1 -->") == 1 and ws.L(ws.LEGACY_GIT_BODY, pending="_Pending") not in text
    assert not ws.add_git_section(tmp_path, "_Pending")                          # 已經是新版:不動


def test_rerun_upgrades_the_section_of_a_wiki_with_its_own_pending_name(tmp_path):
    """待處理資料夾自訂名字(spec §5.13,例如 inbox):沒改過的那一節照樣認得出是程式寫的,直接換、不問。"""
    for old in (_legacy("inbox"), ws.git_section("inbox")):
        (tmp_path / "CLAUDE.md").write_text("# 規則\n\n" + old, encoding="utf-8")
        assert ws.add_git_section(tmp_path, "inbox", "main")
        text = (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")
        assert text.count(ws.GIT_END) == 1 and ws.git_section("inbox", "main").strip() in text


def test_rerun_asks_before_replacing_a_section_someone_edited(tmp_path):
    """被人改過的那一節不自動蓋:列出新版、問過才換;不換就一個位元組都不動。"""
    edited = "# 規則\n" + _legacy().replace("不要自己動 git", "不要自己動 git;我另外規定:每週五備份") + APP_BLOCK
    (tmp_path / "CLAUDE.md").write_text(edited, encoding="utf-8")

    assert not ws.add_git_section(tmp_path, "_Pending", ask=lambda q: False)
    assert (tmp_path / "CLAUDE.md").read_text(encoding="utf-8") == edited
    assert ws.add_git_section(tmp_path, "_Pending", ask=lambda q: True)
    text = (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")
    assert "每週五備份" not in text and text.endswith(APP_BLOCK)


def test_rerun_switches_to_the_shared_wording_when_the_wiki_now_has_a_github_remote(tmp_path):
    """本機版的那一節沒改過、庫後來接上 GitHub(電腦換手機):換成「遠端在外面」的寫法。"""
    (tmp_path / "CLAUDE.md").write_text("# 規則\n" + ws.git_section("_Pending"), encoding="utf-8")
    assert ws.add_git_section(tmp_path, "_Pending", "master")
    assert "`master`" in (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")


def test_check_remote_is_silent_without_github_and_shows_failures(monkeypatch):
    """沒接 GitHub 的知識庫不印標題(大多數朋友);推不上去要整段印出來,含怎麼辦。"""
    said: list[str] = []
    monkeypatch.setattr(ws, "say", said.append)
    ok = subprocess.CompletedProcess([], 0, "沒有接 GitHub 的知識庫,不用試\n", "")
    ws.check_remote(lambda *a: ok)
    assert said == []
    bad = subprocess.CompletedProcess([], 1, "WIKI:背景排程推不上去\n怎麼辦:…\n", "")
    ws.check_remote(lambda *a: bad)
    assert len(said) == 2 and "推不上去" in said[1]


def test_shared_branch_matches_the_gate_any_origin_but_the_local_backup(tmp_path):
    """CLAUDE.md 的寫法跟進門檢查同一個判斷:不看網址長相;只有程式代管時建的本機備份 wiki-origin.git 不算外面的。
    2026-12-24 隔離實測:只認網址時,本機 bare repo 當遠端的庫 CLAUDE.md 寫成「第一次攝入會 git init」、進門檢查卻打開。"""
    hub, wiki = tmp_path / "hub.git", tmp_path / "WIKI"
    _g("init", "-q", "--bare", "-b", "master", str(hub), cwd=tmp_path)
    _g("init", "-q", "-b", "master", str(wiki), cwd=tmp_path)
    _g("-c", "user.name=a", "-c", "user.email=a", "commit", "-q", "--allow-empty", "-m", "一", cwd=wiki)
    assert ws.shared_branch(wiki) is None                                    # 沒有 origin
    _g("remote", "add", "origin", str(hub), cwd=wiki)
    assert ws.shared_branch(wiki) == "master"
    _g("remote", "set-url", "origin", str(tmp_path / "state" / "wiki-origin.git"), cwd=wiki)
    assert ws.shared_branch(wiki) is None


def test_rerunning_setup_after_moving_the_wiki_to_github_rewrites_the_git_section(tmp_path, monkeypatch):
    """電腦換手機:程式代管的庫(origin 是本機備份 wiki-origin.git)放上 GitHub、換了 origin,重跑安裝(沿用設定檔也算)
    那一節要換成接遠端的寫法;還沒換 origin 時一個位元組都不動。"""
    monkeypatch.setattr(ws, "say", lambda *a: None)
    wiki, backup, hub = tmp_path / "WIKI", tmp_path / "state" / "wiki-origin.git", tmp_path / "hub.git"
    wiki.mkdir()
    (wiki / "CLAUDE.md").write_text("# 規則\n" + ws.git_section("_Pending"), encoding="utf-8")
    for bare in (backup, hub):
        bare.mkdir(parents=True)
        _g("init", "-q", "--bare", "-b", "master", str(bare), cwd=tmp_path)
    _g("init", "-q", "-b", "master", str(wiki), cwd=tmp_path)
    _g("-c", "user.name=a", "-c", "user.email=a", "commit", "-q", "--allow-empty", "-m", "一", cwd=wiki)
    _g("remote", "add", "origin", str(backup), cwd=wiki)
    before = (wiki / "CLAUDE.md").read_bytes()

    ws.refresh_git_section(wiki, "_Pending")
    assert (wiki / "CLAUDE.md").read_bytes() == before

    _g("remote", "set-url", "origin", str(hub), cwd=wiki)
    ws.refresh_git_section(wiki, "_Pending")
    text = (wiki / "CLAUDE.md").read_text(encoding="utf-8")
    assert "`master`" in text and "git init" not in text and text.count("<!-- wiki-agent:git v1 -->") == 1


def test_both_installers_refresh_the_rules_even_when_reusing_the_config():
    """沿用設定檔重跑安裝不走 ask_wiki:兩個平台的 main 要在設定確定之後自己叫 refresh_rules(代管 git 那一節、名詞校正表)。"""
    for name, call in (("winsetup", "    refresh_rules(cfg)\n"), ("macsetup", "    ws.refresh_rules(cfg)\n")):
        src = (ROOT / "scripts" / f"{name}.py").read_text(encoding="utf-8")
        assert call in src[src.index("def main("):], name


def test_rerunning_setup_never_touches_the_rules_while_an_ingest_is_running(tmp_path, monkeypatch):
    """攝入到一半 CLAUDE.md 變了會被當成「攝入動到規則檔」而 STOP:等鎖;等不到就不動、講清楚;放開了兩件事都做。"""
    from types import SimpleNamespace
    from wiki_feeder import glossary
    from wiki_feeder.collect import run_lock
    wiki, lock, said = tmp_path / "WIKI", tmp_path / "state" / "ingest.lock", []
    wiki.mkdir()
    old = "# 規則\n\n" + _legacy()
    (wiki / "CLAUDE.md").write_text(old, encoding="utf-8")
    cfg = SimpleNamespace(ingest_lock_path=lock, pending_name="_Pending", target_repo="f",
                          repo=lambda k: SimpleNamespace(repo_dir=wiki))
    monkeypatch.setattr(ws, "say", said.append)
    monkeypatch.setattr("builtins.input", lambda *_: "")
    with run_lock(lock) as got:
        assert got
        ws.refresh_rules(cfg, wait=0)
    assert (wiki / "CLAUDE.md").read_text(encoding="utf-8") == old and len(said) == 1

    ws.refresh_rules(cfg, wait=0)
    text = (wiki / "CLAUDE.md").read_text(encoding="utf-8")
    assert ws.GIT_END in text and glossary.has_rule(text)


def test_missing_end_mark_does_not_swallow_the_app_block(tmp_path):
    """結尾的記號被人刪掉:那一節只到下一個標題或記號,答「換新版」時 App 的收件規則要留著。"""
    broken = ws.git_section("_Pending").replace(ws.GIT_END + "\n", "")
    (tmp_path / "CLAUDE.md").write_text("# 規則\n" + broken + APP_BLOCK, encoding="utf-8")
    assert ws.add_git_section(tmp_path, "_Pending", ask=lambda q: True)
    text = (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")
    assert "notetaker-inbox v2" in text and "只給雲端排程用。" in text and text.count(ws.L(ws.GIT_HEADING)) == 1


def test_the_desktop_apps_own_local_settings_are_not_questioned(tmp_path):
    """桌面版 Claude Code 自己建的 settings.local.json 程式不讀:不拿來嚇人。子資料夾的規則檔、symlink 照查。"""
    from wiki_feeder.remotegate import disk_problems
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "settings.local.json").write_text("{}", encoding="utf-8")
    (tmp_path / "CLAUDE.md").write_text("# 規則\n", encoding="utf-8")
    assert disk_problems(tmp_path) == []
    (tmp_path / "Wiki_Pages").mkdir()
    (tmp_path / "Wiki_Pages" / "CLAUDE.md").write_text("x", encoding="utf-8")
    assert len(disk_problems(tmp_path)) == 1


def test_new_wiki_question_also_checks_a_folder_that_already_exists(tmp_path, monkeypatch):
    """答「還沒有知識庫」卻指到下載來的資料夾:一樣要問。超過五項要說總共幾項,不可讓人以為只有這些。"""
    wiki, said, answers = tmp_path / "WIKI", [], []
    (wiki / ".claude").mkdir(parents=True)
    for i in range(7):
        (wiki / ".claude" / f"{i}.json").write_text("{}", encoding="utf-8")

    class Stop(Exception):
        pass

    def pick_twice(*a):
        answers.append(1)
        if len(answers) > 1:
            raise Stop
        return str(wiki)

    asked = []
    monkeypatch.setattr(ws, "say", said.append)
    monkeypatch.setattr(ws, "pick", pick_twice)
    monkeypatch.setattr(ws, "sync_kind_of", lambda p: None)
    monkeypatch.setattr("builtins.input", lambda q="": asked.append(q) or "")
    with pytest.raises(Stop):
        ws.ask_wiki(str(wiki))
    assert len(asked) == 1 and any("7" in x and ".claude/0.json" in x for x in said)


@pytest.mark.parametrize("zipped", [False, True])
def test_setup_checks_a_downloaded_wiki_before_claude_reads_it(tmp_path, monkeypatch, zipped):
    """朋友從 GitHub 下載的庫(clone 或 Download ZIP)裡有 .claude/settings.json:安裝程式要在自己叫 claude 讀 CLAUDE.md
    之前就問,預設不用。ZIP 的沒有 .git,之後變成「只用本機遠端」的庫,攝入那關不會再查。"""
    wiki, hub, said = tmp_path / "WIKI", tmp_path / "hub.git", []
    (wiki / ".claude").mkdir(parents=True)
    (wiki / ".claude" / "settings.json").write_text("{}", encoding="utf-8")
    (wiki / "CLAUDE.md").write_text("# 規則\n", encoding="utf-8")
    _g("init", "-q", "--bare", "-b", "main", str(hub), cwd=tmp_path)
    _g("init", "-q", "-b", "main", cwd=wiki)
    _g("add", "-f", "-A", cwd=wiki)
    _g("-c", "user.name=a", "-c", "user.email=a", "commit", "-q", "-m", "一", cwd=wiki)
    _g("remote", "add", "origin", str(hub), cwd=wiki)
    if zipped:
        import os
        import shutil
        import stat
        shutil.rmtree(wiki / ".git", onexc=lambda f, p, e: (os.chmod(p, stat.S_IWRITE), f(p)))   # Windows 的 git 物件檔唯讀

    class Stop(Exception):
        pass

    def pick_twice(*a, seen=[]):
        seen.append(1)
        if len(seen) > 1:
            raise Stop
        return str(wiki)

    monkeypatch.setattr(ws, "say", said.append)
    monkeypatch.setattr(ws, "pick", pick_twice)
    monkeypatch.setattr("builtins.input", lambda *_: "")
    monkeypatch.setattr(ws, "claude_find_raw", lambda *a: pytest.fail("還沒問就叫 claude 讀了"))
    with pytest.raises(Stop):                                      # 按 Enter = 不用,回去重選
        ws.ask_existing_wiki(str(wiki), Path("claude"))
    assert any(".claude/settings.json" in x for x in said)


def test_downloaded_zip_is_recognised_but_a_fresh_local_wiki_is_not(tmp_path):
    """手機換電腦用了 Download ZIP:有 App 或接 GitHub 才有的東西卻沒有 .git → 認得出來;新建的庫第一次攝入前
    (只有本機寫法那一節、沒有 .git)不算;已經是 git 庫的不算。"""
    wiki = tmp_path / "WIKI"
    wiki.mkdir()
    assert not ws.downloaded_without_git(wiki, "# 規則\n" + ws.git_section("_Pending"))
    assert ws.downloaded_without_git(wiki, "# 規則\n" + ws.git_section("_Pending", "master"))
    assert ws.downloaded_without_git(wiki, "# 規則\n<!-- notetaker-inbox v2 -->\n")
    (wiki / "_filing.jsonl").write_text("", encoding="utf-8")
    assert ws.downloaded_without_git(wiki, "# 規則\n")
    (wiki / ".git").mkdir()
    assert not ws.downloaded_without_git(wiki, "# 規則\n")


def test_setup_warns_about_a_zip_download_and_asks_again_by_default(tmp_path, monkeypatch):
    """ZIP 下載的庫:警告、預設不照用(再問一次位置);堅持 y 才照用。"""
    wiki = tmp_path / "WIKI"
    wiki.mkdir()
    (wiki / "CLAUDE.md").write_text("# 規則\n", encoding="utf-8")
    (wiki / "_inbox").mkdir()
    (tmp_path / "Raw_Sources").mkdir()
    said: list[str] = []
    monkeypatch.setattr(ws, "say", lambda *a: said.append(" ".join(map(str, a))))
    answers = iter([str(wiki / "CLAUDE.md"), "", str(wiki / "CLAUDE.md"), "y"] + [""] * 30)
    monkeypatch.setattr("builtins.input", lambda *_: next(answers))

    got = ws.ask_existing_wiki(str(wiki), None)

    assert got is not None and Path(got[0]) == wiki.resolve()
    assert sum(ws.L(ws.ZIP_WARNING) in x for x in said) == 2
