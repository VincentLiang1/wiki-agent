"""新建知識庫的固定 CLAUDE.md(wikitemplate.py,使用者 2026-12-24,spec §5.13「建庫」)。

改編自會議助手 App 的範本:手機雲端專用的名稱、叫 Claude 執行 git、`{{BRANCH}}`、Karpathy 一個都不能留;
新檔入口寫這個庫實際的名字;重跑安裝時程式從這份讀得回同一個原件資料夾與入口。
"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

from wiki_feeder import i18n, wikitemplate
from wiki_feeder.config import LEGACY_PENDING, PENDING, folder_names

ROOT = Path(__file__).parents[1]
_spec = importlib.util.spec_from_file_location("winsetup_tpl", ROOT / "scripts" / "winsetup.py")
ws = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ws)

CJK = re.compile(r"[㐀-鿿！-｠　-〿]")
LANGS = ("zh-Hant", "en", "zh-Hans")


@pytest.fixture(autouse=True)
def _lang():
    yield
    i18n.set_lang("zh-Hant")


@pytest.mark.parametrize("lang", LANGS)
def test_template_has_nothing_that_belongs_to_the_phone_app_or_to_git(lang):
    """App 範本裡 Wiki Agent 用不到、或會出事的:叫 Claude 執行 git(程式代管,它自己 commit 一筆下一輪就 STOP,§5.6)、
    分支佔位、手機雲端的 _inbox/、_filing.jsonl、send_id、App 的 _pending/(不分大小寫時就是 _Pending,Claude 會不敢碰新檔)、
    叫它自己轉檔(wiki-feeder 先轉好)、Karpathy(使用者 2026-12-24 拿掉)。"""
    t = wikitemplate.TEMPLATES[lang]
    for bad in ("{{BRANCH}}", "_inbox", "_filing", "send_id", "_pending", "Karpathy", "doc2md", ".md_cache", "../Raw_Sources",
                "commit"):
        assert bad not in t, bad
    assert not re.search(r"\bgit\b", t, re.I)                       # git 只在程式接上的「代管 git」那一節講
    for kept in ("Wiki_Pages/", "index.md", "[[", "{{RAW}}{{PENDING}}/", "{{RAW_NAME}}/", "wiki-feeder"):
        assert kept in t, kept


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("legacy", [False, True])
def test_built_rules_name_the_real_folders_and_reparse_to_the_same_setup(tmp_path, lang, legacy):
    """三語各建一次:入口是實際建的資料夾(舊版中文名的原件樹就寫 _待處理);重跑安裝選「已經有知識庫」時,
    程式從這份讀回同一個原件資料夾與同一套系統資料夾名,不會跳出「跟 CLAUDE.md 不同」。英文那份沒有中文字與全形標點
    (舊庫實際的資料夾名 _待處理 除外)。"""
    i18n.set_lang(lang)
    wiki, raw = tmp_path / "WIKI", tmp_path / "Raw_Sources"
    raw.mkdir()
    if legacy:
        (raw / LEGACY_PENDING).mkdir()
    names = folder_names(raw)
    pending = names[PENDING]
    assert pending == (LEGACY_PENDING if legacy else PENDING)
    ws.scaffold_wiki(wiki, raw, pending)
    text = (wiki / "CLAUDE.md").read_text(encoding="utf-8")
    assert "{{" not in text and "Karpathy" not in text
    assert f"`../Raw_Sources/{pending}/`" in text
    assert "Raw_Sources/" in text.split(ws.L(ws.GIT_HEADING))[0]
    if lang == "en":
        assert not CJK.search(text.replace(LEGACY_PENDING, "")), CJK.findall(text)
    assert ws.raw_candidates(wiki, text) == [raw.resolve()]
    assert ws.claude_md_folders(raw, wiki, text) == (names, pending)


def test_originals_folder_elsewhere_is_written_as_a_full_path(tmp_path):
    """原件資料夾不在知識庫旁邊:寫完整路徑(用 /),重跑安裝一樣讀得回來。"""
    wiki, raw = tmp_path / "a" / "WIKI", tmp_path / "b" / "Raw_Sources"
    raw.mkdir(parents=True)
    ws.scaffold_wiki(wiki, raw, PENDING)
    text = (wiki / "CLAUDE.md").read_text(encoding="utf-8")
    assert f"`{raw.as_posix()}/{PENDING}/`" in text
    assert ws.raw_candidates(wiki, text) == [raw.resolve()]


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("parent", ["Other Place", "Files (old)", "我的 資料"])
def test_originals_folder_with_spaces_in_its_path_is_read_back(tmp_path, lang, parent):
    """完整路徑含空格、括號:重跑安裝讀得回同一個原件資料夾與入口(2026-12-24 Windows 收尾實走:讀不回來,
    預設值變成知識庫旁邊的 Raw_Sources,一路按 Enter 就另建一個空的)。"""
    i18n.set_lang(lang)
    wiki, raw = tmp_path / "a" / "WIKI", tmp_path / parent / "Raw_Sources"
    raw.mkdir(parents=True)
    ws.scaffold_wiki(wiki, raw, PENDING)
    text = (wiki / "CLAUDE.md").read_text(encoding="utf-8")
    assert ws.raw_candidates(wiki, text) == [raw.resolve()]
    assert ws.claude_md_folders(raw, wiki, text) == (folder_names(raw), PENDING)


def test_code_spans_that_are_not_paths_do_not_confuse_the_reader(tmp_path):
    """反引號裡是指令、很長的一段話:不當成原件資料夾,也不讓安裝中斷;自訂的入口名含空格也讀得到。"""
    wiki, raw = tmp_path / "WIKI", tmp_path / "Raw_Sources"
    (raw / "My inbox").mkdir(parents=True)
    wiki.mkdir()
    text = (f"`../Raw_Sources/`、`mv ../Raw_Sources/x.pdf Wiki_Pages/`、`see raw/{'很長' * 200} and more`\n"
            "`../Raw_Sources/My inbox/`\n")
    assert ws.raw_candidates(wiki, text) == [raw.resolve()]
    assert ws.claude_md_folders(raw, wiki, text)[1] == "My inbox"


def test_index_headings_match_the_rules(tmp_path):
    """index.md 的兩個標題跟規則寫的一樣(最近異動的自動合併認得繁中那個標題,ingest.RECENT_HEADING)。"""
    from wiki_feeder.ingest import RECENT_HEADING
    assert RECENT_HEADING in wikitemplate.index_md("zh-Hant")
    for lang in LANGS:
        idx, rules = wikitemplate.index_md(lang), wikitemplate.TEMPLATES[lang]
        heads = re.findall(r"^## .+$", idx, re.M)
        assert len(heads) == 2 and all(f"`{h}`" in rules for h in heads)


@pytest.mark.parametrize("lang, rule", [("zh-Hant", "固定 10 筆"), ("en", "always 10 entries"), ("zh-Hans", "固定 10 条")])
def test_recent_changes_keeps_ten_entries(lang, rule):
    """新建的知識庫「最近異動」固定 10 筆,三語一致、跟手機 App 建的庫一樣(使用者 2026-12-28)。"""
    t = wikitemplate.TEMPLATES[lang]
    assert rule in t and not re.search(r"\b20 (筆|条|entries)", t)


MANUAL = {"zh-Hant": ("把檔搬到 `{{RAW}}群組/`", "本檔後面的段落另外允許的檔"),
          "en": ("move the file to `{{RAW}}group/`", "files that later sections of this file allow"),
          "zh-Hans": ("把文件移到 `{{RAW}}分组/`", "本文件后面的段落另外允许的文件")}


@pytest.mark.parametrize("lang", LANGS)
def test_manual_ingest_on_the_computer_files_originals_itself(lang):
    """手放進 _Pending 的檔程式不會收(只收收件匣送來的,2026-12-24 實測):使用者在電腦上叫 Claude 攝入時,
    要它自己搬進群組再編頁;不然「原件不要搬」加上沒人收,檔永遠留在入口。「只寫 Wiki_Pages/」要讓後面接的
    名詞校正表一節(要改 memory/name-corrections.md)說得通。"""
    move, allow = MANUAL[lang]
    t = wikitemplate.TEMPLATES[lang]
    assert move in t and allow in t
