"""朋友那台的安裝問答(scripts/winsetup.py)與三個 .bat:問答本身要人操作,這裡守寫出來的設定檔與 .bat 的格式。"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from wiki_feeder.config import CONFIG_FILE, ConfigError

ROOT = Path(__file__).parents[1]
BATS = ["Install.bat", "Update.bat", "Remove-Schedule.bat"]


def _mod():
    spec = importlib.util.spec_from_file_location("winsetup_script", ROOT / "scripts" / "winsetup.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


ANSWERS = {"icloud": r"C:\Users\阿明\iCloudDrive\_WikiBox", "wiki": r"C:\LLMWIKI\WIKI",
           "raw": r"C:\LLMWIKI\Raw_Sources", "label": '阿明的"知識庫"',
           "doc2md": r"C:\Users\阿明\Downloads\scribe2md\.venv\Scripts\doc2md.exe",
           "mail_from": "amy@gmail.com", "mail_to": "amy@gmail.com",
           "scribe_sync": r"C:\Users\阿明\iCloudDrive\_ScribeSync"}


def test_answers_round_trip_through_the_real_config_reader(tmp_path):
    """Windows 路徑的反斜線(\\U、\\a…)寫進 TOML 不可被當成跳脫:讀回來要一字不差。"""
    m = _mod()
    cfg = m.write_config(m.render_config(ANSWERS), tmp_path)
    assert cfg.icloud_inbox == Path(ANSWERS["icloud"])
    assert cfg.repos[0].repo_dir == Path(ANSWERS["wiki"]) and cfg.repos[0].label == ANSWERS["label"]
    assert cfg.raw_roots == (Path(ANSWERS["raw"]),)
    assert cfg.doc2md_cmd == (ANSWERS["doc2md"],)
    assert (cfg.mail_from, cfg.mail_to) == ("amy@gmail.com", "amy@gmail.com")
    assert cfg.glossary_dir == Path(ANSWERS["scribe_sync"])
    assert (tmp_path / CONFIG_FILE).is_file() and not (tmp_path / (CONFIG_FILE + ".new")).exists()
    cfg = m.write_config(m.render_config({**ANSWERS, "scribe_sync": ""}), tmp_path)
    assert cfg.glossary_dir is None                      # 沒做第 7 節:不寫這一節、不產生對照表


def test_scribe_sync_folder_is_chosen_by_the_friend_and_kept_out_of_the_inbox(tmp_path, monkeypatch):
    """scribe2md 同步資料夾(聲紋與名詞對照表)安裝時問、朋友自己選(使用者 2026-10-29:預設目錄不可以是中文,建議名是英文的 _ScribeSync);
    沒做第 7 節直接 Enter 就不設;選到收件匣、原件資料夾、知識庫裡面(或包著它們)的重問;還沒有就問要不要建。"""
    m = _mod()
    icloud = tmp_path / "iCloudDrive"
    (icloud / "_WikiBox").mkdir(parents=True)
    a = {"icloud": str(icloud / "_WikiBox"), "wiki": str(tmp_path / "LLMWiki" / "WIKI"),
         "raw": str(tmp_path / "LLMWiki" / "Raw_Sources")}
    monkeypatch.setattr("builtins.input", lambda *_: "")
    assert m.ask_scribe_sync(a) == ""                     # 預設 n
    answers = iter(["y", str(icloud / "_WikiBox" / "sync"), str(tmp_path), str(tmp_path / "LLMWiki" / "Raw_Sources" / "x"),
                    str(tmp_path / "nowhere" / "s"), "", ""])
    prompts = []
    monkeypatch.setattr("builtins.input", lambda p="": prompts.append(p) or next(answers))
    assert m.ask_scribe_sync(a) == str(icloud / m.SCRIBE_SYNC_DIR)
    assert (icloud / m.SCRIBE_SYNC_DIR).is_dir()
    assert sum("重疊" in p or "overlap" in p for p in prompts) == 0   # 重疊是 say() 印的,不是問句
    assert m.SCRIBE_SYNC_DIR.isascii() and m.SCRIBE_SYNC_DIR in prompts[-2]


def test_mail_can_be_left_empty(tmp_path):
    m = _mod()
    cfg = m.write_config(m.render_config({**ANSWERS, "mail_from": "", "mail_to": ""}), tmp_path)
    assert cfg.mail_from == ""


def test_scribe2md_is_optional_in_the_config(tmp_path):
    """scribe2md 選裝(使用者 2026-10-29):沒裝就不寫 [tools] doc2md,設定讀得了、轉寫指令是空的。"""
    m = _mod()
    text = m.render_config({**ANSWERS, "doc2md": ""})
    assert "doc2md =" not in text and "[tools]" in text
    cfg = m.write_config(text, tmp_path)
    assert cfg.doc2md_cmd == () and cfg.ffmpeg == ""


def test_transcription_question_lets_the_friend_skip_scribe2md(monkeypatch, tmp_path):
    """什麼都沒裝時問「要下載安裝 Scribe2MD 嗎?」,直接 Enter(預設 n)就跳過、不下載;
    找得到舊版電腦版就照舊試轉、不問(§4.8、§4.9)。"""
    m = _mod()
    monkeypatch.setattr(m, "find_doc2md", lambda roots: [])
    monkeypatch.setattr(m.scribecore, "install", lambda *a, **k: pytest.fail("沒答 y 就下載了"))
    prompts = []
    monkeypatch.setattr("builtins.input", lambda p="": prompts.append(p) or "")
    assert m.ask_doc2md(tmp_path) == "" and len(prompts) == 1 and "Scribe2MD" in prompts[0]
    monkeypatch.setattr(m, "find_doc2md", lambda roots: [tmp_path / "doc2md.exe"])
    monkeypatch.setattr(m, "check_doc2md", lambda exe: (True, "ok"))
    assert m.ask_doc2md(tmp_path) == str(tmp_path / "doc2md.exe")


def test_installed_scribe2md_core_wins_over_the_old_desktop_app(monkeypatch, tmp_path):
    """Scribe2MD 的固定入口問得出版本就用它,不再找、不再問舊版電腦版的 doc2md(§4.9)。"""
    m = _mod()
    monkeypatch.setattr(m, "installed_core", lambda home: "/core/bin/doc2md")
    monkeypatch.setattr(m, "find_doc2md", lambda roots: pytest.fail("固定入口能用還去找舊版"))
    assert m.ask_doc2md(tmp_path) == "/core/bin/doc2md"


def test_answering_yes_downloads_the_core_and_returns_the_fixed_entry(monkeypatch, tmp_path):
    """答 y 就下載安裝;失敗可以再試或放棄(放棄 = 先不裝,設定不寫 doc2md)。"""
    m = _mod()
    monkeypatch.setattr(m, "installed_core", lambda home: "")
    monkeypatch.setattr(m, "find_doc2md", lambda roots: [])
    tries = []

    def install(root, work, say, **k):
        tries.append(root)
        if len(tries) == 1:
            raise m.scribecore.CoreError("下載 Scribe2MD 失敗:斷線")
        return {"version": "1.12.0"}

    monkeypatch.setattr(m.scribecore, "install", install)
    answers = iter(["y", "y"])
    monkeypatch.setattr("builtins.input", lambda p="": next(answers))
    assert m.ask_doc2md(tmp_path) == str(m.doc2md.entry_exe(m.core_root(tmp_path), sys.platform))
    assert len(tries) == 2
    answers = iter(["y", "n"])
    tries.clear()
    monkeypatch.setattr(m.scribecore, "install", lambda *a, **k: (_ for _ in ()).throw(m.scribecore.CoreError("x")))
    assert m.ask_doc2md(tmp_path) == ""


def test_path_with_a_single_quote_is_refused():
    """TOML 字面字串跳脫不了單引號:寫進去整份設定檔就讀不了,所以當場請朋友改資料夾名。"""
    with pytest.raises(ValueError):
        _mod().render_config({**ANSWERS, "wiki": r"C:\Amy's\WIKI"})


def test_unreadable_config_is_not_written(tmp_path):
    """寫之前先用真的 Config.from_file 讀:讀不了就不留檔(下一分鐘的排程不會拿到壞掉的設定)。"""
    m = _mod()
    (tmp_path / CONFIG_FILE).write_text("舊的\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        m.write_config(m.render_config(ANSWERS).replace("doc2md =", "doc2nd ="), tmp_path)
    assert (tmp_path / CONFIG_FILE).read_text(encoding="utf-8") == "舊的\n"
    assert not (tmp_path / (CONFIG_FILE + ".new")).exists()


def _bat(name: str) -> str:
    return (ROOT / name).read_bytes().decode("utf-8")


class _FakeRun:
    """whoami／icacls 的假替身:記下每個指令,icacls 回 icacls_rc。"""
    SID = "S-1-5-21-111-222-333-1001"

    def __init__(self, icacls_rc=0, whoami_out=None):
        self.calls, self.icacls_rc = [], icacls_rc
        self.whoami_out = f'"PC\\阿明","{self.SID}"\r\n'.encode("cp950") if whoami_out is None else whoami_out

    def __call__(self, cmd, **kw):
        import subprocess
        self.calls.append(cmd)
        if cmd[0] == "whoami":
            return subprocess.CompletedProcess(cmd, 0, self.whoami_out, b"")
        return subprocess.CompletedProcess(cmd, self.icacls_rc, b"", b"")


def test_program_folder_outside_the_profile_is_locked_to_me_system_and_admins(tmp_path):
    """預設的 C:\\wiki-feeder:C:\\ 的預設權限讓其他帳號改得到程式 → 一次 icacls 拿掉繼承、只留本人、SYSTEM、
    Administrators(SID,群組名會翻譯);分兩次的話中間失敗連本人都改不動(2026-11-11 資安稽核第 (13) 條)。"""
    m = _mod()
    home, repo = tmp_path / "Users" / "amy", tmp_path / "wiki-feeder"
    home.mkdir(parents=True)
    repo.mkdir()
    run = _FakeRun()
    assert m.lock_down(repo, home, run).startswith("✓")
    (icacls,) = [c for c in run.calls if c[0] == "icacls"]
    assert icacls[1] == str(repo) and "/inheritance:r" in icacls and "/grant:r" in icacls
    assert {a for a in icacls if a.startswith("*")} == {f"*{_FakeRun.SID}:(OI)(CI)F", "*S-1-5-18:(OI)(CI)F",
                                                        "*S-1-5-32-544:(OI)(CI)F"}


def test_program_folder_inside_the_profile_is_left_alone(tmp_path):
    """放在使用者資料夾底下本來就只有本人改得動:不跑 icacls、不印東西。"""
    m = _mod()
    home = tmp_path / "Users" / "amy"
    (home / "wiki-feeder").mkdir(parents=True)
    run = _FakeRun()
    assert m.lock_down(home / "wiki-feeder", home, run) is None and run.calls == []


@pytest.mark.skipif(sys.platform != "win32", reason="main() 只在 Windows 收緊權限")
def test_setup_locks_down_the_program_folder_first(monkeypatch):
    """問答一開頭就收緊(在任何會 return 的檢查之前):重跑 Install.bat 沿用設定的朋友也補得上。"""
    m = _mod()
    seen = []
    monkeypatch.setattr(m, "entry_lang", lambda *a, **k: "zh-Hant")
    monkeypatch.setattr(m, "lock_down", lambda repo, home, *a, **k: seen.append((repo, home)) or None)
    monkeypatch.setattr(m, "find_claude", lambda home: None)
    assert m.main([]) == 1
    assert seen == [(m.REPO, Path.home())]


@pytest.mark.parametrize("how", ["icacls", "whoami"])
def test_lock_down_failure_only_warns(tmp_path, how):
    """收緊失敗(icacls 回非零、查不到自己的 SID)只提醒、不擋安裝;查不到 SID 就不跑 icacls(不然只剩 SYSTEM 與管理員)。"""
    m = _mod()
    home, repo = tmp_path / "home", tmp_path / "wf"
    home.mkdir()
    repo.mkdir()
    run = _FakeRun(icacls_rc=5) if how == "icacls" else _FakeRun(whoami_out=b"")
    msg = m.lock_down(repo, home, run)
    assert msg.startswith("⚠") and "Install.bat" in msg
    if how == "whoami":
        assert not any(c[0] == "icacls" for c in run.calls)


def test_bats_install_exactly_the_locked_versions():
    """uv sync 一律 --frozen:只照 uv.lock 裝、不重新解析(pyproject 改了 lock 沒跟上,也照 lock 裝測過的版本;
    2026-11-11 資安稽核第 (12) 條)。Install.bat、Update.bat 各一行,rem 不算。"""
    for name in ("Install.bat", "Update.bat"):
        syncs = [ln.strip() for ln in _bat(name).splitlines()
                 if "uv sync" in ln and not ln.lower().startswith("rem ") and "FAIL=uv sync" not in ln]
        assert syncs and all(ln.endswith("uv sync --frozen") for ln in syncs), (name, syncs)
        # uv run 預設會重新解析並同步:下一行不帶 --frozen 的話前一行白做(2026-12-13 程式審查,Install.bat 的 winsetup)
        runs = [ln.strip() for ln in _bat(name).splitlines() if "uv run " in ln and not ln.lower().startswith("rem ")]
        assert all(ln.startswith("uv run --frozen ") for ln in runs), (name, runs)


def _l10n():
    spec = importlib.util.spec_from_file_location("l10n_sync_bat", ROOT / "scripts" / "l10n_sync.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.mark.parametrize("name", BATS)
def test_bat_is_utf8_crlf_and_switches_code_page_first(name):
    """三種語言要 UTF-8(cp950 寫不出簡體字):無 BOM、CRLF,任何非 ASCII 之前先 chcp 65001(docs/dev/Windows安裝.md)。"""
    data = (ROOT / name).read_bytes()
    assert not data.startswith(b"\xef\xbb\xbf")                        # BOM 會讓第一行變成「'﻿@echo' 不是指令」
    text = data.decode("utf-8")
    assert "\n" not in text.replace("\r\n", "")                     # 沒有單獨的 LF
    first_non_ascii = next(i for i, ch in enumerate(text) if ord(ch) > 127)
    assert "chcp 65001 >nul" in text[:first_non_ascii] and "chcp 950" not in text


@pytest.mark.parametrize("name", BATS)
def test_bat_chinese_appears_only_in_message_arguments(name):
    """65001 底下 cmd 會把中文附近的行讀錯、切掉半截當指令執行(2026-10-21 實測:直接 echo 中文的下一行、
    標籤前後的中文 rem 都出過事):中文只准出現在 `call :msg／:pick` 的三個參數裡(由副程式 echo 變數),rem 也不行。"""
    pat = _l10n().BAT_MSG
    for ln in _bat(name).splitlines():
        s = ln.strip()
        if s.isascii():
            continue
        assert pat.search(s), f"中文不在 :msg／:pick 的參數裡:{s}"
        assert pat.sub("", s).isascii(), f"參數之外還有中文:{s}"


@pytest.mark.parametrize("name", BATS)
def test_bat_line_before_every_label_is_ascii(name):
    """65001 底下標籤的前一行有中文,cmd 跳過去(call :msg、goto)會落在前一行中間,先執行半截垃圾
    (2026-10-21 真的 Install.bat:每印一行訊息前面都多一個「'��一行' is not recognized」)。註解寫在標籤之後。"""
    lines = _bat(name).splitlines()
    for i, ln in enumerate(lines):
        if ln.startswith(":") and i:
            assert lines[i - 1].isascii(), f"{ln} 的前一行有中文:{lines[i - 1]}"


@pytest.mark.parametrize("name", BATS)
def test_bat_messages_are_safe_for_cmd_and_complete(name):
    """訊息會經過 call 與 echo:& | < > ^ ! 與 ASCII 括號會被 cmd 當成語法(在 if ( … ) 裡更會提早結束區塊);
    三種語言都要有,英文不夾中文(檔名例外),簡中要是 l10n_sync.py 轉過的(沒跑就還是繁體字)。"""
    l10n = _l10n()
    rows = [m.groups()[1:] for ln in _bat(name).splitlines() if not ln.strip().lower().startswith("rem ")
            for m in l10n.BAT_MSG.finditer(ln)]
    assert rows
    hant_only = set("裝資設視檔載啟網開註體們這個從後說時處紀錄執")      # 簡中裡出現就是沒轉
    for hant, hans, en in rows:
        for s in (hant, hans, en):
            assert s.strip() and not set(s) & set("&|<>^!()"), s
            assert "%" not in s.replace("%FAIL%", ""), s
        assert not set(hans) & hant_only, f"簡中沒轉:{hans}"
        assert "纪录" not in hans and "帐号" not in hans
        assert en.isascii(), en


def test_bats_share_one_copy_of_the_language_helpers():
    """語言判斷、:msg、:pick、:pause 三個 .bat 一字不差(改一份忘了另外兩份,更新／移除的畫面就跟安裝不一樣)。"""
    mark = "rem ==== same in all three .bat files from here to the end"
    tails = {name: _bat(name).split(mark, 1)[1] for name in BATS}
    assert len(set(tails.values())) == 1
    tail = tails["Install.bat"]
    assert all(f":{label}\r\n" in tail for label in ("lang", "msg", "pick", "pause"))
    for name in BATS:
        code = [ln.strip() for ln in _bat(name).split(mark, 1)[0].splitlines()
                if not ln.strip().lower().startswith("rem ")]
        first = next(i for i, s in enumerate(code) if "call :msg" in s or "call :pick" in s or "call :pause" in s)
        assert "call :lang" in code[:first]                              # 印第一個字之前先定語言
        assert "pause" not in code                                       # 65001 底下 cmd 的 pause 是英文


def test_bat_language_rule_matches_i18n_detect():
    """.bat 在 Python 之前跑,自己判斷語言:設定檔優先、再 GetUserDefaultUILanguage,對照要與 i18n.detect 相同。
    不可用 Get-UICulture:它跟著主控台碼頁走,65001 底下台灣的 Windows 也回 en-US。"""
    import inspect
    import re

    from wiki_feeder import i18n
    lang = next(ln for ln in _bat("Install.bat").splitlines() if ln.startswith("for /f") and "powershell" in ln)
    hexes = lambda s: {int(h, 16) for h in re.findall(r"0x[0-9A-Fa-f]+", s)}   # noqa: E731
    assert hexes(lang) == {0x3FF, 0x804, 0x1004} <= hexes(inspect.getsource(i18n.detect))
    assert "-eq 4" in lang and "== 0x04" in inspect.getsource(i18n.detect)
    assert "GetUserDefaultUILanguage" in lang and "Get-UICulture" not in lang
    assert "wiki-feeder\\config.toml" in lang and 'if not defined WL set "WL=zh-Hant"' in _bat("Install.bat")


@pytest.mark.skipif(not __import__("sys").platform == "win32", reason="要 Windows 的 PowerShell 與 kernel32")
def test_bat_language_detection_really_runs(tmp_path):
    """把 .bat 那段 PowerShell 拿出來真的跑:設定檔寫什麼就是什麼(英文、簡中),沒有設定檔就跟 i18n.detect() 一樣。"""
    import os
    import re
    import subprocess

    from wiki_feeder import i18n
    line = next(ln for ln in _bat("Install.bat").splitlines() if ln.startswith("for /f") and "powershell" in ln)
    ps = re.search(r'-Command "(.*)"`\)', line)[1]
    cfg = tmp_path / "wiki-feeder" / "config.toml"
    cfg.parent.mkdir()

    def run() -> str:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                           capture_output=True, text=True, env={**os.environ, "LOCALAPPDATA": str(tmp_path)})
        return r.stdout.strip()

    assert run() == i18n.detect()
    for lang in ("en", "zh-Hans", "zh-Hant"):
        cfg.write_text(f"# 設定\n\n[general]\nlanguage = \"{lang}\"\n\n[paths]\nwiki = 'C:\\x'\n", encoding="utf-8")
        assert run() == lang
    cfg.write_text("[general]\nlanguage = \"xx\"\n", encoding="utf-8")
    assert run() == i18n.detect()


def test_l10n_sync_rewrites_only_the_hans_column_of_bats():
    """簡中那一欄由 l10n_sync.py 從繁中重轉;繁中、英文、rem 註解、其他指令一個字都不動。"""
    text = ('rem call :msg "繁中" "簡中" "English"\r\n'
            'if errorlevel 1 call :msg "裝好" "舊的" "Installed"\r\n'
            'call :pick T "安裝" "x" "Setup"\r\ntitle %T%\r\n')
    out = _l10n().hans_bat(text, lambda s: f"<{s}>")
    assert out == ('rem call :msg "繁中" "簡中" "English"\r\n'
                   'if errorlevel 1 call :msg "裝好" "<裝好>" "Installed"\r\n'
                   'call :pick T "安裝" "<安裝>" "Setup"\r\ntitle %T%\r\n')


def test_install_bat_elevates_only_the_long_path_step():
    """整個 bat 用管理員跑,設定檔與排程會裝到管理員帳號底下:只有寫 HKLM 那一行提升權限。"""
    text = _bat("Install.bat")
    assert text.count("-Verb RunAs") == 1
    assert "LongPathsEnabled','/t'" in text


def test_update_bat_waits_for_the_running_round_and_always_reenables():
    """更新不砍正在跑的一輪(攝入做到一半被砍會 STOP),pull／下載／sync 失敗也要重新啟用排程。"""
    lines = [ln if not ln.lower().startswith("rem ") else "" for ln in _bat("Update.bat").splitlines()]
    i_disable = next(i for i, ln in enumerate(lines) if "winsched.py disable" in ln)
    i_pull = next(i for i, ln in enumerate(lines) if ln.strip() == "git pull")
    i_zip = next(i for i, ln in enumerate(lines) if "winupdate.py" in ln)
    i_enable = next(i for i, ln in enumerate(lines) if "winsched.py enable" in ln)
    assert i_disable < i_pull < i_enable and i_disable < i_zip < i_enable
    labels = {ln.strip()[1:].lower(): i for i, ln in enumerate(lines) if ln.startswith(":")}
    for ln in lines[i_disable:i_enable]:                              # 失敗也走到 enable:只跳到 enable 之前的標籤
        if "goto" in ln:
            assert labels[ln.split("goto", 1)[1].strip().lower()] < i_enable, ln
    assert not any("/End" in ln or "taskkill" in ln for ln in lines)


def test_update_bat_runs_from_a_copy_in_temp():
    """cmd 照位元組位置讀正在跑的 .bat:git pull／zip 更新換掉 Update.bat 之後,後半段會從某一行的中間讀起
    (改名那次實測是直接中斷、排程停在停用)。開頭先複製到 %TEMP% 從副本跑。"""
    lines = _bat("Update.bat").splitlines()
    i_copy = next(i for i, ln in enumerate(lines) if ln.startswith("copy ") and "%~f0" in ln)
    i_disable = next(i for i, ln in enumerate(lines) if "winsched.py disable" in ln)
    assert i_copy < i_disable and any('"%TEMP%' in ln and "--copy" in ln for ln in lines[:i_disable])
    assert all(ord(ch) < 128 for ln in lines[:i_copy + 3] for ch in ln)   # chcp 之前只能是 ASCII


# -- 介面語言(繁中原文／簡中／English):問答第一題選,寫進設定檔 [general] language ---------------------

def _cjk(s: str) -> bool:
    return any("一" <= ch <= "鿿" for ch in s)


def test_language_question_defaults_and_ignores_a_bad_choice(monkeypatch):
    """還不知道語言時三種寫法並列;直接按 Enter／打錯都用預設(偵測到的或設定檔裡的)。"""
    from wiki_feeder import i18n
    m = _mod()
    prompts = []
    for answer, default, want in (("", "zh-Hans", "zh-Hans"), ("9", "en", "en"), ("2", "en", "zh-Hans"),
                                  ("1", "en", "zh-Hant"), ("", "xx", "zh-Hant")):
        monkeypatch.setattr("builtins.input", lambda p, a=answer: prompts.append(p) or a)
        assert m.ask_lang(default) == want and i18n.get_lang() == want
    assert all(s in prompts[0] for s in ("繁體中文", "简体中文", "English", "Language"))


def test_choosing_english_makes_the_following_prompts_english(monkeypatch):
    """選 3 之後 ask／yes 的提示(含「直接按 Enter = …」「Y/n」)都是英文。要等主代理合併 locales/en.json 才會過。"""
    m = _mod()
    answers = iter(["3", "", ""])
    prompts = []
    monkeypatch.setattr("builtins.input", lambda p: prompts.append(p) or next(answers))
    assert m.ask_lang("zh-Hant") == "en"
    assert m.ask(m.L("  收件信箱"), "amy@gmail.com") == "amy@gmail.com"
    assert m.yes(m.L("沿用這份(不重填)?"))
    assert not any(_cjk(p) for p in prompts[1:]), prompts
    assert "amy@gmail.com" in prompts[1] and "Y/n" in prompts[2]
    assert m.L("知識庫") != "知識庫" and not _cjk(m.L("知識庫"))


def test_config_records_the_chosen_language_first(tmp_path):
    from wiki_feeder import i18n
    m = _mod()
    text = m.render_config({**ANSWERS, "lang": "en"})
    lines = text.splitlines()
    assert lines[0].startswith("#") and lines[2:4] == ["[general]", 'language = "en"']
    assert m.write_config(text, tmp_path).lang == "en"
    i18n.set_lang("zh-Hans")                                            # 沒給就用現在的介面語言
    assert 'language = "zh-Hans"' in m.render_config(ANSWERS)
    assert m.config_lang(tmp_path / CONFIG_FILE) == "en"
    assert m.config_lang(tmp_path / "沒有.toml") is None


def test_reusing_an_old_config_only_switches_the_language(tmp_path):
    """沿用舊設定檔(沒有 [general] 的舊版、或已經有的)又換了語言:只改那一行,其他照舊、讀得回來。"""
    m = _mod()
    old = "\n".join(ln for ln in m.render_config(ANSWERS).splitlines()
                    if ln not in ("[general]", 'language = "zh-Hant"')) + "\n"
    assert "[general]" not in old
    cfg = m.write_config(m.set_config_lang(old, "en"), tmp_path)
    assert cfg.lang == "en" and cfg.repos[0].label == ANSWERS["label"]
    again = m.set_config_lang((tmp_path / CONFIG_FILE).read_text(encoding="utf-8"), "zh-Hans")
    assert again.count("[general]") == 1 and again.count("language =") == 1
    assert m.write_config(again, tmp_path).lang == "zh-Hans"


# -- 一開始就選語言(使用者 2026-10-27:「一開始時確認語言後,就只用使用者選定的語言顯示」) --------------------

def test_language_chosen_by_the_entry_script_is_not_asked_again(monkeypatch):
    """入口(Install.bat、install.sh、App 的 setup.zsh)問過、用 WIKI_AGENT_LANG 帶進來:問答不再問;沒帶或帶錯照舊問。"""
    from wiki_feeder import i18n
    m = _mod()
    monkeypatch.setattr("builtins.input", lambda *_: pytest.fail("問了第二次語言"))
    assert m.entry_lang({m.LANG_ENV: "en"}) == "en" and i18n.get_lang() == "en"
    assert m.entry_lang({m.LANG_ENV: "zh-Hans"}) == "zh-Hans" and i18n.get_lang() == "zh-Hans"
    assert m.entry_lang({}) is None and m.entry_lang({m.LANG_ENV: "fr"}) is None
    for name in ("winsetup", "macsetup"):
        assert "entry_lang() or " in (ROOT / "scripts" / f"{name}.py").read_text(encoding="utf-8")


def test_install_bat_asks_the_same_language_question_before_anything_else():
    """Install.bat 的那一行是 base64(中文不可以出現在 :msg／:pick 之外):解出來要跟問答的一字不差,
    印第一句訊息之前就問,選的結果交給 winsetup.py。"""
    import base64
    import re
    m = _mod()
    text = _bat("Install.bat")
    code = [ln for ln in text.splitlines() if not ln.lower().startswith("rem ")]
    assert code.index("call :asklang") < next(i for i, s in enumerate(code) if "call :msg" in s or "call :pick" in s)
    lines = {"zh-Hant": next(ln for ln in code if ln.startswith('set "LB='))}
    for lang in ("zh-Hans", "en"):
        lines[lang] = next(ln for ln in code if ln.startswith(f'if "%WL%"=="{lang}" set "LB='))
    for lang, ln in lines.items():
        b = re.search(r'LB=([A-Za-z0-9+/=]+)"', ln)[1]
        assert base64.b64decode(b).decode("utf-8") == m.lang_prompt(lang)
    assert 'set "WIKI_AGENT_LANG=%WL%"' in code and m.LANG_ENV == "WIKI_AGENT_LANG"
    asked = [ln for ln in code if ln.startswith('if "%LA%"==')]
    assert asked == ['if "%LA%"=="1" set "WL=zh-Hant"', 'if "%LA%"=="2" set "WL=zh-Hans"', 'if "%LA%"=="3" set "WL=en"']


# --- 收件匣可選 iCloud／OneDrive／Google 雲端硬碟(使用者 2026-11-09,spec §3.1) ---

def test_only_chosen_inboxes_are_written_so_the_others_are_not_watched(tmp_path):
    """沒選的雲端硬碟不寫進設定檔:程式不看它,也不會因為讀不到寄警示。"""
    m = _mod()
    a = {k: v for k, v in ANSWERS.items() if k != "icloud"}
    a["gdrive"] = r"G:\我的雲端硬碟\_WikiBox"
    text = m.render_config(a)
    assert "gdrive = " in text and "icloud = " not in text and "onedrive = " not in text
    cfg = m.write_config(text, tmp_path)
    assert cfg.gdrive_inbox == Path(a["gdrive"]) and cfg.icloud_inbox is None and cfg.onedrive_inbox is None


def test_ask_inboxes_defaults_to_the_platform_first_choice_and_can_add_more(tmp_path, monkeypatch):
    """Mac:iCloud 雲碟找得到就預設要收(Enter),OneDrive 預設不收,Google 雲端硬碟打 y 加收;預設資料夾是各自的 _WikiBox。"""
    m = _mod()
    icloud, gd = tmp_path / "icloud", tmp_path / "GoogleDrive-a" / "我的雲端硬碟"
    icloud.mkdir()
    gd.mkdir(parents=True)
    answers = iter(["", "", "", "", "y", "", ""])       # iCloud 要(預設)、路徑預設、建立;OneDrive 不要;Drive 要、路徑預設、建立
    monkeypatch.setattr("builtins.input", lambda p="": next(answers))
    got = m.ask_inboxes({"icloud": icloud, "onedrive": None, "gdrive": gd}, windows=False)
    assert got == {"icloud": str(icloud / "_WikiBox"), "gdrive": str(gd / "_WikiBox")}
    assert (icloud / "_WikiBox").is_dir() and (gd / "_WikiBox").is_dir()


def test_ask_inboxes_needs_at_least_one(tmp_path, monkeypatch, capsys):
    m = _mod()
    od = tmp_path / "OneDrive"
    od.mkdir()
    answers = iter(["n", "n", "n", "", "", "", "", ""])   # 第一次三個都不要 → 再問一次:OneDrive(Windows 首選)要、另兩個不要
    monkeypatch.setattr("builtins.input", lambda p="": next(answers))
    monkeypatch.setattr(m.subprocess, "run", lambda *a, **k: None)   # attrib +P
    got = m.ask_inboxes({"icloud": None, "onedrive": od, "gdrive": None}, windows=True)
    assert got == {"onedrive": str(od / "_WikiBox")}
    assert "至少要收一個" in capsys.readouterr().out


def test_find_clouds_windows_reads_onedrive_env_and_old_google_drive_folder(tmp_path):
    m = _mod()
    (tmp_path / "OneDrive").mkdir()
    (tmp_path / "Google Drive" / "My Drive").mkdir(parents=True)
    got = m.find_clouds_windows(tmp_path, {"OneDrive": str(tmp_path / "OneDrive")}, {})
    assert got["onedrive"] == tmp_path / "OneDrive" and got["gdrive"] == tmp_path / "Google Drive" / "My Drive"
    assert got["icloud"] is None


def test_find_clouds_windows_reads_uppercase_env_keys_like_real_os_environ(tmp_path):
    """Windows 上 dict(os.environ) 的鍵是全大寫(ONEDRIVE):照原樣比對就永遠找不到 OneDrive(2026-11-09 實機踩到)。"""
    m = _mod()
    (tmp_path / "OneDrive").mkdir()
    got = m.find_clouds_windows(tmp_path, {"ONEDRIVE": str(tmp_path / "OneDrive")}, {})
    assert got["onedrive"] == tmp_path / "OneDrive"


def test_scribe_sync_with_only_a_google_drive_inbox(tmp_path, monkeypatch):
    """Android 的朋友沒有 iCloud:同步資料夾預設放在 Drive 的收件匣旁邊,也不可跟它重疊。"""
    m = _mod()
    gd = tmp_path / "My Drive"
    (gd / "_WikiBox").mkdir(parents=True)
    a = {"gdrive": str(gd / "_WikiBox"), "wiki": str(tmp_path / "W"), "raw": str(tmp_path / "R")}
    answers = iter(["y", str(gd / "_WikiBox" / "s"), "", ""])
    monkeypatch.setattr("builtins.input", lambda p="": next(answers))
    assert m.ask_scribe_sync(a) == str(gd / m.SCRIBE_SYNC_DIR)


def test_phone_originals_are_only_asked_when_they_can_be_there(tmp_path, monkeypatch):
    """看不到 App 的原件資料夾、知識庫也沒接 GitHub 的朋友,不多問一題;看得到就預設要,路徑也帶好。"""
    m = _mod()
    drive = tmp_path / "Mobile Documents" / "com~apple~CloudDocs"
    drive.mkdir(parents=True)
    clouds = {"icloud": drive, "onedrive": None, "gdrive": None}
    a = {"icloud": str(drive / "_WikiBox"), "wiki": str(tmp_path / "W"), "raw": str(tmp_path / "R")}
    monkeypatch.setattr("builtins.input", lambda p="": pytest.fail(f"不該問:{p}"))
    assert m.ask_originals(a, clouds) is None

    monkeypatch.setattr("builtins.input", lambda p="": "")
    monkeypatch.setattr(m, "shared_branch", lambda w: "main")            # 接 GitHub:問,但看不到資料夾就預設不要
    assert m.ask_originals(a, clouds) is None
    monkeypatch.setattr(m, "shared_branch", lambda w: None)
    src = tmp_path / "Mobile Documents" / m.APP_ICLOUD / "Documents" / "LLM_Wiki" / "Raw_Sources"
    src.mkdir(parents=True)
    assert m.ask_originals(a, clouds) == ("icloud", str(src))


@pytest.mark.parametrize("kind", ["icloud", "gdrive"])
def test_phone_originals_at_the_top_of_a_cloud_drive_are_found_too(tmp_path, kind):
    """手機自選資料夾時,常見的是雲端硬碟最上層的 LLM_Wiki/Raw_Sources。"""
    m = _mod()
    src = tmp_path / "drive" / "LLM_Wiki" / "Raw_Sources"
    src.mkdir(parents=True)
    assert m.find_app_originals({"icloud": None, "gdrive": None, kind: tmp_path / "drive"}) == (kind, src)


def test_phone_originals_folder_must_exist_and_not_overlap(tmp_path, monkeypatch):
    """Android 的原件資料夾是自己選的:Drive 裡的記成 gdrive(下載佔位檔的方式不同);不存在、跟收件匣重疊就重問。"""
    m = _mod()
    gd = tmp_path / "My Drive"
    mine = gd / "my originals"
    mine.mkdir(parents=True)
    (gd / "_WikiBox").mkdir()
    a = {"gdrive": str(gd / "_WikiBox"), "wiki": str(tmp_path / "W"), "raw": str(tmp_path / "R")}
    monkeypatch.setattr(m, "shared_branch", lambda w: "main")
    answers = iter(["y", str(gd / "nowhere"), str(gd), str(gd / "_WikiBox"), str(mine)])
    monkeypatch.setattr("builtins.input", lambda p="": next(answers))
    assert m.ask_originals(a, {"icloud": None, "gdrive": gd}) == ("gdrive", str(mine))
    assert next(answers, None) is None


@pytest.mark.parametrize("kind", ["icloud", "gdrive"])
def test_phone_originals_config_only_copies_and_never_deletes(tmp_path, kind):
    """寫出來的設定程式讀得了、只複製:朋友雲端那份可能是唯一的備份。"""
    m = _mod()
    src = r"C:\Users\阿明\雲端\LLM_Wiki\Raw_Sources"
    text = m.render_config({**ANSWERS, "originals": (kind, src)})
    cfg = m.write_config(text, tmp_path)
    assert (cfg.orig_src if kind == "icloud" else cfg.orig_gdrive_src) == Path(src)
    assert (cfg.orig_gdrive_src if kind == "icloud" else cfg.orig_src) is None
    assert cfg.orig_dest == Path(ANSWERS["raw"]) and cfg.orig_delete is False
    assert "[originals]" not in m.render_config({**ANSWERS, "originals": None})
