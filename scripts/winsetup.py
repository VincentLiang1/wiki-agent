"""第一次安裝的問答(Windows,給朋友用):問收件匣、知識庫、doc2md、寄信,寫 config.toml、存寄信密碼、
跑一輪只列收件匣、裝排程。由 `Install.bat` 在 `uv sync` 之後叫:

    uv run python -X utf8 scripts\\winsetup.py [--no-schedule]

設定檔寫在 %LOCALAPPDATA%\\wiki-feeder\\config.toml(`state_dir_for`;實測時把 LOCALAPPDATA 指到假目錄、
加 --no-schedule,排程才不會跑到真的 %LOCALAPPDATA%)。

- 問答與寫檔放在 Python、不放 .bat:`set /p` 與 `echo` 碰到 & ( ! 與 Big5 以外的字就壞,也沒辦法測
- 路徑一律寫成 TOML 單引號字串(反斜線不跳脫);路徑裡有單引號就請朋友改名,不硬跳脫
- 寫進去之前先用真的 `Config.from_file` 讀一次,讀不了就不寫(不留一份程式讀不了的設定檔)
- 已有設定檔:先問要沿用還是重填,重跑安裝不會安靜地蓋掉
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import tempfile
import tomllib
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from wiki_feeder import doc2md, i18n, scribecore, syncdirs, wikitemplate  # noqa: E402
from wiki_feeder.config import (CONFIG_FILE, DISCARD, INTAKE, LEGACY, LEGACY_PENDING, LOCAL_ORIGIN_NAME, PENDING,  # noqa: E402
                                SYSTEM_DIRS, Config, ConfigError, custom_dir_ok, folder_names, paths_overlap, scribe_root_for,
                                state_dir_for)
from wiki_feeder.i18n import L, N_  # noqa: E402

SMTP_SERVICE = "wiki-feeder-smtp"
HEADER = N_("# wiki-feeder 設定檔(Install.bat 問答產生;要改就用記事本改,改完下一分鐘生效)")


# -- 設定檔(純函式,測試在 Mac 也跑) --------------------------------------------------

def toml_path(p: str) -> str:
    """路徑寫成 TOML 字面字串:單引號裡反斜線照原樣。不能有單引號與換行(字面字串跳脫不了)。"""
    if "'" in p or "\n" in p or "\r" in p:
        raise ValueError(L("路徑裡有單引號或換行,設定檔寫不進去:{p}(請把資料夾改名)", p=p))
    return f"'{p}'"


def toml_text(s: str) -> str:
    """一般文字(知識庫名稱、信箱)寫成 TOML 基本字串;json 的跳脫在 TOML 也成立。"""
    return json.dumps(s, ensure_ascii=False)


def wiki_branch(wiki: Path) -> str | None:
    """已經是 git 庫的知識庫(朋友自己 clone 的 GitHub 庫,手機⇄電腦互換)用哪條分支:遠端的預設分支(clone 時記下的
    origin/HEAD),沒有就用目前那條。不是 git 庫 → None(程式第一次攝入時自己 init,照預設 master)。
    不寫的話預設 master,接 App 建的 main 庫每輪都「查不出本機哪些 commit 驗證過」、不攝入(2026-12-24 隔離實測)。"""
    if not (wiki / ".git").exists():
        return None

    def g(*a: str) -> str:
        r = subprocess.run(["git", "-C", str(wiki), *a], capture_output=True, text=True)
        return r.stdout.strip() if r.returncode == 0 else ""

    ref = g("symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    cur = ref[len("origin/"):] if ref.startswith("origin/") else g("rev-parse", "--abbrev-ref", "HEAD")
    # - 開頭的分支名會被 git 當成選項
    return cur if cur and cur != "HEAD" and not cur.startswith("-") else None


def shared_branch(wiki: Path) -> str | None:
    """知識庫已經是 git 庫、origin 不是程式代管時建的本機備份(執行狀態目錄的 wiki-origin.git)→ 分支名;否則 None。
    跟進門檢查(ingest._external_origin)同一個判斷:不看網址長相,本機路徑的遠端(隔離實測用的 bare repo、
    網路磁碟上的共用 repo)也算外面的(2026-12-24 隔離實測:只認網址時 CLAUDE.md 寫成本機版、進門檢查卻打開)。"""
    branch = wiki_branch(wiki)
    if not branch:
        return None
    r = subprocess.run(["git", "-C", str(wiki), "remote", "get-url", "origin"], capture_output=True, text=True)
    url = r.stdout.strip() if r.returncode == 0 else ""
    if not url or url.rstrip("/\\").replace("\\", "/").endswith("/" + LOCAL_ORIGIN_NAME):
        return None
    return branch


def render_config(a: dict) -> str:
    """問答結果 → config.toml 的內容。鍵與 Config.from_file 認得的一致,沒填的選填鍵不寫。
    第一行是註解(macsetup 換成 Mac 的那一行);[general] language 放最前面,沒給就用現在的介面語言。"""
    lines = [L(HEADER), "", "[general]", f"language = {toml_text(a.get('lang') or i18n.get_lang())}", "",
             "[inbox]"]
    for k in INBOX_KINDS:
        if a.get(k):
            lines.append(f"{k} = {toml_path(a[k])}")
    if a.get("scribe_sync"):
        lines += ["", "[scribe2md]", f"sync_dir = {toml_path(a['scribe_sync'])}"]
    if a.get("originals"):
        # 絕不寫 delete:朋友雲端那份可能是唯一的備份,只複製(spec §3.8)
        kind, src = a["originals"]
        lines += ["", "[originals]", f"{kind} = {toml_path(src)}", f"raw = {toml_path(a['raw'])}"]
    # 系統資料夾名照原件資料夾現況(config.folder_names):ask_wiki 已經照它建好待處理資料夾,這裡再看一次結果相同
    names = a.get("folders") or folder_names(Path(a["raw"]))
    lines += ["", "[wiki]", f"dir = {toml_path(a['wiki'])}", f"raw = {toml_path(a['raw'])}",
              f"label = {toml_text(a.get('label') or L('知識庫'))}",
              f"pending = {toml_text(names[PENDING])}", f"discard = {toml_text(names[DISCARD])}",
              f"intake = {toml_text(names[INTAKE])}"]
    branch = wiki_branch(Path(a["wiki"]))
    if branch:
        lines.append(f"branch = {toml_text(branch)}")
    if a.get("git_outside_reason"):
        # 知識庫在同步資料夾裡、朋友堅持照用(§5.15):git 的資料放執行狀態目錄;原因留著,之後才知道為什麼這樣設
        lines += ["git_outside = true", f"git_outside_reason = {toml_text(a['git_outside_reason'])}"]
    lines += [
              "", "[mail]", f"from = {toml_text(a.get('mail_from', ''))}", f"to = {toml_text(a.get('mail_to', ''))}",
              "", "[tools]"]
    if a.get("doc2md"):          # scribe2md 選裝(§4.8):沒裝就不寫,程式照「沒裝」處理
        lines.append(f"doc2md = {toml_path(a['doc2md'])}")
    if a.get("claude"):
        lines.append(f"claude = {toml_path(a['claude'])}")
    return "\n".join(lines) + "\n"


def write_config(text: str, state: Path) -> Config:
    """先寫暫存檔、用 Config.from_file 讀過,讀得了才改名成 config.toml;讀不了丟 ConfigError、不留檔。"""
    state.mkdir(parents=True, exist_ok=True)
    tmp = state / (CONFIG_FILE + ".new")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    try:
        cfg = Config.from_file(tmp, state)
    except ConfigError:
        tmp.unlink()
        raise
    tmp.replace(state / CONFIG_FILE)
    return cfg


# -- 找東西、驗東西 ---------------------------------------------------------------------

def find_icloud(home: Path) -> Path | None:
    for d in (home / "iCloudDrive", home / "iCloud Drive"):
        if d.is_dir():
            return d
    return None


# Google 雲端硬碟桌面版的「我的雲端硬碟」照系統語言命名
MY_DRIVE = ("My Drive", "我的雲端硬碟", "我的云端硬盘")


def my_drive(root: Path) -> Path:
    """Google 雲端硬碟的根(Mac 的 GoogleDrive-<帳號>、Windows 的 G:\\)底下的「我的雲端硬碟」;認不出來就給根本身。"""
    return next((root / n for n in MY_DRIVE if (root / n).is_dir()), root)


def find_clouds_windows(home: Path, env: dict[str, str], drive_labels: dict[str, str]) -> dict[str, Path | None]:
    """Windows 上三種雲端硬碟的位置(找不到是 None)。Google 雲端硬碟桌面版是一個虛擬磁碟(標籤 Google Drive,預設 G:)。"""
    # Windows 的環境變數不分大小寫,dict(os.environ) 的鍵卻是全大寫(ONEDRIVE):一律用 casefold 比(2026-11-09 實機)
    env = {k.casefold(): v for k, v in env.items()}
    onedrive = next((Path(env[k]) for k in ("onedriveconsumer", "onedrive") if env.get(k) and Path(env[k]).is_dir()), None)
    gdrive = next((my_drive(Path(d + "\\")) for d, label in drive_labels.items() if label.casefold() == "google drive"),
                  None)
    if gdrive is None and (home / "Google Drive").is_dir():          # 舊版「備份與同步」放在家目錄
        gdrive = my_drive(home / "Google Drive")
    return {"icloud": find_icloud(home), "onedrive": onedrive, "gdrive": gdrive}


def find_doc2md(roots: list[Path]) -> list[Path]:
    """meeting-scribe 解壓縮的位置不固定:在常見的地方往下找兩層的 .venv\\Scripts\\doc2md.exe。"""
    found: list[Path] = []
    for r in roots:
        for pat in ("*/.venv/Scripts/doc2md.exe", "*/*/.venv/Scripts/doc2md.exe"):
            try:
                found += [p for p in r.glob(pat) if p not in found]
            except OSError:
                pass
    return found


def check_doc2md(exe: Path) -> tuple[bool, str]:
    """真的轉一個小 .txt:要印出「執行記錄:」才算(舊版不印,程式會當成 doc2md 跑不起來)。"""
    if not exe.is_file():
        return False, L("找不到這個檔")
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "install-test.txt"
        src.write_text("wiki-feeder install test\n", encoding="utf-8")
        try:
            r = subprocess.run([str(exe), str(src), "--out-dir", str(Path(d) / "out"), "--prune-days", "0"],
                               capture_output=True, timeout=300)
        except (OSError, subprocess.TimeoutExpired) as e:
            return False, L("執行失敗:{e}", e=e)
    out = (r.stdout + r.stderr).decode("utf-8", "replace")
    if "執行記錄" not in out and "SCRIBE2MD-LOG:" not in out:
        return False, L("沒有印出「執行記錄:」——這是舊版的 meeting-scribe,請改裝 Scribe2MD")
    return True, L("可以用")


def find_claude(home: Path) -> Path | None:
    p = shutil.which("claude")
    if p:
        return Path(p)
    p = home / ".local" / "bin" / "claude.exe"
    return p if p.is_file() else None


def claude_status(exe: Path) -> dict:
    try:
        r = subprocess.run([str(exe), "auth", "status"], capture_output=True, timeout=60)
        return json.loads(r.stdout.decode("utf-8", "replace"))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {}


def claude_logged_in(exe: Path) -> bool:
    return bool(claude_status(exe).get("loggedIn"))


def mail_default(status: dict) -> str:
    """寄件 Gmail 的預設值:這台 Claude Code 登入的帳號是 Gmail 就用它(使用者 2026-10-20:每題都要有預設答案)。"""
    email = str(status.get("email") or "")
    return email if email.lower().endswith("@gmail.com") else ""


# 找現成的知識庫:先找使用者本人的擺法(SOURCE5\WIKI,他在新機器上安裝才找得到),再找幾個常見的地方
WIKI_GUESSES = ("SOURCE5/WIKI", "LLMWiki/WIKI", "Documents/WIKI", "Desktop/WIKI", "WIKI")


def find_wiki(home: Path, drives: tuple[Path, ...] = ()) -> Path | None:
    """第一個有 CLAUDE.md 的候選;Windows 另找各磁碟根目錄(使用者本人是 C:\\SOURCE5\\WIKI)。"""
    for base in (home, *drives):
        for g in WIKI_GUESSES:
            p = base / g
            if (p / "CLAUDE.md").is_file():
                return p
    return None


def default_wiki(home: Path) -> Path:
    """都找不到時新建的預設:家目錄的 LLMWiki\\WIKI(兩個平台同一個),沒有就幫忙建。
    不放 SOURCE5(使用者本人的擺法)、磁碟根目錄、文件／桌面(會被 OneDrive／iCloud 同步,弄壞 .git)(§10.2)。"""
    return home / "LLMWiki" / "WIKI"


# -- 雲端同步資料夾(使用者 2026-10-27,spec §5.15) ------------------------------------------
# 「不用擋下來、只需要提醒,說明原因,建議朋友換一個位置。如果硬要安裝,則必須關閉GIT,但是要告知關閉GIT的後果」;
# 關掉的做法定案為「git 的資料移出同步資料夾」(同日)。後果這幾句與 spec §5.15 的清單一字相同
# (tests/test_docs_index.py::test_sync_folder_effects_shown_to_friends_match_the_spec_word_for_word 守著)
WIKI_SYNC_WHY = N_("  同步程式會一直動這個資料夾裡的檔:檔案可能只留在雲端(程式要等它下載,或判成原件少一份而停下來),"
                   "別台裝置同時改會冒出衝突副本,知識庫的版本紀錄(git)被同步也會壞掉。建議換到家目錄的 LLMWiki。")
RAW_SYNC_WHY = N_("  同步程式會一直動這個資料夾裡的檔:檔案可能只留在雲端(程式要等它下載,或判成原件少一份而停下來),"
                  "別台裝置同時改會冒出衝突副本。建議換到家目錄的 LLMWiki。")
GIT_OUTSIDE_EFFECTS = (
    N_("版本紀錄(git)改放在這台電腦的 wiki-feeder 資料夾,知識庫裡只留一個叫 .git 的小檔指過去:不要刪它、不要改它"),
    N_("別台電腦同步到這個知識庫,看不到版本紀錄;那邊的 git 工具會說 .git 壞了,不用理它,也不要在別台電腦對這個資料夾用 git"),
    N_("備份或換電腦時,知識庫資料夾裡沒有版本紀錄,要另外備份這台電腦的 wiki-feeder 資料夾"),
    N_("只能有一台電腦的 wiki-agent 攝入這個知識庫:兩台都裝的話,兩邊的版本紀錄對不上,攝入會停住"),
    N_("同步資料夾的另外兩個問題不會因此消失:檔案只留在雲端時,程式要等它下載,或判成原件少一份而停下來;"
       "別台裝置同時改會冒出衝突副本,程式會當成你手動改的收進版本紀錄"),
)
CONFIRM_WORD = "yes"     # 三種語言同一個字;只按 Enter 不算(使用者 2026-10-27)
_PROBE: list = []


def sync_kind_of(p: Path) -> str | None:
    """p 在哪一種雲端同步資料夾裡(路徑先 resolve,含符號連結);系統只查一次。"""
    if not _PROBE:
        _PROBE.append(syncdirs.probe(sys.platform))
    try:
        p = Path(p).expanduser().resolve()
    except (OSError, RuntimeError):
        p = Path(p).expanduser()
    return syncdirs.sync_kind(p, sys.platform, Path.home(), dict(os.environ), _PROBE[0])


def keep_synced(p: Path, kind: str, wiki: bool) -> bool:
    """提醒 p 在同步資料夾裡、問要換位置還是照樣用;回 True = 照樣用。知識庫要照樣用,先列後果、打 yes 才算。"""
    say(L("  ⚠ {path} 在 {kind} 裡。", path=p, kind=L(kind)))
    say(L(WIKI_SYNC_WHY if wiki else RAW_SYNC_WHY))
    say(L("    1 = 換一個位置(建議)"))
    say(L("    2 = 照樣用這個位置,版本紀錄(git)的資料改放在這台電腦、不放在同步資料夾") if wiki
        else L("    2 = 照樣用這個位置"))
    if input(L("  選 1 或 2(直接按 Enter = 1):")).strip() != "2":
        return False
    if not wiki:
        return True
    say(L("  照樣用的話會這樣:"))
    for e in GIT_OUTSIDE_EFFECTS:
        say(f"  - {L(e)}")
    say(L("  (版本紀錄放在 {path})", path=state_dir_for(sys.platform, Path.home(), os.environ) / "wiki-git"))
    return input(L("  確定照樣用就打 {word} 後按 Enter(其他 = 換位置):", word=CONFIRM_WORD)).strip().lower() == CONFIRM_WORD


def outside_reason(p: Path, kind: str) -> str:
    return L("{kind}:{path}({day})", kind=L(kind), path=p, day=date.today().isoformat())


def move_first(p: Path) -> None:
    """已經有的知識庫要換位置:安裝程式不自己搬檔,教他搬、重跑。"""
    say(L("  請把 {path}(連同旁邊的原件資料夾)整個搬到家目錄的 LLMWiki 裡,再重跑一次安裝、貼新的位置。", path=p))
    raise SystemExit(1)


# -- 程式資料夾的權限(2026-11-11 資安稽核第 (13) 條) ------------------------------------
# 預設的 C:\wiki-feeder 在 C:\ 底下:C:\ 根目錄的預設權限讓 Authenticated Users 對新建的子資料夾有「修改」,
# 同一台電腦的其他帳號改得到程式(排程以本人身分跑它)。不在使用者資料夾底下就收緊成只有本人、SYSTEM、
# Administrators;群組名會翻譯(「系統管理員」),一律用 SID。拿掉繼承與授權放在同一次 icacls:
# 分兩次的話,第一次成功、第二次失敗,連本人都改不動
SYSTEM_SID, ADMINS_SID = "S-1-5-18", "S-1-5-32-544"


def my_sid(run=subprocess.run) -> str | None:
    try:
        r = run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r'"(S-1-[0-9-]+)"', (r.stdout or b"").decode("utf-8", "replace"))
    return m[1] if r.returncode == 0 and m else None


def lock_down(repo: Path, home: Path, run=subprocess.run) -> str | None:
    """收緊程式資料夾的權限;回傳要印的一行。在使用者資料夾底下(本來就只有本人改得動)回 None、什麼都不做。
    失敗只提醒、不擋安裝。"""
    if repo.resolve().is_relative_to(home.resolve()):
        return None
    sid = my_sid(run)
    fail = L("⚠ 沒能收緊程式資料夾的權限({path}):同一台電腦的其他帳號可能改得到程式。"
             "介意的話把程式放到你的使用者資料夾底下,再跑一次 Install.bat", path=repo)
    if not sid:
        return fail
    try:
        r = run(["icacls", str(repo), "/inheritance:r", "/grant:r", f"*{sid}:(OI)(CI)F",
                 f"*{SYSTEM_SID}:(OI)(CI)F", f"*{ADMINS_SID}:(OI)(CI)F", "/Q"], capture_output=True, timeout=600)
    except (OSError, subprocess.TimeoutExpired):
        return fail
    if r.returncode != 0:
        return fail
    return L("✓ 程式資料夾只有你(與 SYSTEM、系統管理員)改得動:{path}", path=repo)


# -- 問答 ------------------------------------------------------------------------------

def say(msg: str = "") -> None:
    print(msg, flush=True)


def ask(prompt: str, default: str = "") -> str:
    hint = L("(直接按 Enter = {default})", default=default) if default else ""
    v = input(L("{prompt}{hint}:", prompt=prompt, hint=hint)).strip().strip('"')
    return v or default


def yes(prompt: str, default: bool = True) -> bool:
    v = input(L("{prompt}({choice}):", prompt=prompt, choice="Y/n" if default else "y/N")).strip().lower()
    return default if not v else v.startswith("y")


LANG_CHOICES = ("zh-Hant", "zh-Hans", "en")


def config_lang(path: Path) -> str | None:
    """設定檔裡的 [general] language;沒有檔、讀不了、沒寫或不認得都回 None。"""
    try:
        lang = tomllib.loads(path.read_text(encoding="utf-8-sig")).get("general", {}).get("language")
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError, AttributeError):
        return None
    return lang if lang in i18n.LANGS else None


# 入口(Install.bat、install.sh、App 的 setup.zsh)一開始就問過語言、帶進來(使用者 2026-10-27:「一開始時確認語言後,
# 就只用使用者選定的語言顯示」):裝 git、uv 那幾步才不會先用系統語言印、問答才換成選的語言
LANG_ENV = "WIKI_AGENT_LANG"


def entry_lang(env=os.environ) -> str | None:
    """入口帶進來的語言(三種之一才算);開發時直接跑本檔沒有帶,照舊在問答第一題問。"""
    lang = env.get(LANG_ENV, "")
    if lang not in LANG_CHOICES:
        return None
    i18n.set_lang(lang)
    return lang


def lang_prompt(default: str) -> str:
    """選語言那一題(還不知道語言,三種寫法並列、不經 L)。三個入口印的是同一行(tests/test_winsetup.py 對照)。"""
    choices = "  ".join(f"{i} {i18n.NAMES[x]}" for i, x in enumerate(LANG_CHOICES, 1))
    return f"語言 / 语言 / Language:{choices}(Enter = {i18n.NAMES[default]}):"


def ask_lang(default: str) -> str:
    """問答的第一題(還不知道語言,三種寫法並列、不經 L)。選完 set_lang,之後的問答照它。"""
    if default not in LANG_CHOICES:
        default = i18n.SOURCE
    v = input(lang_prompt(default)).strip()
    lang = LANG_CHOICES[int(v) - 1] if v.isdigit() and 0 < int(v) <= len(LANG_CHOICES) else default
    i18n.set_lang(lang)
    return lang


def set_config_lang(text: str, lang: str) -> str:
    """沿用舊設定檔但換了語言:改 [general] language;舊檔沒有這一節就補在第一節之前。"""
    lines = text.splitlines()
    sect = None
    for i, ln in enumerate(lines):
        t = ln.strip()
        if t.startswith("["):
            sect = t
        elif sect == "[general]" and t.split("=", 1)[0].strip() == "language":
            lines[i] = f"language = {toml_text(lang)}"
            return "\n".join(lines) + "\n"
    new = ["[general]", f"language = {toml_text(lang)}"]
    if "[general]" in (ln.strip() for ln in lines):
        at = [ln.strip() for ln in lines].index("[general]") + 1
        lines[at:at] = new[1:]
    else:
        at = next((i for i, ln in enumerate(lines) if ln.strip().startswith("[")), len(lines))
        lines[at:at] = new + [""]
    return "\n".join(lines) + "\n"


def pick(prompt: str, folder: bool, default: str = "") -> str:
    """貼上路徑;直接按 Enter 開選擇視窗(有預設值時用預設值)。"""
    say(prompt)
    v = input(L("  貼上路徑後按 Enter(直接按 Enter = {default}):", default=default) if default
              else L("  貼上路徑後按 Enter,或直接按 Enter 開選擇視窗:")).strip().strip('"')
    if v or default:
        return str(Path(v or default))
    try:
        import tkinter
        from tkinter import filedialog
        root = tkinter.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        v = filedialog.askdirectory(title=prompt) if folder else filedialog.askopenfilename(title=prompt)
        root.destroy()
    except Exception:          # 沒有 tkinter 或開不了視窗:改回打字
        v = input(L("  開不了選擇視窗,請貼上路徑:")).strip().strip('"')
    return str(Path(v)) if v else ""


# 收件匣:三種雲端硬碟可以選好幾個,沒選的不寫進設定檔、程式就不看(使用者 2026-11-09,spec §3.1)
INBOX_KINDS = ("icloud", "onedrive", "gdrive")
INBOX_DIR = "_WikiBox"
INBOX_NAMES = {"icloud": N_("iCloud 雲碟"), "onedrive": N_("OneDrive"), "gdrive": N_("Google 雲端硬碟")}
INBOX_GUIDE = N_("""【收件匣】會議助手送出的檔放在雲端硬碟的收件資料夾,這台電腦每分鐘去收一次。要收哪一個,看你用什麼送檔:
  · iPhone 會議助手 → iCloud 雲碟
  · Android 會議助手 → Google 雲端硬碟
  · Windows 電腦版 → OneDrive 首選,iCloud 雲碟、Google 雲端硬碟也可以
  · Mac 電腦版 → iCloud 雲碟首選,OneDrive、Google 雲端硬碟也可以
  可以選好幾個;沒選的不會去看。""")
INBOX_MISSING = {
    "icloud": (N_("  ⚠ 這台電腦找不到 iCloud 雲碟:請到「系統設定 → 你的名字 → iCloud → iCloud 雲碟」打開"),
               N_("  ⚠ 這台電腦找不到 iCloud 雲碟(%USERPROFILE%\\iCloudDrive):請先裝 iCloud for Windows、打開「iCloud 雲碟」")),
    "onedrive": (N_("  ⚠ 這台電腦找不到 OneDrive:請先裝 OneDrive、登入"),
                 N_("  ⚠ 這台電腦找不到 OneDrive:請先登入 OneDrive")),
    "gdrive": (N_("  ⚠ 這台電腦找不到 Google 雲端硬碟:請先裝「Google 雲端硬碟電腦版」、登入"),
               N_("  ⚠ 這台電腦找不到 Google 雲端硬碟:請先裝「Google 雲端硬碟電腦版」、登入")),
}


def ask_inboxes(found: dict[str, Path | None], windows: bool) -> dict[str, str]:
    """問要收哪幾個雲端硬碟、各自的收件資料夾(預設是那個雲端硬碟裡的 _WikiBox);至少要一個。
    首選(Windows 是 OneDrive、Mac 是 iCloud 雲碟)找得到就預設要收,其他預設不收。"""
    first = "onedrive" if windows else "icloud"
    order = [first] + [k for k in INBOX_KINDS if k != first]
    say(L(INBOX_GUIDE))
    while True:
        chosen: dict[str, str] = {}
        for k in order:
            name = L(INBOX_NAMES[k])
            if not yes(L("  要收 {name} 的檔嗎?", name=name), default=k == first and found.get(k) is not None):
                continue
            base = found.get(k)
            if base is None:
                say(L(INBOX_MISSING[k][1 if windows else 0]))
            while True:
                p = Path(pick(L("  {name} 裡的收件資料夾", name=name), True, str(base / INBOX_DIR) if base else ""))
                if str(p) not in ("", ".") and p.parent.is_dir():
                    break
                say(L("  找不到 {path},請再確認", path=p.parent))
            if not p.is_dir() and yes(L("  {path} 還沒有,要建立嗎?", path=p)):
                p.mkdir()
            if windows:
                # 「永遠保留在此裝置上」:收件匣裡的檔才會真的下載下來(程式碰到佔位檔也會自己要求下載,這是先做好的保險)
                subprocess.run(["attrib", "+P", str(p)], capture_output=True)
            chosen[k] = str(p)
        if chosen:
            return chosen
        say(L("  至少要收一個,請再選一次"))


# 安裝時建議的 scribe2md 同步資料夾名(手機 App 與電腦版共用的聲紋與名詞對照表;使用者 2026-10-29:不叫「聲紋同步」,
# 裡面不是只放聲紋):對外一律英文(spec §10.2),跟 _WikiBox 同一層;朋友可以改成自己的
SCRIBE_SYNC_DIR = "_ScribeSync"


def overlapping(p: Path, guarded: list[Path]) -> Path | None:
    """p 跟 guarded 裡哪一個重疊(相同、在裡面或包著它);都沒有回 None。判斷同 glossary.unsafe_out(config.paths_overlap)。"""
    for g in guarded:
        if paths_overlap(p, g):
            return g
    return None


def ask_scribe_sync(a: dict) -> str:
    """(選做)scribe2md 同步資料夾——手機與電腦共用聲紋、名詞對照表(安裝說明第 7 節):朋友自己選、寫進設定檔 [scribe2md] sync_dir
    (使用者 2026-10-29:預設目錄不可以是中文、讓客戶自己選)。沒做第 7 節就回空字串(不產生對照表)。
    對照表含真名,不可跟收件匣、原件資料夾、知識庫重疊(在裡面或包著它們),重疊就重問;還沒有就問要不要建。"""
    if not yes(L("【聲紋同步資料夾】有做安裝說明第 7 節(手機與電腦共用聲紋與名詞對照表)嗎?"), default=False):
        return ""
    inboxes = [Path(a[k]) for k in INBOX_KINDS if a.get(k)]
    guarded = [*inboxes, Path(a["wiki"]), Path(a["raw"])]
    while True:
        p = Path(pick(L("  聲紋同步資料夾(雲端硬碟裡、跟 _WikiBox 同一層;不可在 _WikiBox 裡)"), True,
                      str(inboxes[0].parent / SCRIBE_SYNC_DIR)))
        if (hit := overlapping(p, guarded)) is not None:
            say(L("  {path} 跟 {hit} 重疊(對照表含真名,會被收件或攝入),請換一個", path=p, hit=hit))
            continue
        if not p.parent.is_dir():
            say(L("  找不到 {path},請再確認", path=p.parent))
            continue
        break
    if not p.is_dir() and yes(L("  {path} 還沒有,要建立嗎?", path=p)):
        p.mkdir()
    return str(p)


def find_app_originals(clouds: dict[str, Path | None]) -> tuple[str, Path] | None:
    """手機會議助手 App 的原件資料夾在這台電腦上的位置:(設定檔的鍵, 路徑);沒看到回 None。
    iPhone 在 App 自己的 iCloud 容器(Mac 上與 iCloud 雲碟並排);自選資料夾的與 Android 可能是雲端硬碟最上層的 LLM_Wiki/Raw_Sources。
    只給 Mac 用:iCloud for Windows 上容器在哪、佔位檔請不請得下來都沒實測過(2026-12-25),Windows 的安裝先不問。"""
    tail = Path("LLM_Wiki") / "Raw_Sources"
    cands: list[tuple[str, Path]] = []
    if (ic := clouds.get("icloud")) is not None:
        cands += [("icloud", ic.parent / APP_ICLOUD / "Documents" / tail), ("icloud", ic / tail)]
    if (gd := clouds.get("gdrive")) is not None:
        cands.append(("gdrive", gd / tail))
    return next(((k, p) for k, p in cands if p.is_dir()), None)


def ask_originals(a: dict, clouds: dict[str, Path | None]) -> tuple[str, str] | None:
    """(選做)手機「行動知識庫」備份在雲端的原件,也複製一份到這台電腦的原件資料夾(設定檔 [originals],spec §3.8)。
    只有用得到的人才問:在這台電腦上看到 App 的原件資料夾,或知識庫接了 GitHub(手機也在整理)。只複製,不刪雲端那份。"""
    found = find_app_originals(clouds)
    if found is None and not shared_branch(Path(a["wiki"])):
        return None
    if not yes(L("【手機的原件】手機會議助手備份在雲端硬碟的 PDF、照片等原件,要也複製一份到這台電腦的原件資料夾嗎?"
                 "(只複製,不會刪掉雲端那份)"), default=found is not None):
        return None
    guarded = [Path(a[k]) for k in INBOX_KINDS if a.get(k)] + [Path(a["wiki"]), Path(a["raw"])]
    if a.get("scribe_sync"):
        guarded.append(Path(a["scribe_sync"]))
    while True:
        v = pick(L("  手機的原件資料夾(手機預設是 LLM_Wiki 裡的 Raw_Sources)"), True, str(found[1]) if found else "")
        if not v:
            say(L("  先不複製:之後要的話,重跑安裝、不要沿用原本的設定"))
            return None
        p = Path(v)
        if not p.is_dir():
            say(L("  找不到 {path},請再確認", path=p))
        elif (hit := overlapping(p, guarded)) is not None:
            say(L("  {path} 跟 {hit} 重疊,請換一個", path=p, hit=hit))
        else:
            break
    gd = clouds.get("gdrive")
    return ("gdrive" if gd is not None and p.is_relative_to(gd) else "icloud"), str(p)


# 知識庫還沒建:程式直接寫入固定的 CLAUDE.md 與 Wiki_Pages/index.md(wikitemplate.py,使用者 2026-12-24;
# 取代 2026-10-20 起「照講義的建庫提示詞請 claude 現寫」:每次內容不同、要花額度)。已經有的檔一個都不覆蓋。

# 講義沒有 git 的部分:朋友的庫由 wiki-feeder 代管 git(spec §5.13),這一節由程式固定補在 CLAUDE.md 最後,
# 不交給 claude 寫——它自己 commit 一筆,下一輪攝入就因「本機有沒驗證過的 commit」STOP(§5.6)
GIT_HEADING = N_("## 版本紀錄(wiki-feeder 代管 git)")
# 2026-12-24 起成對記號、帶版本(手機⇄電腦互換,跟 scribe2md-ios 約定):同一份 CLAUDE.md 也會被會議助手 App 的雲端排程讀,
# App 那段是 <!-- notetaker-inbox v2 --> … <!-- /notetaker-inbox -->。各自只動自己那段;沒改過才換新版,改過的先給人看
GIT_VERSION = 1
GIT_MARK = "<!-- wiki-agent:git v{v} -->"
GIT_END = "<!-- /wiki-agent:git -->"
# 認記號一定要連版本:App 代建的庫,規則內文就提到「`<!-- wiki-agent:git` 那段」
_GIT_MARK_RE = re.compile(r"<!-- wiki-agent:git v\d+ -->")
GIT_SCOPE = N_("**這一節只適用裝了 Wiki Agent(wiki-feeder)的電腦**:它自動攝入時,以及使用者在這台電腦上直接叫你整理、查詢時。"
               "雲端排程(會議助手 App 收 `_inbox/` 的那一段)不適用這一節,照 App 那一段 commit 與推送。")
# 還沒有 git 的庫:程式第一次攝入時 git init、遠端是執行狀態目錄裡的本機備份
GIT_BODY_LOCAL = N_("""這台電腦上的版本紀錄由 wiki-feeder 用 git 代管:第一次自動攝入時它會 `git init`,每一筆攝入一個 commit,
另外在它的執行狀態目錄留一份備份。收件匣的檔,wiki-feeder 會自動轉寫、放進原件資料夾的 `{pending}`、照本檔攝入。

