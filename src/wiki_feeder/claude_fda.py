"""Claude Code 升版後的「完整磁碟取用權限」(使用者 2026-11-28,spec §7.7「Claude Code 升版後的權限」)。

macOS 的隱私權授權綁在執行檔路徑上;Homebrew 裝的 Claude Code 路徑裡有版本號
(Homebrew 的 Caskroom 底下 `<版本>/claude`),每升一版就是一個沒授權的新程式,
Claude Code 的背景工作階段碰到 OneDrive／Google 雲端硬碟／iCloud 就跳視窗或讀不到。
這一項 macOS **不跳「允許」視窗**,只把新程式加進清單、開關關著,要人到系統設定裡打開。

沒打開時大部分功能照常:攝入、修理、ssh 進來開的 claude,權限都算在已授權的 python／sshd 頭上;
只有 claude 自己當「負責程式」的背景工作階段(`claude daemon` 叫起的)碰到受保護的資料夾才被擋。
所以**只在真的碰壁時才找人**(使用者 2026-12-04,取代 11-28 的「一升版就提醒」):看門狗每輪看 claude 實際的路徑
在系統 TCC 資料庫裡是不是已經打開;沒有就讀 tccd 的 log(`hits`),看有沒有權限請求算在這個路徑頭上、沒被允許。
碰壁了才:(1) 清單裡沒有就用 launchd 直接啟動新版 claude,讓它的 SessionStart hook 碰兩個只受完整磁碟取用權限
保護的資料夾 → macOS 把它加進清單(`warm`;從看門狗的 python 叫,算的是 python);(2) 在 Mac 畫面上打開那一頁設定;
(3) 寄信請使用者到 Mac 前面(或 VNC)把它打開,每天一封直到打開。寄過 🛑 的,打開之後寄 ✅。
只管 claude 這一個程式,其他程式的權限不管(使用者 2026-11-28)。
"""
from __future__ import annotations

import json
import os
import plistlib
import re
import shutil
import sqlite3
import subprocess
import time
from pathlib import Path

from .config import Config

TCC_DB = Path("/Library/Application Support/com.apple.TCC/TCC.db")   # 系統層的;看門狗的 python 有完整磁碟取用權限才讀得到
SERVICE = "kTCCServiceSystemPolicyAllFiles"
GRANTED = 2
STATE_FILE = "claude_fda.json"
WARM_DIR = "claude-fda"
LABEL = "tw.vli.wiki-feeder.claude-fda"
WARM_WAIT = 180          # 等 hook 寫完結果的上限(秒);新下載的執行檔第一次跑,macOS 會先做安全掃描
MAX_WARMS = 3            # 同一個路徑最多試幾次讓它進清單
WARM_GAP = 3600          # 兩次之間至少隔多久(每次叫一次 haiku,約 US$0.002)
PANE_URL = "x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension?Privacy_AllFiles"
# 只受完整磁碟取用權限保護、不是雲端硬碟的資料夾(碰雲端硬碟會另外跳「取用 OneDrive 管理的檔案」的視窗)
TOUCH = ("Library/Safari", "Library/Mail")
DONE = "done"
# 碰壁偵測:讀 tccd 的 log(`log show`),權限請求的三行用 msgID 串起來——ATTRIBUTION 寫負責程式、CTX 寫哪一項權限、
# RESULT 寫結果(2 = 允許)。跳視窗等人回答時可能還沒有 RESULT,所以「沒有允許的結果」都算碰壁
LOG_PREDICATE = ('process == "tccd" AND (eventMessage CONTAINS "AUTHREQ_ATTRIBUTION" '
                 'OR eventMessage CONTAINS "AUTHREQ_CTX" OR eventMessage CONTAINS "AUTHREQ_RESULT")')
SCAN_MARGIN = 10         # 只看到「現在減 10 秒」:剛發出的請求可能還沒寫 RESULT,留到下一輪連同結果一起看
SCAN_MAX = 6 * 3600      # 最多往回看多久(看門狗停過很久時,log show 一次掃太多)
SCAN_TIMEOUT = 120
_MSGID = re.compile(r"msgID=([0-9.]+)")
_RESPONSIBLE = re.compile(r"responsible=\{[^}]*?responsible_path=([^,}]+)")
_SERVICE = re.compile(r"service=(\w+)")
_AUTH = re.compile(r"authValue=(\d+)")
# 信裡怎麼稱呼被擋的那一項(沒列的照 macOS 的名字寫)
SERVICE_NAMES = {"kTCCServiceSystemPolicyAllFiles": "完整磁碟取用權限保護的資料夾",
                 "kTCCServiceFileProviderDomain": "OneDrive／雲端硬碟管理的檔案"}


