"""Mac 與 Windows 不一樣的幾件事,集中在這裡(朋友的 Windows 版,使用者 2026-10-19):

- 鎖檔:Mac 用 flock(有共享鎖);Windows 用 msvcrt.locking(只有獨佔)。共享鎖只用在 deploy.lock,
  Windows 不 deploy(朋友更新是 git pull),所以 Windows 上 deploy_guard 一律放行
- 逾時砍整組子行程:Mac 開新 session、killpg;Windows 開新行程群組、taskkill /T /F
- 不含睡眠的時鐘:Mac 的 CLOCK_UPTIME_RAW;Windows 的 QueryUnbiasedInterruptTime
- 行程還在不在:Mac 用 os.kill(pid, 0);Windows 的 os.kill(pid, 0) 是送 Ctrl+C、不是探測,改查結束碼
- 雲端佔位檔:Mac 看 st_flags 的 SF_DATALESS、用 brctl 要求下載;Windows 看檔案屬性
  RECALL_ON_DATA_ACCESS／RECALL_ON_OPEN／OFFLINE、用 attrib +P(「永遠保留在此裝置上」)要求下載
- 寄信密碼:Mac 鑰匙圈(/usr/bin/security);Windows 認證管理員(keyring)
- Windows 才有的:fsync 要可寫的 handle;排程的 pythonw 底下子行程要 CREATE_NO_WINDOW(否則每個都閃一個視窗)、
  sys.stdin／stdout／stderr 是 None(要補上 devnull,否則一輪都跑不起來)

測試在 Mac 跑:Windows 分支能用參數換掉平台的就換掉測(WINDOWS 旗標),真的要 Windows API 的在 Windows 上測。
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time

from .i18n import L

WINDOWS =sys.platform == "win32"

SF_DATALESS = 0x40000000                       # macOS:內容還在雲端(iCloud 佔位檔)
# Windows 雲端檔案(Cloud Files API,iCloud for Windows 與 OneDrive 都用它)的佔位檔屬性
FILE_ATTRIBUTE_OFFLINE = 0x1000
FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x40000
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x400000
WIN_PLACEHOLDER = FILE_ATTRIBUTE_OFFLINE | FILE_ATTRIBUTE_RECALL_ON_OPEN | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS


# -- 鎖檔 --------------------------------------------------------------------------

def try_lock(f, shared: bool = False) -> bool:
    """非阻塞地鎖住已開啟的檔;拿不到回 False。行程結束時系統會自動釋放,當掉也不會留下死鎖。"""
    if WINDOWS:
        import msvcrt
        try:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)  # type: ignore[attr-defined]   # 另一個平台才有
        except OSError:
            return False
        return True
    import fcntl
    try:
        fcntl.flock(f, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)  # type: ignore[attr-defined]   # 另一個平台才有
    except BlockingIOError:
        return False
    return True


def unlock(f) -> None:
    if WINDOWS:
        import msvcrt
        try:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)  # type: ignore[attr-defined]   # 另一個平台才有
        except OSError:
            pass
        return
    import fcntl
    fcntl.flock(f, fcntl.LOCK_UN)  # type: ignore[attr-defined]   # 另一個平台才有


# -- 檔案 --------------------------------------------------------------------------

def fsync_path(path) -> None:
    """把已寫好的檔確實落到磁碟。Windows 的 fsync(_commit)要可寫的 handle,唯讀開的會 EBADF
    (2026-10-19 Windows 實測:每一筆取件都失敗、來源保留),所以用 r+b 開;Mac 唯讀開就行。"""
    with open(path, "r+b" if WINDOWS else "rb") as f:
        os.fsync(f.fileno())


# -- 子行程 ------------------------------------------------------------------------

def group_kwargs() -> dict:
    """開新的行程群組:逾時時才砍得掉孫行程(git 底下的 ssh,proc.py)。"""
    if WINDOWS:
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}  # type: ignore[attr-defined]   # 另一個平台才有
    return {"start_new_session": True}


CREATE_NEW_CONSOLE, DETACHED_PROCESS, CREATE_NO_WINDOW = 0x10, 0x8, 0x08000000   # Mac 的 subprocess 沒有這些常數


def no_window_flags(flags: int) -> int:
    """子行程的 creationflags 加上 CREATE_NO_WINDOW;本來就要新主控台或不要主控台的不動(兩者不能並用)。"""
    if flags & (CREATE_NEW_CONSOLE | DETACHED_PROCESS):
        return flags
    return flags | CREATE_NO_WINDOW


def hide_child_consoles(windows: bool = WINDOWS) -> bool:
    """排程跑的 pythonw.exe 沒有主控台:它叫的 git、claude、doc2md 每一個都會另開一個看得見的主控台視窗,
    每分鐘閃一次(2026-10-19 Windows 實測,CREATE_NEW_PROCESS_GROUP 也一樣)。自己沒有主控台時,之後所有
    子行程一律加 CREATE_NO_WINDOW——孫行程(claude 底下的 git)跟著沒有視窗。有主控台(手動執行)時不動。
    回傳有沒有套用。"""
    if not windows:
        return False
    import ctypes
    if ctypes.windll.kernel32.GetConsoleWindow():  # type: ignore[attr-defined]   # 另一個平台才有
        return False
    init = subprocess.Popen.__init__
    if getattr(init, "_no_window", False):
        return True

    def _init(self, *args, **kw):
        kw["creationflags"] = no_window_flags(kw.get("creationflags", 0))
        init(self, *args, **kw)

    _init._no_window = True  # type: ignore[attr-defined]
    subprocess.Popen.__init__ = _init  # type: ignore[method-assign]
    return True


def fill_missing_std_streams() -> list[str]:
    """工作排程器跑的 pythonw.exe 沒有 stdin／stdout／stderr(都是 None):`sys.stderr.isatty()` 一呼叫就
    AttributeError,每一輪在開 log 之前就結束(結束碼 1、log 一行都沒有;2026-10-20 Windows 實測)。
    換成 os.devnull;回傳換了哪幾個。Mac 的 launchd 一律有串流,不會換到。"""
    filled = []
    for name, mode in (("stdin", "r"), ("stdout", "w"), ("stderr", "w")):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, mode, encoding="utf-8"))
            filled.append(name)
    return filled


def kill_group(pid: int, graceful: bool = False) -> None:
    """砍整組。graceful:先送 SIGTERM 讓它收尾(只有 Mac;Windows 的 taskkill 一律強制)。"""
    if WINDOWS:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)
        return
    try:
        os.killpg(pid, signal.SIGTERM if graceful else signal.SIGKILL)  # type: ignore[attr-defined]   # 另一個平台才有
    except ProcessLookupError:
        pass


# -- 時鐘 --------------------------------------------------------------------------

def uptime(windows: bool = WINDOWS) -> float:
    """不含睡眠的秒數,每個行程讀到的都一樣(Mac 的 CLOCK_UPTIME_RAW)。Windows 用 QueryUnbiasedInterruptTime
    (100 奈秒為單位、不含睡眠與休眠):朋友版的簡易看門狗(watch)靠它算多久沒心跳,含睡眠的話闔上螢幕一兩個小時,
    醒來就把那一輪報成卡住(Python 3.12 的 monotonic 是 GetTickCount64,含睡眠)。"""
    if windows:
        import ctypes
        t = ctypes.c_ulonglong()
        ctypes.windll.kernel32.QueryUnbiasedInterruptTime(ctypes.byref(t))  # type: ignore[attr-defined]   # 另一個平台才有
        return t.value / 1e7
    return time.clock_gettime(getattr(time, "CLOCK_UPTIME_RAW", time.CLOCK_MONOTONIC))  # type: ignore[attr-defined]   # 另一個平台才有


# -- 行程 --------------------------------------------------------------------------

def pid_alive(pid: int, windows: bool = WINDOWS) -> bool:
    """行程還在不在。⚠️ Windows 不可用 os.kill(pid, 0):那裡 0 是 CTRL_C_EVENT,不是探測——對已經結束的
    pid 也不報錯(2026-10-23 實測),永遠回「還在」,還會對那個主控台行程群組送 Ctrl+C。改查結束碼。"""
    if windows:
        import ctypes
        k = ctypes.windll.kernel32  # type: ignore[attr-defined]   # 另一個平台才有
        h = k.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ctypes.GetLastError() == 5  # type: ignore[attr-defined]   # 存取被拒:行程在,只是不是我們的(Windows 才有)
        try:
            code = ctypes.c_ulong()
            return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259   # STILL_ACTIVE
        finally:
            k.CloseHandle(h)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def oem_decode(b: bytes) -> str:
    """主控台程式(schtasks、powershell)的輸出是 OEM 碼頁;-X utf8 底下 text=True 會照 utf-8 解而失敗。
    Mac 上(只有測試會叫到)照 utf-8。"""
    if not WINDOWS:
        return b.decode("utf-8", "replace")
    import ctypes
    return b.decode(f"cp{ctypes.windll.kernel32.GetOEMCP()}", "replace")  # type: ignore[attr-defined]   # 另一個平台才有


# -- 雲端佔位檔 ---------------------------------------------------------------------

def icloud_stub_target(name: str) -> str | None:
    """舊式 iCloud 佔位檔 `.名稱.icloud` → 真名 `名稱`;不是就回 None。"""
    if name.startswith(".") and name.endswith(".icloud") and len(name) > len("..icloud"):
        return name[1:-len(".icloud")]
    return None


def is_placeholder(st: os.stat_result, windows: bool = WINDOWS) -> bool:
    """內容還在雲端、本機只有佔位檔。⚠️ 佔位檔照樣讀得到大小,不先擋的話會被當成一般檔去算雜湊、複製
    (讀它會觸發下載、卡在讀取上)。"""
    if windows:
        return bool(getattr(st, "st_file_attributes", 0) & WIN_PLACEHOLDER)
    return bool(getattr(st, "st_flags", 0) & SF_DATALESS)


def download_cmd(path: str, windows: bool = WINDOWS) -> list[str]:
    """要求雲端把這個檔下載到本機的指令。Windows:attrib +P 就是檔案總管的「永遠保留在此裝置上」。"""
    if windows:
        return ["attrib", "+P", path]
    return ["brctl", "download", path]


# 讀佔位檔觸發下載前,先把這個行程的「可以讓佔位檔下載」打開(setiopolicy_np 的
# IOPOL_TYPE_VFS_MATERIALIZE_DATALESS_FILES=3、IOPOL_SCOPE_PROCESS=0、IOPOL_MATERIALIZE_DATALESS_FILES_ON=2)。
# launchd 底下的行程預設不准:讀佔位檔回 EDEADLK「Resource deadlock avoided」(head 印「Error reading」),
# 從終端機跑同一行卻讀得到——2026-11-23 Android 送的會議 md 在 Drive 收件匣當了 6 分鐘佔位檔,
# 每輪「要求下載」都靜靜失敗,Claude 手動 head 一下才收走(用 launchctl submit 重現與驗證過)
_MATERIALIZE = ("import ctypes,sys\n"
                "if ctypes.CDLL(None).setiopolicy_np(3,0,2): sys.exit('setiopolicy_np failed')\n"
                "import os\n"
                "p = sys.argv[1]\n"
                "os.listdir(p) if os.path.isdir(p) else open(p,'rb').read(1)")      # 資料夾本身也可能是佔位


def read_to_download_cmd(path: str, windows: bool = WINDOWS) -> list[str] | None:
    """Google 雲端硬碟這類沒有「要求下載」指令的:讀第一個位元組,檔案提供者就會把整個檔抓下來。
    用自己這顆 python(launchd 底下有完整磁碟取用權限的就是它),先開准許下載再讀(見 _MATERIALIZE)。
    Windows 的 Drive 是虛擬磁碟、沒有佔位檔屬性,用不到(回 None)。"""
    if windows:
        return None
    return [sys.executable, "-I", "-c", _MATERIALIZE, path]


# -- 寄信密碼 ----------------------------------------------------------------------

def secret(service: str, account: str, windows: bool = WINDOWS) -> str | None:
    """Mac:鑰匙圈(由 /usr/bin/security 建立的項目它讀不會跳授權視窗,launchd 底下也讀得到);
    Windows:認證管理員的「一般認證」(keyring,目標名稱 `<account>@<service>`)。找不到回 None。"""
    if windows:
        try:
            import keyring
        except ImportError:
            return None
        return keyring.get_password(service, account) or None
    r = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", service, "-a", account, "-w"],
                       capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None


# -- 解音檔(量長段空白) -------------------------------------------------------------

def decode_cmd(src: str, out_wav: str, rate: int, ffmpeg: str = "", windows: bool = WINDOWS) -> list[str]:
    """把音檔解成單聲道 16-bit WAV。Mac 用系統的 afconvert;Windows 沒有,用 meeting-scribe 自帶的 ffmpeg
    (它的 static-ffmpeg 套件下載到 venv 裡)。"""
    if windows:
        if not ffmpeg:
            raise RuntimeError(L("沒有 ffmpeg:設定檔 [tools] ffmpeg 填 meeting-scribe 裡的 ffmpeg.exe"))
        return [ffmpeg, "-nostdin", "-v", "error", "-y", "-i", src, "-ac", "1", "-ar", str(rate),
                "-acodec", "pcm_s16le", "-f", "wav", out_wav]
    return ["/usr/bin/afconvert", "-f", "WAVE", "-d", f"LEI16@{rate}", "-c", "1", src, out_wav]


# -- 朋友版的「手動更新」與「找 Claude」(自動更新的信與 repair._update_stale 共用) ----------------

def friend_update_hint(root, windows: bool = WINDOWS) -> str:
    """請朋友手動更新的那半句(接在「請」後面)。Mac 分兩種裝法:雙擊 App 的(有 .app-bundle)換新版 App 再雙擊;
    終端機那一行 clone 的雙擊 Update.command。"""
    from pathlib import Path
    if windows:
        return L("在程式資料夾 {root} 裡雙擊 Update.bat", root=root)
    if (Path(root) / ".app-bundle").is_file():
        return L("下載新版 wiki-agent(wiki-agent-mac.zip),拖進「應用程式」取代舊的,再雙擊一次")
    return L("雙擊 {root} 裡的 Update.command", root=root)


def friend_claude_hint(root, windows: bool = WINDOWS) -> str:
    """「打開 PowerShell／終端機、cd 到程式資料夾、開 Claude」那半句。"""
    if windows:
        return L("打開 PowerShell 打 cd \"{root}\"; claude", root=root)
    return L("打開終端機打 cd \"{root}\" && claude", root=root)