- **不要自己執行 git**(init、add、commit、push、reset、checkout、stash 都不要),也不要動 `.git/`:
  wiki-feeder 只接受它自己驗證過的 commit,多出一筆別人的 commit,自動攝入會整個停下來等人處理
- 手動改的頁直接存檔就好,不必 commit:下一次自動攝入前,wiki-feeder 會先把它們存成一筆「手動修改快照」
- 自動攝入的 commit message 格式:`攝入:<原件檔名>——一句摘要`,body 列這次新增、擴充了哪些頁
- 要看某一頁的歷史、或要還原到之前的版本:告訴使用者,請他找幫他安裝 wiki-feeder 的人處理,不要自己動 git
""")
# 已經是 git 庫、遠端在外面(朋友自己 clone 的 GitHub 庫):不會 init、沒有本機備份,推到遠端
GIT_BODY_SHARED = N_("""這個資料夾已經是 git 庫,遠端在 GitHub 之類的地方。在這台電腦上由 wiki-feeder 代管:每一筆攝入一個 commit、
推到遠端的 `{branch}`,推之前先跟上遠端(雲端排程或別台電腦也可能在推)。收件匣的檔,wiki-feeder 會自動轉寫、
放進原件資料夾的 `{pending}`、照本檔攝入。

- 在這台電腦上**不要自己執行 git**(add、commit、push、pull、reset、checkout、stash 都不要),也不要動 `.git/`:
  wiki-feeder 只接受它自己驗證過的 commit,這台電腦上多出一筆別人的 commit,自動攝入會整個停下來等人處理