def claude_path(cfg: Config) -> str:
    """claude 實際的執行檔(解開 /opt/homebrew/bin/claude 這種連結);找不到回空字串。"""
    exe = cfg.claude_cmd[0] if cfg.claude_cmd else ""
    found = shutil.which(exe) if exe else None
    return os.path.realpath(found) if found else ""


def fda_value(path: str, db: Path = TCC_DB) -> int | None:
    """這個執行檔在清單裡的開關:2 = 打開;0 = 在清單裡但關著;None = 清單裡沒有。讀不到資料庫就丟例外。"""
    con = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=5)
    try:
        row = con.execute("SELECT auth_value FROM access WHERE service = ? AND client = ?", (SERVICE, path)).fetchone()
    finally:
        con.close()
    return None if row is None else int(row[0])


def load(cfg: Config) -> dict:
    try:
        s = json.loads((cfg.state_dir / STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return s if isinstance(s, dict) else {}


def save(cfg: Config, s: dict) -> None:
    p = cfg.state_dir / STATE_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def hook_script(result: Path) -> str:
    lines = ["#!/bin/zsh", f"OUT='{result}'", "{"]
    for rel in TOUCH:
        lines.append(f'  echo "== $HOME/{rel}"; /bin/ls "$HOME/{rel}" 2>&1 | /usr/bin/head -2')
    lines += [f"  echo {DONE}", '} > "$OUT" 2>&1', ""]
    return "\n".join(lines)


def job_args(path: str, hook: Path) -> list[str]:
    """launchd 的 ProgramArguments:**第一個一定是 claude 本身**——launchd 直接啟動的程式才是權限的「負責程式」,
    它的 hook 碰受保護的資料夾才會記在 claude 頭上。`--setting-sources project` 加上空的工作目錄:不載入
    使用者自己的 hook 與設定,只有 --settings 這一個。"""
    settings = {"hooks": {"SessionStart": [{"hooks": [
        {"type": "command", "command": f"/bin/zsh '{hook}'", "timeout": 60}]}]}}
    return [path, "-p", "只回答 ok", "--model", "haiku", "--tools", "", "--setting-sources", "project",
            "--settings", json.dumps(settings, ensure_ascii=False)]


def warm(cfg: Config, path: str) -> str:
    """讓新版 claude 進「完整磁碟取用權限」的清單(開關關著;macOS 不跳視窗)。回傳一行結果給 log／信。"""
    d = cfg.state_dir / WARM_DIR
    d.mkdir(parents=True, exist_ok=True)
    result, hook, plist = d / "result.txt", d / "touch.sh", d / "job.plist"
    result.unlink(missing_ok=True)
    hook.write_text(hook_script(result), encoding="utf-8")
    # 新下載的執行檔第一次從 launchd 跑會卡住不動(2026-11-28 實測;推測是 macOS 第一次執行的安全掃描,沒查證):
    # 直接跑一次 --version 花 17 秒、之後 launchd 就正常——先在這裡跑掉(全新的複製檔實跑 warm 有效)
    try:
        subprocess.run([path, "--version"], capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        pass
    with open(plist, "wb") as f:
        plistlib.dump({"Label": LABEL, "ProgramArguments": job_args(path, hook), "WorkingDirectory": str(d),
                       "StandardOutPath": str(d / "out.txt"), "StandardErrorPath": str(d / "out.txt"),
                       "RunAtLoad": True}, f)
    domain = f"gui/{os.getuid()}"   # type: ignore[attr-defined]  # 只在 Mac 跑(owner 設定才打開)
    subprocess.run(["launchctl", "bootout", f"{domain}/{LABEL}"], capture_output=True)
    r = subprocess.run(["launchctl", "bootstrap", domain, str(plist)], capture_output=True, text=True)
    if r.returncode:
        return f"launchctl bootstrap 失敗:{(r.stderr or r.stdout).strip()[:200]}"
    try:
        deadline = time.monotonic() + WARM_WAIT
        while time.monotonic() < deadline:
            if DONE in _read(result):
                return "新版 claude 碰過受保護的資料夾:" + " ".join(_read(result).split())[:300]
            time.sleep(2)
        return f"等了 {WARM_WAIT} 秒新版 claude 的 hook 都沒跑完(out.txt:{_read(d / 'out.txt')[-200:]!r})"
    finally:
        subprocess.run(["launchctl", "bootout", f"{domain}/{LABEL}"], capture_output=True)


def parse_hits(text: str, path: str) -> list[tuple[str, str]]:
    """從 tccd 的 log 挑出「負責程式是 path、沒被允許」的權限請求,回傳 [(時間, 權限項目)]。
    只認 responsible_path(負責程式),不認 accessing(碰檔案的那個):從已授權的 python 叫 claude,
    accessing 是 claude、responsible 是 python,那不算碰壁。"""
    attr: dict[str, str] = {}
    service: dict[str, str] = {}
    allowed: set[str] = set()
    for line in text.splitlines():
        m = _MSGID.search(line)
        if not m:
            continue
        mid = m.group(1)
        if "AUTHREQ_ATTRIBUTION" in line:
            r = _RESPONSIBLE.search(line)
            if r and r.group(1).strip() == path:
                attr[mid] = line[:19]
        elif "AUTHREQ_CTX" in line:
            sv = _SERVICE.search(line)
            if sv:
                service[mid] = sv.group(1)
        elif "AUTHREQ_RESULT" in line:
            a = _AUTH.search(line)
            if a and int(a.group(1)) == GRANTED:
                allowed.add(mid)
    return [(ts, service.get(mid, "?")) for mid, ts in attr.items() if mid not in allowed]


def hits(path: str, since: float, until: float) -> list[tuple[str, str]]:
    """這段時間(本機時間)tccd 記下的碰壁。`log show` 失敗丟例外(看門狗只記 log、不推進掃描位置)。"""
    fmt = "%Y-%m-%d %H:%M:%S"
    r = subprocess.run(["/usr/bin/log", "show", "--style", "compact", "--predicate", LOG_PREDICATE,
                        "--start", time.strftime(fmt, time.localtime(since)),
                        "--end", time.strftime(fmt, time.localtime(until))],
                       capture_output=True, text=True, errors="replace", timeout=SCAN_TIMEOUT)
    if r.returncode:
        raise RuntimeError(f"log show 失敗:{(r.stderr or r.stdout).strip()[:200]}")
    return parse_hits(r.stdout, path)


def describe(found: list[tuple[str, str]]) -> str:
    """碰壁紀錄寫成信裡的一段(最多列 5 筆)。"""
    lines = [f"- {ts}:{SERVICE_NAMES.get(sv, sv)}" for ts, sv in found[:5]]
    if len(found) > 5:
        lines.append(f"- ……另外還有 {len(found) - 5} 次")
    return "\n".join(lines)


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def open_pane() -> None:
    """在 Mac 畫面上打開「完整磁碟取用權限」那一頁(使用者連 VNC 進來就看得到)。"""
    subprocess.run(["open", PANE_URL], capture_output=True, timeout=60)


def mail_body(path: str, listed: bool, found: str = "") -> str:
    version = Path(path).parent.name
    find = (f"2. 清單裡找 **claude**,把這一筆的開關打開(清單裡可能有好幾個 claude:滑鼠停在上面看路徑,"
            f"要打開的是版本 {version} 這一個):\n   {path}"
            if listed else
            f"2. 清單裡沒有新版的 claude(看門狗試過讓它自己出現,沒成功):按清單下方的「+」,"
            f"在選檔案的視窗按 Command+Shift+G、貼上下面這個路徑、按「打開」,再把開關打開:\n   {path}")
    return "\n".join([
        f"Claude Code 的背景工作階段被 macOS 擋下了:新版({version})還沒打開「完整磁碟取用權限」"
        "(權限綁在執行檔的路徑上,每升一版就是新的路徑)。打開之前,背景工作階段碰到 OneDrive、Google 雲端硬碟、"
        "iCloud 會跳沒人看得到的視窗或讀不到。wiki-feeder 自己收件、攝入不受影響(用的是另外授權的 python);"
        "從 Windows ssh 進來開的 Claude Code 也不受影響。",
        "",
        "## 被擋的紀錄(macOS 權限服務 tccd 的 log)",
        found or "(沒有細節)",
        "",
        "## 需要你做的事(要在 Mac 的畫面上做:到 Mac 前面,或從 Windows 用 VNC 連螢幕共享)",
        "1. 系統設定 → 隱私權與安全性 → 完整磁碟取用權限(看門狗已經試著在 Mac 畫面上打開這一頁;沒停在這頁就照這個路徑點進去)",
        find,
        "3. 會問 Mac 的登入密碼",
        "",
        "做完不用回信:看門狗每 3 分鐘看一次,看到打開了會寄 ✅。還沒打開之前每天提醒一封。",        "舊版的 claude(路徑裡版本號比較舊的)可以選起來按「−」刪掉,不刪也沒關係。",
    ])