- 手動改的頁直接存檔就好,不必 commit:下一次自動攝入前,wiki-feeder 會先把它們存成一筆「手動修改快照」、推上去
- 自動攝入的 commit message 格式:`攝入:<原件檔名>——一句摘要`,body 列這次新增、擴充了哪些頁
- 要看某一頁的歷史、或要還原到之前的版本:告訴使用者,請他找幫他安裝 wiki-feeder 的人處理,不要自己動 git
""")
# 2026-12-24 以前補的那一節(沒有記號):留著原文與譯文,重跑安裝時認得出來、沒改過就換成新版
LEGACY_GIT_BODY = N_("""這個資料夾的版本紀錄由 wiki-feeder 用 git 代管:第一次自動攝入時它會 `git init`,每一筆攝入一個 commit,
另外在它的執行狀態目錄留一份備份。iPhone 丟進收件匣的檔,wiki-feeder 會自動轉寫、放進原件資料夾的 `{pending}`、照本檔攝入。

- **不要自己執行 git**(init、add、commit、push、reset、checkout、stash 都不要),也不要動 `.git/`:
  wiki-feeder 只接受它自己驗證過的 commit,多出一筆別人的 commit,自動攝入會整個停下來等人處理
- 手動改的頁直接存檔就好,不必 commit:下一次自動攝入前,wiki-feeder 會先把它們存成一筆「手動修改快照」
- 自動攝入的 commit message 格式:`攝入:<原件檔名>——一句摘要`,body 列這次新增、擴充了哪些頁
- 要看某一頁的歷史、或要還原到之前的版本:告訴使用者,請他找幫他安裝 wiki-feeder 的人處理,不要自己動 git
""")


def _pendings(pending: str) -> tuple[str, ...]:
    """程式寫那一節時待處理資料夾可能的名字:現在用的(朋友可以自訂,例如 inbox)與各版的預設名。"""
    return tuple(dict.fromkeys((pending, PENDING, LEGACY_PENDING, "_pending")))


def _legacy_section(pending: str, lang: str) -> str:
    return L(GIT_HEADING, lang) + "\n\n" + L(LEGACY_GIT_BODY, lang, pending=pending)


def git_section(pending: str = PENDING, branch: str | None = None, lang: str | None = None) -> str:
    """CLAUDE.md 最後那一節(成對記號包著)。branch 有值 = 已經是 git 庫、遠端在外面(GIT_BODY_SHARED)。"""
    body = (L(GIT_BODY_SHARED, lang, pending=pending, branch=branch) if branch
            else L(GIT_BODY_LOCAL, lang, pending=pending))
    return (f"\n{GIT_MARK.format(v=GIT_VERSION)}\n{L(GIT_HEADING, lang)}\n\n{L(GIT_SCOPE, lang)}\n\n{body}"
            f"{GIT_END}\n")


def has_git_section(text: str) -> bool:
    """三種語言的標題都算(換了語言重跑安裝,不再補一次);有記號也算。"""
    return bool(_GIT_MARK_RE.search(text)) or any(h in text for h in i18n.variants(GIT_HEADING))


def _git_block(text: str, pending: str) -> tuple[int, int] | None:
    """CLAUDE.md 裡代管 git 那一節的位置 (開頭, 結尾)。有記號照記號;舊的沒有記號,從標題到「舊版原文」結尾。
    原文對不上、或結尾的記號被刪掉,就到下一個標題或記號為止,不可把後面別人的段落(App 那段)一起換掉。
    找不到 → None。"""
    def guess(start: int) -> int:
        nxt = re.search(r"\n(?=## |<!-- )", text[start:])
        return start + nxt.start() + 1 if nxt else len(text)

    m = _GIT_MARK_RE.search(text)
    if m:
        end = text.find(GIT_END, m.end())
        if end < 0:
            heads = [m.end() + 1 + len(L(GIT_HEADING, x)) for x in i18n.LANGS
                     if text.startswith(L(GIT_HEADING, x), m.end() + 1)]
            return m.start(), guess(heads[0] if heads else m.end())
        stop = end + len(GIT_END)
        if stop < len(text) and text[stop] == "\n":
            stop += 1
        return m.start(), stop
    for lang in i18n.LANGS:
        h = text.find(L(GIT_HEADING, lang))
        if h < 0:
            continue
        for pend in _pendings(pending):
            legacy = _legacy_section(pend, lang)
            if text.startswith(legacy, h):
                return h, h + len(legacy)
        return h, guess(h + len(L(GIT_HEADING, lang)))      # 被改過的舊版
    return None


def _ours(block: str, pending: str, branches: tuple[str | None, ...]) -> bool:
    """這一段是不是程式寫的原樣(沒被人改過):跟任何語言、任何待處理名、這幾種分支寫法的程式輸出逐字相同才算。"""
    b = block.strip("\n")
    for lang in i18n.LANGS:
        for pend in _pendings(pending):
            if b == _legacy_section(pend, lang).strip("\n"):
                return True
            if any(b == git_section(pend, br, lang).strip("\n") for br in branches):
                return True
    return False


def add_git_section(wiki: Path, pending: str = PENDING, branch: str | None = None, ask=None) -> bool:
    """CLAUDE.md 最後補上(或換新版)代管 git 的一節。回傳有沒有改檔。
    已經是新版、內容也對 → 不動;程式寫的舊版原樣 → 換成新版;被人改過 → 列出來、問過(ask)才換,不問就不動。"""
    p = wiki / "CLAUDE.md"
    text = p.read_text(encoding="utf-8-sig")
    new = git_section(pending, branch)
    found = _git_block(text, pending)
    if found is None:
        with open(p, "a", encoding="utf-8", newline="\n") as f:
            f.write(("" if text.endswith("\n") else "\n") + new)
        return True
    start, end = found
    block = text[start:end]
    if block.strip("\n") == new.strip("\n"):
        return False
    if not _ours(block, pending, (None, "main", "master", branch)):
        say(L("  CLAUDE.md 裡「版本紀錄(wiki-feeder 代管 git)」那一節被改過,沒有自動換成新版。新版內容:"))
        say(new)
        if ask is None or not ask(L("  要換成新版嗎?(你改過的那幾句會被換掉)")):
            return False
    head = text[:start].rstrip("\n")
    p.write_text((head + "\n" if head else "") + new + text[end:].lstrip("\n"), encoding="utf-8", newline="\n")
    return True


def add_glossary_section(wiki: Path) -> bool:
    """CLAUDE.md 最後補上名詞校正表那一節(spec §5.14;使用者 2026-10-24:對照表是平常跟 AI 說哪場會議哪裡寫錯、
    一點一點累積的,朋友開 Claude 桌面版說「這裡寫錯」時讀的是 CLAUDE.md)。已經有就不動。回傳有沒有補。"""
    from wiki_feeder import glossary
    p = wiki / "CLAUDE.md"
    text = p.read_text(encoding="utf-8-sig")
    if glossary.has_rule(text):
        return False
    with open(p, "a", encoding="utf-8", newline="\n") as f:
        f.write(("" if text.endswith("\n") else "\n") + glossary.rule_section(i18n.get_lang()))
    return True


def refresh_git_section(wiki: Path, pending: str) -> None:
    """設定確定之後(兩個平台的 main 都叫,沿用舊設定檔也會到):已經有代管 git 那一節的,照現況換新版。
    電腦換手機(庫放上 GitHub、origin 換掉)之後重跑安裝,那一節才會從「第一次攝入會 git init」換成接遠端的寫法。
    沒改過的直接換;被人改過的列出新版、問過才換(add_git_section)。還沒有那一節的不在這裡問(ask_wiki 問過了)。"""
    p = wiki / "CLAUDE.md"
    if not p.is_file() or not has_git_section(p.read_text(encoding="utf-8-sig", errors="replace")):
        return
    if add_git_section(wiki, pending, shared_branch(wiki), ask=lambda q: yes(q, False)):
        say(L("  ✓ CLAUDE.md 的「版本紀錄」那一節換成新版"))


RULES_WAIT = 600   # 重跑安裝時最多等正在跑的那一筆攝入幾秒


def refresh_rules(cfg: Config, wait: float = RULES_WAIT) -> None:
    """設定確定之後動 CLAUDE.md 的兩件事(代管 git 那一節、名詞校正表),握著攝入的鎖做:重跑安裝時排程照樣在跑,
    攝入到一半 CLAUDE.md 變了會被當成「攝入動到規則檔」而 STOP,要人 resume 才恢復(2026-12-24 程式審查)。"""
    from wiki_feeder.collect import run_lock
    wiki = cfg.repo(cfg.target_repo).repo_dir
    end, told = time.monotonic() + wait, False
    while True:
        with run_lock(cfg.ingest_lock_path) as got:
            if got:
                refresh_git_section(wiki, cfg.pending_name)
                offer_glossary_section(wiki)
                return
        if time.monotonic() >= end:
            say(L("  還在整理,CLAUDE.md 這次先不動:等它做完(摘要信來了)再跑一次安裝"))
            return
        if not told:
            say(L("  程式正在整理一份檔案,等它做完再檢查 CLAUDE.md(最多等 10 分鐘)…"))
            told = True
        time.sleep(2)


def offer_glossary_section(wiki: Path) -> None:
    """設定確定之後才問(兩個平台的 main 都叫):沿用舊設定檔重跑安裝不會走 ask_wiki,放在那裡的話「當時沒補就重跑安裝」不成立。"""
    from wiki_feeder import glossary
    p = wiki / "CLAUDE.md"
    if p.is_file() and not glossary.has_rule(p.read_text(encoding="utf-8-sig", errors="replace")) and yes(
            L("  要在 CLAUDE.md 最後補上「名詞校正表」這一節嗎?(你跟 Claude 說會議頁哪裡寫錯時,它會順手記下來,"
              "之後整理會議就照正確寫法;建議要)")):
        add_glossary_section(wiki)
        say(L("  ✓ 已補上"))


def ignore_md_cache(wiki: Path) -> bool:
    """講義的規則把轉檔的中間產物放在 WIKI 的 .md_cache/:程式代管 git 時會被「手動修改快照」整包收進去,
    庫越長越大。.gitignore 補一行排除;已經有就不動。回傳有沒有補。"""
    p = wiki / ".gitignore"
    text = p.read_text(encoding="utf-8") if p.is_file() else ""
    if any(ln.strip() in (".md_cache", ".md_cache/", "/.md_cache/") for ln in text.splitlines()):
        return False
    with open(p, "a", encoding="utf-8", newline="\n") as f:
        f.write(("" if not text or text.endswith("\n") else "\n") + ".md_cache/\n")
    return True


def scaffold_wiki(wiki: Path, raw: Path, pending: str) -> list[str]:
    """建好 CLAUDE.md(安裝語言的固定範本＋代管 git 的一節)與 Wiki_Pages/index.md;缺哪個補哪個,
    已經有的絕不覆蓋(使用者 2026-10-20:原本可能已經有知識庫的建置)——獨佔建立,寫入前才有的也不蓋。回傳建了哪些。"""
    lang = i18n.get_lang()
    files = {"CLAUDE.md": wikitemplate.claude_md(lang, wiki, raw, pending) + git_section(pending),
             wikitemplate.INDEX: wikitemplate.index_md(lang)}
    made = []
    for rel, text in files.items():
        p = wiki / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(p, "x", encoding="utf-8", newline="\n") as f:
                f.write(text)
        except FileExistsError:
            continue
        made.append(rel)
    return made


# 手機會議助手 App 的原件資料夾(iCloud／Google 雲端硬碟的 LLM_Wiki/Raw_Sources):App 在裡面用 _pending/ 暫放原件、
# 寫 _moved.jsonl 收據;Mac、Windows 不分大小寫,_pending 與這裡的 _Pending 是同一個資料夾——
# 自動攝入會把 App 還沒同步完的原件當新檔拿走(使用者 2026-12-24:擋下,不只提醒;spec §5.13)
RAW_QUESTION = N_("【原件資料夾】Raw_Sources(主題群組是它底下的資料夾;與 WIKI 並排)")
APP_MARKS = ("_moved.jsonl",)
APP_PENDING = "_pending"
APP_TAIL = ("llm_wiki", "raw_sources")
APP_ICLOUD = "iCloud~tw~vli~scribe2md"      # App 的 iCloud 容器(Mobile Documents 底下)


def app_originals(raw: Path, sync_kind=None) -> bool:
    """raw 是不是手機 App 的原件資料夾:在 App 的 iCloud 容器裡、雲端同步資料夾裡的 LLM_Wiki/Raw_Sources、裡面有 App 的收據,
    或有一個剛好叫 _pending 的資料夾(列目錄比對原名:不分大小寫的磁碟上 (raw / "_pending").is_dir() 對 _Pending 也成立)。
    LLM_Wiki/Raw_Sources 只在雲端同步資料夾裡才算:電腦上自己照講義建的庫也可能叫這個名字。"""
    sync_kind = sync_kind or sync_kind_of
    if APP_ICLOUD in raw.parts:
        return True
    if tuple(x.casefold() for x in raw.parts[-2:]) == APP_TAIL and sync_kind(raw):
        return True
    try:
        names = set(os.listdir(raw))
    except OSError:
        return False
    return APP_PENDING in names or any(m in names for m in APP_MARKS)


APP_REFUSAL = N_("  {path} 是手機會議助手 App 的原件資料夾(App 在裡面暫放原件、寫收據),不能同時當 Wiki Agent 的原件資料夾:"
                 "請選另一個資料夾")


def not_app(raw: Path, wiki: Path) -> Path:
    """原件資料夾是手機 App 的就說明、請他另選,直到不是為止。"""
    while app_originals(raw):
        say(L(APP_REFUSAL, path=raw))
        raw = Path(pick(L(RAW_QUESTION), True,
                        str(wiki.parent / "Raw_Sources"))).resolve()
    return raw


def ask_wiki(default: str = "", out: dict | None = None) -> tuple[str, str]:
    """知識庫與原件資料夾;不存在就建(使用者 2026-10-20),沒有 CLAUDE.md 就寫入固定範本(2026-12-24)。
    原件資料夾不可是手機 App 的原件資料夾(app_originals)。
    在雲端同步資料夾裡就提醒(§5.15):知識庫照樣用的話 out["git_outside_reason"] 記下原因。"""
    out = {} if out is None else out
    while True:
        out.pop("git_outside_reason", None)     # 換了位置:上一個的原因不算
        w = Path(pick(L("【知識庫】WIKI 資料夾:知識庫本體,放規則檔 CLAUDE.md 與整理好的筆記(還沒有就直接用預設、會幫你建)"),
                      True, default))
        kind = sync_kind_of(w)
        if kind:
            if not keep_synced(w, kind, wiki=True):
                continue
            out["git_outside_reason"] = outside_reason(w, kind)
        if not w.is_dir():
            if not yes(L("  {path} 還沒有,要建立嗎?", path=w)):
                continue
            w.mkdir(parents=True)
        elif not settings_ok(w):      # 答「還沒有」卻指到下載來的資料夾
            continue
        break
    guess = w.parent / "Raw_Sources"
    while True:
        r = Path(pick(L(RAW_QUESTION), True, str(guess)))
        if app_originals(r):
            say(L(APP_REFUSAL, path=r))
            continue
        kind = sync_kind_of(r)
        if kind and not keep_synced(r, kind, wiki=False):
            continue
        if r.is_dir():
            break
        if yes(L("  {path} 還沒有,要建立嗎?", path=r)):
            r.mkdir(parents=True)
            break
    # 原件資料夾裡已經有中文舊名的系統資料夾(舊版裝的、照講義自己建的)就沿用,不另建英文的(使用者 2026-10-24)
    pending = folder_names(r)[PENDING]
    (r / pending).mkdir(exist_ok=True)
    if not (w / "CLAUDE.md").is_file():
        made = scaffold_wiki(w, r, pending)
        say(L("  ✓ 已建好 {files}(照固定範本;想改規則直接編輯 CLAUDE.md)", files=L("、").join(made)))
    finish_wiki(w, pending)
    return str(w), str(r)


def finish_wiki(w: Path, pending: str) -> None:
    """CLAUDE.md 已經在了:補代管 git 的一節(問過才補)、.gitignore 排除 .md_cache/。新建、已有的庫共用。
    已經有那一節的不在這裡換新版:設定確定之後 main 會叫 refresh_git_section,兩處都做會問兩次。"""
    text = (w / "CLAUDE.md").read_text(encoding="utf-8-sig", errors="replace")
    if not has_git_section(text) and yes(
            L("  要在 CLAUDE.md 最後補上「版本紀錄由 wiki-feeder 代管、不要自己執行 git」這一節嗎?(建議要)")):
        add_git_section(w, pending, shared_branch(w))
        say(L("  ✓ 已補上"))
    if ignore_md_cache(w):
        say(L("  ✓ .gitignore 補上 .md_cache/(轉檔的中間產物不進版本紀錄)"))


# -- 已經有知識庫:照它的 CLAUDE.md(使用者 2026-10-27) ----------------------------------------
# 「已經有 WIKI,那就應該直接讀取他的 CLAUDE.md 設定,不應該像現在問那麼多」;「用程式就可以判斷,不需要 AI,
# 程式分析不出來才改由 Claude 分析」;「寫的不同時要以 CLAUDE.md 為準……再次確認,使用者還是堅持他的,才以他的為準」。
# 路徑 token:空白、反引號、括號、中文標點隔開;含 / 或 \ 才算
_PATH_TOKEN = re.compile(r"[^\s`'\"<>()\[\]{}（）「」『』《》，、。；：！？*|]+")
# 反引號裡的整段也當成一個路徑:路徑含空格、括號時上面那個會切斷(原件資料夾不與知識庫並排,範本寫的是完整路徑)
_CODE_SPAN = re.compile(r"`([^`\n]+)`")
# 中文緊貼在路徑前面(「原始資料在../Raw_Sources/」):切掉前面的中文也試一次——「原始資料/會議/」這種本來就是相對路徑,兩個都留
_GLUED = re.compile(r"^[^\x00-\x7f]+(?=\.\.?[/\\]|~[/\\]|[A-Za-z]:[/\\]|[/\\])")
_RAW_WORDS = ("raw", "source", "原始", "原件", "素材")
# 新檔入口的說法:原件資料夾底下名字像這些的資料夾,當成 CLAUDE.md 規定的入口
_INBOX_WORDS = ("待處理", "待处理", "pending", "inbox", "incoming", "收件", "unprocessed")
# 知識庫裡不會是原件資料夾的地方(頁面、轉檔的中間產物、版本紀錄)
_NOT_RAW = ("wiki_pages", "pages", "wiki", ".md_cache", ".git", ".claude")


def claude_md_of(p: Path) -> Path:
    """給的是資料夾就找裡面的 CLAUDE.md。"""
    return p / "CLAUDE.md" if p.is_dir() else p


def mentioned_paths(wiki: Path, text: str) -> list[Path]:
    """CLAUDE.md 提到的路徑(相對的對知識庫資料夾解析;中文緊貼在路徑前面的切掉)。不看在不在。"""
    out: list[Path] = []
    for tok in _PATH_TOKEN.findall(text) + _CODE_SPAN.findall(text):    # 整段的排後面:原本認得出的照舊優先
        if "://" in tok or ("/" not in tok and "\\" not in tok):
            continue
        for t in (tok, _GLUED.sub("", tok)):
            p = Path(t.replace("\\", "/").rstrip(".,:;")).expanduser()
            try:
                p = (p if p.is_absolute() else wiki / p).resolve()
            except (OSError, RuntimeError, ValueError):
                continue
            if p not in out:
                out.append(p)
    return out


def raw_candidates(wiki: Path, text: str) -> list[Path]:
    """CLAUDE.md 提到、磁碟上真的有的原件資料夾:提到的路徑往上找第一層名字像原件資料夾的(raw、Raw_Sources、原始資料…)。"""
    wiki = wiki.resolve()
    found: list[Path] = []
    for p in mentioned_paths(wiki, text):
        if p.is_relative_to(wiki) and any(x.lower() in _NOT_RAW for x in p.relative_to(wiki).parts):
            continue
        for c in (p, *p.parents):
            if c == wiki or c in wiki.parents:
                break
            if any(w in c.name.lower() for w in _RAW_WORDS):
                if os.path.isdir(c) and c not in found:    # 不用 c.is_dir():整段當路徑時名字太長會丟 OSError
                    found.append(c)
                break
    return found


def with_pending(names: dict[str, str], pending: str) -> dict[str, str]:
    """待處理資料夾換成 pending;捨棄、收件區撞名(不分大小寫,磁碟上是同一個)就換成另一套系統名。"""
    out = {**names, PENDING: pending}
    for k in (DISCARD, INTAKE):
        if out[k].casefold() == pending.casefold():
            out[k] = LEGACY[k] if out[k] == k else k
    return out


def claude_md_folders(raw: Path, wiki: Path, text: str) -> tuple[dict[str, str], str]:
    """新檔入口照 CLAUDE.md(使用者 2026-10-27:「已經有 WIKI,目錄本來就不應該限定」):寫的是原件資料夾底下的
    某個資料夾(raw/inbox/)就用它;寫 _待處理 就三個系統資料夾都用舊名、寫 _Pending 就英文;都沒寫照磁碟(folder_names)。
    回傳 (系統資料夾名, CLAUDE.md 寫的入口名;沒寫就空字串)。"""
    raw = raw.resolve()
    for p in mentioned_paths(wiki.resolve(), text):
        if (p.parent == raw and p.name not in SYSTEM_DIRS and custom_dir_ok(p.name)
                and any(w in p.name.lower() for w in _INBOX_WORDS)):
            return with_pending(folder_names(raw), p.name), p.name
    old, new = LEGACY_PENDING in text, PENDING in text
    if old != new:
        names = {k: LEGACY[k] for k in LEGACY} if old else {k: k for k in LEGACY}
        return names, names[PENDING]
    return folder_names(raw), ""


# 程式找不到(或找到好幾個)原件資料夾時,才請 claude 讀一次;只給讀檔的工具,回來的路徑一樣要在磁碟上才收
RAW_PROMPT = N_("""讀這個資料夾裡的 CLAUDE.md,找出它規定的原始資料(原件)資料夾在哪裡。
只回一行 JSON、不要其他字:{"raw": "原件資料夾的路徑(完整路徑,或相對於這個資料夾);CLAUDE.md 沒寫就空字串"}
不要建檔、不要改檔、不要執行任何指令。這是安裝程式在背景送的,沒有人能回答問題。""")


def claude_find_raw(claude: Path, wiki: Path, run=subprocess.run) -> Path | None:
    args = [str(claude), "-p", "--setting-sources", "user,project", "--output-format", "json", "--no-session-persistence",
            "--max-budget-usd", "1",
            "--tools", "Read,Glob,Grep", "--allowedTools", "Read", "Glob", "Grep"]
    try:
        r = run(args, cwd=wiki, input=L(RAW_PROMPT), capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=300)
        said = str(json.loads(r.stdout).get("result") or "")
        m = re.search(r"\{.*\}", said, re.S)
        raw = str(json.loads(m.group(0)).get("raw") or "").strip() if m else ""
    except (OSError, subprocess.TimeoutExpired, ValueError, AttributeError):
        return None
    if not raw:
        return None
    p = Path(raw.replace("\\", "/")).expanduser()
    p = (p if p.is_absolute() else wiki / p).resolve()
    return p if p.is_dir() and p != wiki.resolve() else None


def insist(md, mine):
    """跟 CLAUDE.md 寫的不同:再問一次,預設用 CLAUDE.md 的;回 n 才算堅持、照他的(使用者 2026-10-27)。"""
    if mine == md:
        return md
    say(L("  跟 CLAUDE.md 寫的不同:CLAUDE.md 是 {md},你選的是 {path}。自動攝入照 CLAUDE.md 的規則做,通常它是對的",
          md=md, path=mine))
    return md if yes(L("  改用 CLAUDE.md 的 {md} 嗎?(n = 堅持用 {path})", md=md, path=mine)) else mine


ZIP_WARNING = N_("  ⚠️ 這個資料夾看起來是從 GitHub 下載的(有手機 App 或接 GitHub 時留下的檔案或規則),但沒有版本紀錄(.git)——"
                 "多半是用網頁的「Download ZIP」下載的。照這樣用的話,程式會另外建一份版本紀錄,跟 GitHub 上的從此分開,"
                 "手機那邊看不到電腦整理的頁、電腦也收不到手機的。\n"
                 "  建議:改用 git clone https://github.com/<帳號>/<repo>.git 下載到電腦,再重跑一次安裝、選那個資料夾。")


SETTINGS_WARNING = N_("  ⚠️ 這個知識庫裡有會被 Claude Code 或 git 當成設定、照著執行的檔:{items}{more}。\n"
                      "  自己放的沒關係;知識庫是從 GitHub 下載來的、又不是你放的,就先刪掉(GitHub 上的也要),再選一次。手機 App 不會放這種東西。\n"
                      "  (照用的話,這些檔每次整理都會在這台電腦上執行。用 git clone 接 GitHub 的庫,第一次自動整理時程式還會再擋一次;其他的之後不會再檢查。)")


def settings_ok(wiki: Path) -> bool:
    """既有的資料夾裡有會被當成設定執行的檔:列出來問是不是自己放的,預設不用。看磁碟、不看有沒有 .git:
    Download ZIP 下載的一樣查。要在安裝程式自己叫 claude 之前:claude -p 在沒信任過的資料夾也會跑
    .claude/settings.json 的 hook(2026-12-24 資安審查實測)。"""
    from wiki_feeder import remotegate
    bad = remotegate.disk_problems(wiki)
    if not bad:
        return True
    say(L(SETTINGS_WARNING, **remotegate.listed(bad)))
    return yes(L("  這些都是你自己放的、要照這樣用嗎?"), False)


def downloaded_without_git(wiki: Path, text: str) -> bool:
    """手機換電腦時用了 Download ZIP:有 App 或接 GitHub 才有的東西(_filing.jsonl、_inbox/、App 附錄段的記號、
    我們接遠端那種寫法的「版本紀錄」一節),卻沒有 .git。2026-12-24 跟 scribe2md-ios 討論:光靠說明文字擋不住,
    這樣裝下去程式會自己 git init、接本機備份,跟 GitHub 分開而且不報錯。只有我們本機寫法那一節的不算(新建的庫第一次攝入前就是這樣)。"""
    if (wiki / ".git").exists():
        return False
    shared = any(L(GIT_BODY_SHARED, lang).split("\n")[0] in text for lang in i18n.LANGS)
    return (wiki / "_filing.jsonl").exists() or (wiki / "_inbox").is_dir() or "<!-- notetaker-inbox" in text or shared


def ask_existing_wiki(default: str, claude: Path | None,
                      out: dict | None = None) -> tuple[str, str, dict[str, str]] | None:
    """已經有知識庫:問 CLAUDE.md 在哪,原件資料夾與新檔入口照它寫的(程式看不出來才請 claude 讀)。
    使用者改的跟 CLAUDE.md 不同時再問一次,預設用 CLAUDE.md 的;還是堅持才照他的。回 None = 改成新建。"""
    while True:
        md = claude_md_of(Path(pick(L("【CLAUDE.md】你的知識庫裡的 CLAUDE.md(或知識庫資料夾)"), False, default)))
        try:
            text = md.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            say(L("  讀不到 {path}", path=md))
            if not yes(L("  要再選一次嗎?(n = 改成新建一個知識庫)")):
                return None
            continue
        if not settings_ok(md.parent):      # 要在下面叫 claude 讀 CLAUDE.md 之前
            continue
        if not downloaded_without_git(md.parent, text):
            break
        say(L(ZIP_WARNING))
        if yes(L("  還是要照這樣用嗎?(會另外建一份版本紀錄,跟 GitHub 上的分開)"), False):
            break
    wiki = md.parent.resolve()
    found = raw_candidates(wiki, text)
    md_raw = found[0] if len(found) == 1 else None
    if md_raw is None and claude:
        say(L("  程式從 CLAUDE.md 看不出原件資料夾,請 Claude 讀一次(十幾秒,用你的 Claude 額度)…"))
        md_raw = claude_find_raw(claude, wiki)
    if md_raw is None:
        say(L("  CLAUDE.md 裡找不到存在的原件資料夾,請自己選"))
        raw = Path(pick(L(RAW_QUESTION), True,
                        str(wiki.parent / "Raw_Sources"))).resolve()
    else:
        raw = md_raw
    if app_originals(raw):
        raw, md_raw = not_app(raw, wiki), None      # CLAUDE.md 寫的那個不能用:之後不再勸他改回去
    out = {} if out is None else out
    kind = sync_kind_of(wiki)
    if kind:
        # 已經有的知識庫:換位置要他自己搬(安裝程式不搬檔)
        if not keep_synced(wiki, kind, wiki=True):
            move_first(wiki)
        out["git_outside_reason"] = outside_reason(wiki, kind)
        if (wiki / ".git").is_dir():
            say(L("  知識庫裡原本的 .git 會在第一次攝入時整個搬過去(歷史照留)"))
    names, md_pending = claude_md_folders(raw, wiki, text)
    say(L("  知識庫:{path}", path=wiki))
    say(L("  原件資料夾:{path}", path=raw))
    say(L("  新檔入口:{path}", path=raw / names[PENDING]))
    if not yes(L("  照 CLAUDE.md 這樣設定對嗎?")):
        v = Path(pick(L(RAW_QUESTION), True, str(raw))).resolve()
        raw = insist(md_raw, v) if md_raw is not None else v
        while not custom_dir_ok(v := ask(L("【新檔入口】原件資料夾底下放新檔的資料夾"), names[PENDING])):
            say(L("  {name} 不能當資料夾名(要一層、不可以 . 開頭、不可以有 \\ / : * ? \" < > |)", name=v))
        names = with_pending(names, insist(md_pending, v) if md_pending else v)
    raw = not_app(raw, wiki)     # 上面「不對」那裡可能改選了別的資料夾:再查一次
    kind = sync_kind_of(raw)
    if kind and not keep_synced(raw, kind, wiki=False):
        move_first(raw)
    if not raw.is_dir():
        if not yes(L("  {path} 還沒有,要建立嗎?", path=raw)):
            return None
        raw.mkdir(parents=True)
    (raw / names[PENDING]).mkdir(exist_ok=True)
    finish_wiki(wiki, names[PENDING])
    return str(wiki), str(raw), names


def ask_library(default_new: str, existing: Path | None, claude: Path | None,
                out: dict | None = None) -> tuple[str, str, dict[str, str] | None]:
    """設定的第一題(使用者 2026-10-27):已經有知識庫就照它的 CLAUDE.md,沒有才走新建(ask_wiki)。
    回傳 (知識庫, 原件資料夾, 系統資料夾名);名字是 None 就照磁碟(render_config 用 folder_names)。"""
    if yes(L("【知識庫】你已經有 LLM Wiki(有 CLAUDE.md 的知識庫資料夾)了嗎?"), existing is not None):
        got = ask_existing_wiki(str(existing / "CLAUDE.md") if existing else "", claude, out)
        if got:
            return got
        say(L("  改成新建一個知識庫"))
    w, r = ask_wiki(default_new, out)
    return w, r, None


# Scribe2MD 選裝(使用者 2026-10-29:「scribe2md 是可以節省 TOKEN 不安裝也OK」,spec §4.8);2026-11-07 起改由安裝程式
# 從 wiki-agent 的 Release 下載核心(§4.9)。兩個平台共用
CORE_QUESTION = N_("【轉寫】要下載安裝 Scribe2MD 嗎?(選裝,約 1 GB:錄音、影片要靠它才會處理;文件與圖片不裝也能讀,只是較花 token、Office 文件裡的圖讀不到。之後要裝,再跑一次安裝就好)")


def core_root(home: Path) -> Path:
    return scribe_root_for(sys.platform, home, os.environ)


def installed_core(home: Path) -> str:
    """Scribe2MD 的固定入口問得出版本就回它的路徑,否則空字串。"""
    exe = doc2md.entry_exe(core_root(home), sys.platform)
    info = doc2md.probe(exe, 60)
    if info is None:
        return ""
    say(L("【轉寫】找到 Scribe2MD {version}:{path}", version=info.get("version", "?"), path=exe))
    return str(exe)


def offer_core(home: Path) -> str:
    """問要不要下載安裝 Scribe2MD;裝好回固定入口,不裝或放棄回空字串(錄音、影片要裝了才處理,§4.8)。"""
    if not yes(L(CORE_QUESTION), default=False):
        return ""
    while True:
        try:
            info = scribecore.install(core_root(home), state_dir_for(sys.platform, home, os.environ) / "downloads",
                                      say, platform=sys.platform)
        except scribecore.CoreError as e:
            say(L("  {e}", e=e))
            if not yes(L("  再試一次?(n = 先不裝 Scribe2MD,之後再跑一次安裝補上)")):
                return ""
            continue
        say(L("  Scribe2MD {version} 裝好了", version=info.get("version", "?")))
        return str(doc2md.entry_exe(core_root(home), sys.platform))


def ask_doc2md(home: Path) -> str:
    """【轉寫】Scribe2MD 的固定入口能用就用它;沒有的話找舊版電腦版(meeting-scribe 解壓的資料夾)照舊試轉;
    都沒有就問要不要下載安裝 Scribe2MD,不裝回空字串。"""
    if exe := installed_core(home):
        return exe
    roots = [home, home / "Desktop", home / "Downloads", home / "Documents", Path("C:/")]
    found = find_doc2md([r for r in roots if r.is_dir()])
    if not found:
        return offer_core(home)
    while True:
        say(L("【轉寫】找到這些 meeting-scribe 的 doc2md:"))
        for i, p in enumerate(found, 1):
            say(f"  {i}. {p}")
        v = input(L("  輸入編號(直接按 Enter = 1);不是這些就貼上 doc2md.exe 的路徑,輸入 0 開選擇視窗:")).strip().strip('"')
        v = v or "1"
        exe = found[int(v) - 1] if v.isdigit() and 0 < int(v) <= len(found) else None if v == "0" else Path(v)
        if exe is None:
            exe = Path(pick(L("doc2md.exe 在 meeting-scribe 資料夾的 .venv\\Scripts 底下"), False) or ".")
        say(L("  試轉一個小檔(最多幾十秒)…"))
        ok, msg = check_doc2md(exe)
        say(L("  {path}:{msg}", path=exe, msg=msg))
        if ok:
            return str(exe)
        if not yes(L("  再試一次?(n = 改成下載 Scribe2MD 或先不裝)")):
            return offer_core(home)


def ask_mail(default: str = "") -> tuple[str, str]:
    say(L("【摘要信】每天把處理了什麼寄給你。要用 Gmail,而且要先開「兩步驟驗證」、產生「應用程式密碼」。"))
    frm = ask(L("  寄件的 Gmail(先不設定就輸入 -)") if default else L("  寄件的 Gmail(先不設定就直接按 Enter)"), default)
    if frm == "-":
        frm = ""
    if not frm:
        say(L("  先不寄信:之後要寄,重跑 Install.bat 就好"))
        return "", ""
    to = ask(L("  收件信箱"), frm)
    return frm, to


def save_password(account: str) -> None:
    import getpass

    import keyring
    pw = getpass.getpass(L("  Gmail 的應用程式密碼(16 個字,打字時不會顯示):")).replace(" ", "")
    keyring.set_password(SMTP_SERVICE, account, pw)


def reuse_config(path: Path, state: Path, lang: str) -> Config | None:
    """已經有設定檔:給他看、問要不要沿用。沿用但剛選了別的語言,就只改 [general] language(兩支共用)。"""
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8-sig")
    say(L("\n已經有設定檔 {path}:", path=path))
    say(text)
    if not yes(L("沿用這份(不重填)?")):
        return None
    try:
        cfg = Config.from_file(path, state)
        if cfg.lang != lang:
            cfg = write_config(set_config_lang(text, lang), state)
        return cfg
    except ConfigError as e:
        say(L("✗ 這份讀不了:{e}\n  請重填", e=e))
        return None


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-X", "utf8", "-m", "wiki_feeder", *args], cwd=REPO,
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def check_remote(run_cli) -> None:
    """接 GitHub 的知識庫(手機⇄電腦互換):用背景排程的環境試讀、試推,不行就當場說怎麼辦,不等裝好才每輪推送失敗。
    沒接 GitHub 的不印標題。"""
    r = run_cli("remote-check")
    out = (r.stdout + r.stderr).strip()
    if r.returncode == 0 and "✓" not in out:
        return
    say(L("\n=== 背景排程推得上 GitHub 嗎 ==="))
    say(out)


# -- 主流程 ----------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="winsetup", description=L("wiki-feeder 第一次安裝的問答"))
    ap.add_argument("--no-schedule", action="store_true", help=L("不裝排程(實測用)"))
    args = ap.parse_args(argv)
    home = Path.home()
    state = state_dir_for(sys.platform, home, os.environ)
    path = state / CONFIG_FILE

    lang = entry_lang() or ask_lang(config_lang(path) or i18n.detect())
    if os.name == "nt":
        locked = lock_down(REPO, home)
        if locked:
            say(locked)
    say(L("=== 檢查 Claude Code ==="))
    claude = find_claude(home)
    if not claude:
        say(L("✗ 找不到 claude。請先裝 Claude Code(官方安裝程式),裝好後再跑一次 Install.bat"))
        return 1
    status = claude_status(claude)
    if not status.get("loggedIn"):
        say(L("✗ Claude Code 還沒登入。請開一個新的命令視窗打 claude 登入你自己的帳號,再跑一次 Install.bat"))
        return 1
    say(L("✓ {path}(已登入)", path=claude))

    cfg = reuse_config(path, state, lang)
    while cfg is None:
        say(L("\n=== 設定(每一題都可以貼上路徑;路徑有預設值時直接按 Enter) ==="))
        a = {"lang": lang}
        a["wiki"], a["raw"], a["folders"] = ask_library(str(default_wiki(home)),
                                                        find_wiki(home, (Path("C:/"), Path("D:/"))), claude, a)
        a.update(ask_inboxes(find_clouds_windows(home, dict(os.environ), syncdirs.probe("win32").labels), True))
        a["scribe_sync"] = ask_scribe_sync(a)
        a["label"] = ask(L("【知識庫名稱】摘要信上顯示的名字"), L("知識庫"))
        a["doc2md"] = ask_doc2md(home)
        a["mail_from"], a["mail_to"] = ask_mail(mail_default(status))
        a["claude"] = str(claude)          # 一律寫:排程底下的 PATH 不一定跟命令視窗一樣
        try:
            text = render_config(a)
            cfg = write_config(text, state)
        except (ValueError, ConfigError) as e:
            say(L("✗ {e}\n  請重填", e=e))
            continue
        say(L("\n✓ 已寫入 {path}", path=path))
    refresh_rules(cfg)

    if cfg.mail_from:
        say(L("\n=== 寄信 ==="))
        while True:
            if yes(L("要(重新)輸入 Gmail 應用程式密碼嗎?"), True):
                save_password(cfg.mail_from)
            r = run_cli("test-mail")
            say((r.stdout + r.stderr).strip())
            if r.returncode == 0 or not yes(L("沒寄成功,要再輸入一次密碼嗎?")):
                break

    say(L("\n=== 讀得到收件匣嗎 ==="))
    r = run_cli("collect", "--list")
    say((r.stdout + r.stderr).strip() or L("(沒有任何輸出:不算通過)"))
    check_remote(run_cli)

    if args.no_schedule:
        say(L("\n(--no-schedule:不裝排程)"))
        return 0
    say(L("\n=== 裝排程(每分鐘一輪) ==="))
    import importlib.util
    spec = importlib.util.spec_from_file_location("winsched", REPO / "scripts" / "winsched.py")
    ws = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ws)
    ws.install(state)
    say(L("\n✓ 安裝完成。一分鐘後程式就開始自己跑;往 _WikiBox 丟一個檔,幾分鐘後知識庫裡會多一頁。"))
    say(L("  看紀錄:%LOCALAPPDATA%\\wiki-feeder\\logs\\feeder.log;停掉排程:Remove-Schedule.bat;更新程式:Update.bat"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
