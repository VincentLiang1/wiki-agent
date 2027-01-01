"""所有路徑與參數集中在這裡。

程式庫本身不讀 `~` 也不讀環境變數:CLI 用 `Config.default()` 組出真實路徑,
測試用 `tmp_path` 組出假路徑——這是「測試絕不碰真實收件匣」的第一道防線。
"""
from __future__ import annotations

import importlib.util
import os
import re
import shutil
import sys
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

from .i18n import LANGS, SOURCE, L

CONFIG_FILE = "config.toml"
# 原件樹底下的系統資料夾(使用者 2026-10-24):新安裝一律英文、每種語言同一個名字;舊版建的是中文。
# 用哪一套由安裝程式看磁碟決定、寫進設定檔([wiki] pending／discard／intake);設定檔沒寫 = 舊版裝的 = 中文舊名。
# 不在每一輪看磁碟猜:某一輪讀不到舊資料夾就會另建英文的,檔案搬進去之後沒人處理(spec §5.13)
PENDING, DISCARD, INTAKE = "_Pending", "_Discarded", "_Inbox"
LEGACY_PENDING, LEGACY_DISCARD, LEGACY_INTAKE = "_待處理", "_捨棄候選", "_收件區"
LEGACY = {PENDING: LEGACY_PENDING, DISCARD: LEGACY_DISCARD, INTAKE: LEGACY_INTAKE}
# 掃描既有原件時跳過的資料夾:新舊名稱都收(不然待處理、捨棄的檔被當成已歸檔的原件,同內容新檔被判重複)
SYSTEM_DIRS = tuple(LEGACY) + tuple(LEGACY.values())
# 已經有知識庫的朋友,待處理資料夾照他 CLAUDE.md 寫的(使用者 2026-10-27:「已經有 WIKI,目錄本來就不應該限定」):
# 一層、不是隱藏、沒有 Windows 不准的字元;捨棄、收件區仍只用上面的系統名
_BAD_DIR = re.compile(r'[\\/<>:"|?*\x00-\x1f]')


def custom_dir_ok(name: str) -> bool:
    return (0 < len(name) <= 60 and name == name.strip() and name not in (".", "..") and not name.startswith(".")
            and not name.endswith(".") and not _BAD_DIR.search(name))


def paths_overlap(a: Path, b: Path) -> bool:
    """a、b 相同、a 在 b 裡、或 a 包著 b(先 resolve,含符號連結)。收件匣、原件樹、知識庫、同步資料夾不可重疊的檢查
    (名詞對照表、原件同步、安裝問答)共用這一份。"""
    a, b = a.resolve(), b.resolve()
    return a == b or b in a.parents or a in b.parents


def folder_names(raw: Path) -> dict[str, str]:
    """安裝時決定原件樹的系統資料夾名 {PENDING: 實際名, …}:原件樹裡已經有任何一個中文舊名(舊版裝的、或照講義
    自己建的庫)就三個都用舊名——只看各自有沒有的話,舊庫第一次捨棄時會多出一個英文的 _Discarded;一個都沒有才用英文。"""
    old = any((raw / name).is_dir() for name in LEGACY.values())
    return {new: (LEGACY[new] if old else new) for new in LEGACY}
# 攝入時 claude 執行 wiki-feeder 子命令的開頭(兩種設定共用一份,突變與測試才守得到兩邊)。用「正在執行的這一份」
# 程式的 python:常駐跑的是發佈副本,不可指回開發目錄。-P:`-m` 預設把 cwd(攝入時是知識庫)放進 sys.path 最前面,
# claude 先寫一個 wiki_feeder.py 再執行這行,就等於能跑任意程式
def tools_cmd(python: str, windows: bool) -> tuple[str, ...]:
    """Windows:排程跑的是 pythonw.exe(沒有主控台,claude 讀不到輸出)、-X utf8 是旗標不會傳下去
    (沒有 UTF-8 模式 CLI 會拒絕執行)——換成同一個資料夾的 python.exe 並明帶 -X utf8。"""
    if not windows:
        return (python, "-P", "-m", "wiki_feeder")
    p = PureWindowsPath(python)   # 在 Mac 上測時 Path 不認 \ 是分隔字元
    if p.name.lower() == "pythonw.exe":
        python = str(p.with_name("python.exe"))
    return (python, "-P", "-X", "utf8", "-m", "wiki_feeder")


INGEST_TOOLS_CMD = tools_cmd(sys.executable, sys.platform == "win32")
PLATFORM = sys.platform   # 測試換成 win32(不可直接改 sys.platform:shutil 等標準庫會跟著走 Windows 的路)


class ConfigError(Exception):
    pass


def find_ffmpeg(doc2md: Path) -> str:
    """meeting-scribe 的 static-ffmpeg 把 ffmpeg 下載到它 venv 的 site-packages 底下;找不到回空字串
    (量不到長段空白只會在摘要記一句警告,不擋轉寫)。"""
    venv = doc2md.parent.parent
    for pattern in ("Lib/site-packages/static_ffmpeg/bin/**/ffmpeg.exe", "lib/python*/site-packages/static_ffmpeg/bin/**/ffmpeg"):
        found = sorted(venv.glob(pattern))
        if found:
            return str(found[0])
    return ""


def state_dir_for(platform: str, home: Path, env: Mapping[str, str]) -> Path:
    """執行狀態目錄(處理紀錄、log、設定檔):Mac 在 ~/Library/Application Support,
    Windows 在 %LOCALAPPDATA%(≈ Mac 的 ~/Library;不放 %APPDATA%:那是漫遊設定檔,處理紀錄不該跟著帳號漫遊)。"""
    if platform == "win32":
        return Path(env.get("LOCALAPPDATA") or home / "AppData" / "Local") / "wiki-feeder"
    return home / "Library" / "Application Support" / "wiki-feeder"


def scribe_root_for(platform: str, home: Path, env: Mapping[str, str]) -> Path:
    """Scribe2MD 核心與電腦版共用的資料夾(spec §4.9):底下 core/ 是核心、bin/ 是固定入口、模型與 libreoffice
    也放這裡。名字是電腦版的內部名、使用者看不到(與 meeting-scribe-native 的契約,2026-11-07)。"""
    if platform == "win32":
        return Path(env.get("LOCALAPPDATA") or home / "AppData" / "Local") / "meeting-scribe"
    return home / "Library" / "Application Support" / "meeting-scribe"


LOCAL_ORIGIN_NAME = "wiki-origin.git"   # 程式代管 git 時的本機 bare repo(安裝程式用它認出「不是外面的遠端」)


@dataclass(frozen=True)
class FuturesConfig:
    repo_dir: Path                      # 本機稀疏副本
    remote: str                         # git remote URL
    branch: str = "main"
    process_dir: str = "PROCESS"
    keep: tuple[str, ...] = ("_.txt",)  # PROCESS/ 根目錄下永不取走的佔位檔
    partial_clone: bool = True          # --filter=blob:none;測試的假 remote 可關掉
    push_retries: int = 3
    check_interval: float = 300         # 遠端檢查最短間隔:launchd 每分鐘一輪,公司端只在鎖定／登入時才推
    git_user: str = "wiki-feeder"
    git_email: str = "wiki-feeder@localhost"
    net_timeout: float = 300            # 每個 git 指令的上限;2026-10-05 ls-remote 經 ssh 卡了 44 分鐘(見 proc.py)
    ssh_probe_tries: int = 6            # publickey 被拒時連試 ssh 幾次(一次成功或一次沒結論就停;2026-11-04 GitHub 出事時 6 次成功 2 次)
    github_hold: float = 1800           # publickey 時上次連上遠端不到這麼久:先當 GitHub 不穩、不連試(11-04 每 5〜16 分鐘總有一輪連上)
    status_url: str = "https://www.githubstatus.com/api/v2/summary.json"   # 空字串 = 不查(測試)


@dataclass(frozen=True)
class RepoConfig:
    """一個知識庫:git repo 與它的原件樹。"""
    key: str                            # "company" / "personal"(分流結果的代號)
    label: str                          # 「公事庫」/「個人庫」(摘要上顯示)
    repo_dir: Path
    raw_root: Path                      # FRaw_Sources / Raw_Sources
    github: str                         # owner/name,摘要裡的 commit 連結用;空字串 = 沒有 GitHub(不附連結)
    branch: str = "master"
    # 程式代管 git(朋友的 Windows 版,使用者 2026-10-19):庫本來不是 git 庫,程式 git init、遠端是執行狀態目錄裡
    # 的本機 bare repo;攝入的 claude 只改檔不 commit,程式驗證後代為 commit,人手動改的攝入前另存快照
    managed: bool = False
    # 知識庫在雲端同步資料夾裡、朋友堅持照用(使用者 2026-10-27,§5.15):git 的資料放執行狀態目錄(Config.outside_git_dir),
    # 庫裡只留 `.git` 指標檔——同步程式不懂 git 的鎖檔與寫入順序,.git 被同步會壞
    git_outside: bool = False
    # 庫裡由腳本產生的檔與重產的指令(在庫的根目錄依序執行):rebase 撞到這些檔就重產、不逐行合併(§6.5 第四種)。
    # 會執行庫裡的腳本,所以預設不開、只在使用者自己的設定指名;朋友的庫遠端內容不可信,絕不從設定檔開
    generated: tuple[str, ...] = ()
    regenerate: tuple[tuple[str, ...], ...] = ()


@dataclass(frozen=True)
class Config:
    pending_dir: Path                   # 收件的落點:使用者本人是 Raw_Sources/_待處理,朋友版是原件樹的收件區(_Inbox)
    state_dir: Path                     # 處理紀錄、鎖檔、log、警示
    icloud_inbox: Path | None
    onedrive_inbox: Path | None
    futures: FuturesConfig | None
    # Google 雲端硬碟桌面版同步下來的收件匣(Android 會議助手只寫得進 Drive,使用者 2026-11-09,§3.1)
    gdrive_inbox: Path | None = None
    stable_wait: float = 5.0            # 檔案大小連續兩次不變的間隔秒數
    unavailable_alert_after: int = 3    # 收件匣連續幾輪讀不到才發警示(偶發一次多半是雲端同步中,不是權限壞了)
    trigger_icloud_download: bool = True
    raw_roots: tuple[Path, ...] = ()    # 既有原件的根目錄(重複判定用),排除下面兩個子目錄
    raw_skip_dirs: tuple[str, ...] = SYSTEM_DIRS
    # 目標庫原件樹裡的待處理、捨棄資料夾名(上面 PENDING 那段);預設中文舊名,使用者本人那台在 owner_mac 明寫
    pending_name: str = LEGACY_PENDING
    discard_name: str = LEGACY_DISCARD
    # --- M2 轉寫與 OCR ---
    doc2md_cmd: tuple[str, ...] = ()    # 呼叫 doc2md 的命令(不含檔案與參數);測試換成假腳本
    doc2md_timeout: float = 6 * 3600    # 長錄音可能要數十分鐘
    # Scribe2MD 核心的固定入口(spec §4.9):None = 不看(測試、使用者本人那台照 owner_mac 的路徑);
    # 有的話每輪有檔要轉時先問固定入口,能用就用它、不能用才退回上面的 doc2md_cmd
    doc2md_root: Path | None = None
    doc2md_probe_timeout: float = 60.0  # `doc2md --version --json` 的上限(不載入模型,正常幾秒)
    doc2md_relink_timeout: float = 300.0   # 固定入口斷掉時叫核心 `--relink` 重指的上限
    doc2md_relink_tries: int = 3        # 重指連續失敗幾輪後放慢
    doc2md_relink_every: int = 60       # 放慢後每幾輪再試一次(每分鐘一輪 ≈ 一小時)
    ffmpeg: str = ""                    # 量長段空白解音檔用;Mac 用系統的 afconvert、不用它(osplat.decode_cmd)
    convert_max_attempts: int = 3       # 轉檔失敗重試幾輪後改發警示
    silence_window: float = 1.0         # 長段空白:每幾秒算一次音量
    silence_margin_db: float = 15.0     # 「安靜」與「有聲」兩群至少要差幾 dB 才算有安靜段(離手機遠的小聲講者約差 10 dB)
    silence_min_gap: float = 180.0      # 連續幾秒沒聲音才列進當日摘要
    # --- M3 攝入、當日摘要 ---
    # 原件一律先進 target_repo、在那裡攝入;有個人庫(backfill_repo)時,同一次攝入判斷歸屬,純個人的只進個人庫
    #(使用者 2026-10-26,取代 10-04 的「不分流」;spec §1.3)
    repos: tuple[RepoConfig, ...] = ()
    target_repo: str = "company"
    # 攝入照公事庫規則回填的個人庫(使用者 2026-10-07 放行);寫進副本、程式驗證後才 commit(ingest.backfill)
    backfill_repo: str = "personal"
    # 回填進個人庫的內容與 commit message 多出這些字就整筆不收(單向規則,§5.12);字串只在使用者自己的設定裡
    backfill_forbidden: tuple[str, ...] = ()
    claude_cmd: tuple[str, ...] = ()    # 測試換成假腳本
    # 攝入時 claude 能執行的非 git 指令前綴;只讀子命令一個一個放行(ingest.INGEST_TOOLS)
    ingest_tools_cmd: tuple[str, ...] = ()
    feeder_github: str = ""             # wiki-feeder 自己的 GitHub repo(owner/name):修理信的 commit 連結
    # 當日摘要寄 Email(使用者 2026-10-06 定案不開 Issue,本機另留 summaries/);密碼在鑰匙圈,見 notify.py
    mail_from: str = ""
    mail_to: str = ""
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 465
    smtp_keychain_service: str = "wiki-feeder-smtp"
    ingest_budget_usd: float = 12.0     # 探測:一則短筆記約 1 美元、22 輪;使用者 2026-10-07 從 5 調到 10、12-25 調到 12
    ingest_timeout: float = 3600
    ingest_max_attempts: int = 3
    push_retries: int = 3
    # --- 看門狗與自動修理(使用者 2026-10-05 定案:每 3 分鐘查、卡住就自己修、修完寄信;一天最多 3 次) ---
    repair_repo: Path | None = None     # 開發目錄:修理的 clone 照它的 origin 建(修理不在這裡改,見 repair_clone)
    repair_max_per_day: int = 3
    repair_timeout: float = 3600
    repair_budget_usd: float = 12.0     # 使用者 2026-12-25 跟攝入一起從 10 調到 12
    # Claude Code 換版時看門狗自動跑攝入權限實測(permprobe,§6.6;使用者 2026-11-23)。會花錢(一次約 US$0.01),
    # 只在使用者本人的設定(owner_mac.py)打開,朋友的預設關
    permprobe: bool = False
    # 新版 Claude Code 的背景工作階段被擋(沒打開完整磁碟取用權限)時看門狗寄信提醒(claude_fda,§7.7;使用者 2026-11-28、12-04)。
    # 綁使用者自己的 Mac(Homebrew 裝的 claude、launchd、系統 TCC 資料庫),朋友的預設關
    claude_fda: bool = False
    # 兩庫 CLAUDE.md 有新 commit 就在下一封摘要信提醒 wiki-feeder 的限制可能要跟著改(rulewatch.py,§7.1;使用者 2026-12-06)。
    # 提醒的是改 wiki-feeder 本身,只在使用者本人的設定(owner_mac.py)打開,朋友的預設關
    rules_watch: bool = False
    collect_hung_after: float = 1800    # 一個收件匣做超過這麼久算卡住(第一次 clone FUTURES 上限 1800 秒)
    # CPU／記憶體被佔著不放:連續幾次檢查(每 3 分鐘)都超過門檻才算,只查原因、寄信
    resource_cpu_pct: float = 70        # ps 的 %CPU(一顆核心 = 100);使用者 2026-10-05 定 70%
    resource_cpu_ticks: int = 5         # 約 15 分鐘
    resource_rss_frac: float = 0.25     # 單一行程佔總記憶體的比例
    resource_mem_free_pct: float = 10   # 整台可用記憶體低於這個百分比
    resource_mem_ticks: int = 3         # 約 9 分鐘
    # iCloud 同步探針(使用者 2026-10-09 要求):沒人丟檔時「最後同步時間」本來就不動,分不出壞了還是沒事做,
    # 所以看門狗定時寫一個小檔進 iCloud 雲碟,看它有沒有傳上去;None = 不查
    icloud_probe_dir: Path | None = None
    # 最慢約 25 分鐘發現(間隔 + 時限;使用者 2026-10-09 選的,原本 60＋30 分鐘嫌慢)。實測 4 秒～1 分鐘就傳上去,
    # 時限不要再低於 10 分鐘:iCloud 忙著下載長錄音時探針會排在後面,誤判一次就用掉 7 天內唯一一次自動重啟
    icloud_probe_every: float = 900     # 隔多久寫一次探針(秒,不含系統睡眠)
    icloud_sync_timeout: float = 600    # 寫了之後多久還沒傳上去算 iCloud 卡住
    icloud_restart_checks: int = 12     # 重啟 bird 之後最多查幾次(每 15 秒一次)
    # 下載端(使用者 2026-10-22):探針只測得到上傳,手機傳上去、Mac 下載不下來時查不出來,只能定時重啟 bird。
    # 閒著時大約每 15～18 分鐘重啟一次,重啟後當場叫醒 bird。使用者本人的 Mac 由看門狗做;朋友的 Mac 有 iCloud 收件匣
    # 就預設打開(使用者 2026-10-23:朋友也會碰到),由 macsched 的簡易看門狗(watch)做;設定檔 [inbox] icloud_restart = false 關掉
    icloud_restart: bool = False
    # 朋友版的自動更新(Windows 與 Mac;使用者 2026-10-23;spec §7.9):watch 那一輪一天查一次,換到最新版,但最新版要發佈滿 1 天。
    # 有設定檔(朋友版)就預設打開,[general] auto_update = false 關掉;使用者本人那台走 owner_mac.py,維持 False
    # (發佈副本由 deploy 換;開發目錄與發佈副本的 origin 不是公開 repo,install_kind 本來就不動)
    auto_update: bool = False
    update_min_age: float = 24 * 3600     # 最新版發佈滿這麼久才換(使用者 2026-10-23:24 小時內發現問題可以趕快補發下一版)
    update_check_every: float = 24 * 3600  # 一天查一次
    update_retry_after: float = 3600       # 連不上網路、GitHub 出錯:一小時後再查(不等一天,也不每 3 分鐘洗 log)
    update_stale_days: int = 3             # 開機的日子裡連續這麼多天沒查成功就警示(自動更新本身壞了;沒網路、關機的日子不算)
    icloud_kick_every: float = 900      # 距上次重啟多久才再重啟(秒,牆上時間)
    icloud_busy_max: float = 1800       # 收件匣的佔位檔出現多久內算「下載中」、不重啟;超過就是下載卡住,照樣重啟
    icloud_log_keep_days: float = 10    # icloud.log 留幾天
    # 聲紋同步橋樑(scribe2md-ios 的 voiceprint_bridge.py)每輪寫的狀態檔;None = 不查。
    # 使用者 2026-10-14:讀不到雲端檔先自己修、修完寄信講經過,修不好才寄信找人
    vp_bridge_status: Path | None = None
    vp_bridge_label: str = "tw.vli.scribe2md.voiceprint-bridge"
    vp_bridge_stuck_after: float = 1800  # 同一個檔連續讀不到多久才出手(橋樑每 2 分鐘一輪)
    vp_bridge_fresh: float = 600         # 狀態檔要在這段時間內寫過才算數(剛睡醒、橋樑還沒跑的舊狀態不算)
    vp_bridge_checks: int = 8            # 出手之後最多查幾次(每 15 秒一次)
    md_cache_keep_days: float = 7       # 攝入完成(或捨棄、移走)幾天後刪掉轉寫快取;原件不動,要重轉再轉
    # 名詞對照表(glossary.py,spec §5.14):寫到哪個資料夾(scribe2md 同步資料夾;None 或資料夾不存在 = 不產生)、
    # 來源是公事庫的寫法(True,使用者本人)還是朋友的表格、分組規則(只用在公事庫的寫法;None = 不整理、不提新分組)
    glossary_dir: Path | None = None
    # 再多寫幾份一樣的(電腦版 meeting-scribe 從 OneDrive 的同步資料夾讀,2026-10-29):每一份各自過重疊檢查、
    # 不存在就安靜略過;只在使用者本人的設定(owner_mac.py)設,朋友的不設
    glossary_extra_dirs: tuple[Path, ...] = ()
    glossary_fwiki: bool = False
    glossary_rules: Path | None = None
    # 原件同步(originals.py,§3.8;會議助手 V2,使用者 2026-12-18、12-21 定):手機 App 放進 iCloud 原件資料夾的原件
    # → 本機原件樹的同一個相對路徑。兩個都設才跑;orig_delete(留收據、刪 iCloud 那份)預設關,只在使用者本人的設定打開
    orig_src: Path | None = None
    # 第二個來源:Android 會議助手的 Google 雲端硬碟原件資料夾(使用者 2026-12-21 在 Android 那邊選),規則同上、收據各自分開
    orig_gdrive_src: Path | None = None
    # 只有一個庫時的落點;有好幾個庫時只當「要不要跑」的開關,落點是歸檔清單所在那個庫的 raw_root(使用者 2026-12-27)
    orig_dest: Path | None = None
    orig_delete: bool = False
    # `collect --only` 這輪不收的收件匣(cli._only 拿掉的):原件同步的重疊檢查照樣要避開它們,
    # 不然 `--only originals` 時收件匣全是 None,原件資料夾設在 _WikiBox 裡也照跑(2026-12-24 程式審查)
    inboxes_off: tuple[Path, ...] = ()
    # 進門檢查(remotegate.py,§5.13):代管 git 的庫,遠端不是程式自己的本機 bare repo(接了 GitHub)就自動跑;
    # 這個開關另外強制打開(測試用本機遠端模擬 GitHub)。使用者本人的雙庫不是代管,不受影響(使用者 2026-12-24)
    remote_gate: bool = False
    # 收件紀錄 `_receipts.jsonl`(receipts.py,§5.16):使用者本人與朋友版都打開(使用者 2026-12-27),
    # 朋友版只有接了 GitHub 的庫才寫(手機從 GitHub 讀)
    receipts: bool = False
    lang: str = SOURCE                  # 介面語言(i18n.py):朋友的設定檔 [general] language;使用者本人永遠 zh-Hant

    @property
    def ledger_path(self) -> Path:
        return self.state_dir / "ledger.sqlite3"

    @property
    def lock_path(self) -> Path:
        return self.state_dir / "collect.lock"

    @property
    def alerts_path(self) -> Path:
        return self.state_dir / "alerts.jsonl"

    @property
    def log_path(self) -> Path:
        return self.state_dir / "logs" / "feeder.log"

    @property
    def summaries_dir(self) -> Path:
        return self.state_dir / "summaries"     # 當日摘要留底:一天一個 YYYY-MM-DD.md

    @property
    def convert_lock_path(self) -> Path:
        # 與 collect 分開:長錄音轉寫期間收件照常進行
        return self.state_dir / "convert.lock"

    @property
    def ingest_lock_path(self) -> Path:
        return self.state_dir / "ingest.lock"

    @property
    def deploy_lock_path(self) -> Path:
        # 每次執行全程握共享鎖、deploy 握獨佔鎖;scripts/launchd.py 的 LOCKS 要列同一個檔名
        return self.state_dir / "deploy.lock"

    @property
    def deploy_wait_path(self) -> Path:
        # deploy 等鎖時握著它的共享鎖:轉寫、攝入做完手上那一份就收工讓它切換;scripts/launchd.py 的 WAITING 要同名
        return self.state_dir / "deploy.waiting"

    @property
    def quota_path(self) -> Path:
        # Claude 用量上限:第一次撞到的時間、下次再試的時間(ingest.quota_hit)
        return self.state_dir / "quota_pause.json"

    @property
    def ingest_stop_path(self) -> Path:
        # STOP 之後留著,直到人檢查完執行 `wiki-feeder resume`;在之前攝入與補推都不做
        return self.state_dir / "ingest.stop"

    @property
    def remote_accepted_path(self) -> Path:
        # 進門檢查擋下、人看過後 `accept-remote` 放行的遠端 commit(每個庫一筆):之後只檢查它之後的
        return self.state_dir / "remote_accepted.json"

    @property
    def remote_vetted_path(self) -> Path:
        # 每個代管庫最後一次看過的本機 HEAD(remotegate.vet_head):跟現在的不同,叫 claude 之前先查整棵樹
        return self.state_dir / "remote_vetted.json"

    @property
    def verified_heads_path(self) -> Path:
        # 每個庫最後一個驗證通過的 commit:補推只推到這裡,超出的是當掉那輪沒驗證過的 commit
        return self.state_dir / "verified_heads.json"

    @property
    def local_origin(self) -> Path:
        # 程式代管 git 的遠端:本機 bare repo,推送、補推、「已驗證」照雙庫那套走,另外多一份本機備份
        return self.state_dir / LOCAL_ORIGIN_NAME

    @property
    def outside_git_dir(self) -> Path:
        # [wiki] git_outside 的庫:git 的資料放這裡(不在同步資料夾裡),庫裡的 .git 只是指過來的小檔
        return self.state_dir / "wiki-git"

    @property
    def has_backfill(self) -> bool:
        return any(r.key == self.backfill_repo for r in self.repos)

    @property
    def discard_dir(self) -> Path:
        # 捨棄候選放在原件樹裡(要備份的地方),不放 state dir;人確認後才真的刪
        return self.repo(self.target_repo).raw_root / self.discard_name

    @property
    def target_pending(self) -> Path:
        # 目標庫原件樹的待處理資料夾:攝入從這裡讀、照回報搬進群組(朋友版的 pending_dir 是收件區,不是這個)
        return self.repo(self.target_repo).raw_root / self.pending_name

    @property
    def sidecar_archive(self) -> Path:
        return self.state_dir / "sidecars"

    def repo(self, key: str) -> RepoConfig:
        return next(r for r in self.repos if r.key == key)

    @property
    def repair_clone(self) -> Path:
        # 修理自己的 clone:在這裡改程式、測試、commit、推送、發佈。不用開發目錄——互動 session 跟它共用工作目錄與
        # 暫存區,git add -A、stash、reset 會捲走或丟掉修理改到一半的檔(2026-10-29 59ae6cb、2026-10-30 審查)
        return self.state_dir / "repair-repo"

    @property
    def repair_lock_path(self) -> Path:
        # 看門狗自己的鎖:不握 deploy.lock(修理完要發佈,握著共享鎖等於自己擋自己)
        return self.state_dir / "repair.lock"

    @property
    def repair_log_path(self) -> Path:
        # 每次修理一行:次數上限、同一問題第二次改找人,都從這裡算
        return self.state_dir / "repair.jsonl"

    @property
    def resource_state_path(self) -> Path:
        return self.state_dir / "resource_watch.json"

    @property
    def icloud_probe_state_path(self) -> Path:
        return self.state_dir / "icloud_probe.json"

    @property
    def icloud_kick_state_path(self) -> Path:
        return self.state_dir / "icloud_kick.json"      # 上次重啟 bird 的時間、收件匣佔位檔第一次看到的時間

    @property
    def update_state_path(self) -> Path:
        return self.state_dir / "autoupdate.json"     # 上次查的時間、待寄的信、寄過的信、裝失敗過的版本

    @property
    def update_health_path(self) -> Path:
        return self.state_dir / "update_health.json"  # watch 跑過的日子(開機的日子);repair._update_stale

    @property
    def update_lock_path(self) -> Path:
        return self.state_dir / "autoupdate.lock"     # 換版程式(scripts/winautoupdate.py)正在跑:{pid, started}

    @property
    def core_update_lock_path(self) -> Path:
        return self.state_dir / "core-update.lock"    # Scribe2MD 核心的更新正在背景跑:{pid, target}(§4.9)

    @property
    def core_update_result_path(self) -> Path:
        return self.state_dir / "core-update-result.json"   # 核心更新的結果,下一輪 watch 寄信、寫 log

    @property
    def update_result_path(self) -> Path:
        return self.state_dir / "autoupdate-result.json"   # 換版程式的結果,下一輪 watch 寄信、寫 log

    @property
    def update_log_path(self) -> Path:
        return self.state_dir / "logs" / "update.log"

    @property
    def watch_lock_path(self) -> Path:
        return self.state_dir / "watch.lock"           # 朋友版簡易看門狗(wiki-feeder watch)防重入

    @property
    def icloud_log_path(self) -> Path:
        return self.state_dir / "logs" / "icloud.log"   # 下載端每輪一行

    @property
    def tool_gaps_path(self) -> Path:
        # 攝入被權限擋下的指令、claude 回報做不到的檢查,一筆一行;摘要信一天提醒一次(toolgaps.py)
        return self.state_dir / "tool_gaps.jsonl"

    @property
    def tool_gaps_ignore_path(self) -> Path:
        return self.state_dir / "tool_gaps_ignore.txt"    # 確定不做的關鍵字,一行一個

    @property
    def tool_gaps_resolved_path(self) -> Path:
        return self.state_dir / "tool_gaps_resolved.jsonl"  # 已補好的關鍵字與時間:那之前的紀錄不再提醒

    @property
    def tool_gaps_reported_path(self) -> Path:
        return self.state_dir / "tool_gaps_reported"      # 今天提醒過沒(日期)

    @property
    def glossary_state_path(self) -> Path:
        return self.state_dir / "glossary.json"      # 上次產生時的戳記、規則沒列到的分組、摘要信提過的分組

    @property
    def quarantine_dir(self) -> Path:
        # 攝入在庫裡留下的沒追蹤檔搬來這裡,不刪(檔案不能丟)
        return self.state_dir / "quarantine"

    @property
    def wiki_stage_dir(self) -> Path:
        # 個人庫頁面的副本:攝入的 claude 只寫這裡(不是 git 庫、沒有 hook),程式驗證後才寫回個人庫並 commit。
        # 個人庫的 pre-commit hook 會執行庫裡的 python 腳本,claude 改得到真的個人庫就等於能跑任意程式
        return self.state_dir / "wiki-stage"

    @property
    def rules_watch_path(self) -> Path:
        return self.state_dir / "rules_watch.json"   # 兩庫 CLAUDE.md 上次看到的 commit、還沒在信裡提過的異動

    @property
    def ingest_scratch_dir(self) -> Path:
        # 攝入的 claude 的暫存資料夾(例如先寫好長的 commit message 再 `git commit -F`):每筆攝入前後清空。
        # 不開放整個 /tmp:那裡別的工作階段也放會執行的腳本(2026-11-29 使用者同意放寬暫存寫入,§6.2)
        return self.state_dir / "ingest-tmp"

    @property
    def wiki_refused_dir(self) -> Path:
        # 回填沒過驗證時,claude 寫在副本裡的改動留在這裡(`<sha256>/`),不寫進個人庫
        return self.state_dir / "wiki-refused"

    @property
    def md_cache(self) -> Path:
        # 不放 WIKI/FWIKI 底下:分流前不知道去哪個庫,公事內容不可落在個人庫的樹裡;
        # WIKI 自己的 .md_cache 也會被它的 doc2md 執行清掉
        return self.state_dir / "md_cache"

    @classmethod
    def default(cls) -> "Config":
        """真實環境的設定:執行狀態目錄裡有 config.toml 就照它(朋友版,Mac 與 Windows)。
        沒有的話,只有使用者本人的 Mac 認得出來——owner_mac.py 不發佈到公開 repo,朋友那台沒有這個檔;
        其他一律大聲失敗、說明要放哪。絕不退回使用者的設定:會拿使用者的路徑收件、寄使用者的信(使用者 2026-10-20)。"""
        state = state_dir_for(PLATFORM, Path.home(), os.environ)
        path = state / CONFIG_FILE
        if path.exists():
            return cls.from_file(path, state)
        # 使用者的 Windows 也有這個私人 repo:那台不可拿到 Mac 的路徑。先查檔案在不在,不靠例外種類:
        # `from . import owner_mac` 找不到時丟的是 ImportError(cannot import name)、不是 ModuleNotFoundError,
        # 只接後者的話公開 repo 的 Mac 少放設定檔就是一大串 traceback(2026-10-21 第八次發佈前在複本抓到)
        if PLATFORM == "darwin" and importlib.util.find_spec(f"{__package__}.owner_mac") is not None:
            from . import owner_mac
            return owner_mac.config()
        raise ConfigError(L("找不到設定檔 {path}:先執行安裝(Windows 是 {bat}、Mac 是 install.sh),它會問完問題寫好這個檔",
                            path=path, bat="Install.bat"))

    @classmethod
    def from_file(cls, path: Path, state: Path) -> "Config":
        """單庫的設定檔(朋友的 Windows 版):一個知識庫、收件匣、寄信、doc2md 與 claude 的位置。

        不認得的鍵一律報錯:拼錯的鍵安靜地被略過,收件匣就變成「沒設定」、檔案一直沒人收。
        """
        try:
            # utf-8-sig:記事本的「UTF-8 (BOM)」、PowerShell 5.1 寫的檔開頭有 BOM,tomllib 不認
            data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
            raise ConfigError(L("設定檔 {path} 讀不了:{e}", path=path, e=e)) from e
        known = {"inbox": {"icloud", "onedrive", "gdrive", "icloud_restart"},
                 "wiki": {"dir", "raw", "label", "github", "branch", "pending", "discard", "intake",
                          "git_outside", "git_outside_reason"},
                 "mail": {"from", "to"}, "tools": {"doc2md", "claude", "ffmpeg"}, "general": {"language", "auto_update"},
                 "scribe2md": {"sync_dir"}, "originals": {"icloud", "gdrive", "raw", "delete"}}
        problems = [f"[{k}]" for k in data if k not in known]
        problems += [f"[{k}] {x}" for k, keys in known.items() for x in data.get(k, {}) if x not in keys]
        if problems:
            raise ConfigError(L("設定檔 {path} 有不認得的設定:{keys}", path=path, keys=L("、").join(problems)))
        inbox, wiki, mail, tools = (data.get(k, {}) for k in ("inbox", "wiki", "mail", "tools"))
        lang = data.get("general", {}).get("language", SOURCE)
        if lang not in LANGS:
            raise ConfigError(L("設定檔 {path} 的 [general] language 只能是 {langs}:{value}", path=path,
                                 langs=L("、").join(LANGS), value=repr(lang)))
        for k in ("dir", "raw"):
            if not wiki.get(k):
                raise ConfigError(L("設定檔 {path} 沒有 [wiki] {key}", path=path, key=k))
        # [tools] doc2md 選填(使用者 2026-10-29:「scribe2md 是可以節省 TOKEN 不安裝也OK」):沒填 = 沒裝 scribe2md,
        # PDF 與圖片攝入時直接讀原件、其餘留在待處理提醒(§4.8);使用者本人的設定永遠有
        if "doc2md" in tools and not isinstance(tools["doc2md"], str):
            raise ConfigError(L("設定檔 {path} 的 [tools] doc2md 要是路徑字串", path=path))
        if not any(inbox.get(k) for k in ("icloud", "onedrive", "gdrive")):
            raise ConfigError(L("設定檔 {path} 沒有任何收件匣([inbox] icloud、onedrive 或 gdrive)", path=path))
        if not isinstance(inbox.get("icloud_restart", True), bool):
            raise ConfigError(L("設定檔 {path} 的 [inbox] icloud_restart 只能是 true 或 false", path=path))
        # scribe2md 同步資料夾(手機 App 與電腦版共用的聲紋與名詞對照表)由朋友安裝時自己選、寫進設定檔
        # (使用者 2026-10-29:預設目錄不可以是中文、讓客戶自己選;之前是從收件匣推同一層的 _聲紋同步;
        # 同日再改名:裡面不是只放聲紋);沒填、或資料夾還沒建都不產生名詞對照表
        sync_dir = data.get("scribe2md", {}).get("sync_dir")
        if sync_dir is not None and not isinstance(sync_dir, str):
            raise ConfigError(L("設定檔 {path} 的 [scribe2md] sync_dir 要是路徑字串", path=path))
        if not isinstance(wiki.get("git_outside", False), bool):
            raise ConfigError(L("設定檔 {path} 的 [wiki] git_outside 只能是 true 或 false", path=path))
        # 原件同步(§3.8):[originals] icloud／gdrive(手機 App 的原件資料夾,至少一個)與 raw(本機原件樹)都填才跑,delete 預設 false
        orig = data.get("originals", {})
        for k in ("icloud", "gdrive", "raw"):
            if k in orig and not isinstance(orig[k], str):
                raise ConfigError(L("設定檔 {path} 的 [originals] {key} 要是路徑字串", path=path, key=k))
        if bool(orig.get("icloud") or orig.get("gdrive")) != bool(orig.get("raw")):
            raise ConfigError(L("設定檔 {path} 的 [originals] raw 要跟 icloud 或 gdrive 一起填", path=path))
        if not isinstance(orig.get("delete", False), bool):
            raise ConfigError(L("設定檔 {path} 的 [originals] delete 只能是 true 或 false", path=path))
        if not isinstance(data.get("general", {}).get("auto_update", True), bool):
            raise ConfigError(L("設定檔 {path} 的 [general] auto_update 只能是 true 或 false", path=path))

        def opt(v: str | None) -> Path | None:
            return Path(v) if v else None

        raw = Path(wiki["raw"])
        # 沒寫 = 舊版安裝程式寫的設定檔 = 中文舊名(升級不重寫設定檔,舊庫照舊)
        names = {k: wiki.get(k, LEGACY[new]) for k, new in (("pending", PENDING), ("discard", DISCARD), ("intake", INTAKE))}
        for k, v in names.items():
            if not isinstance(v, str) or not (v in SYSTEM_DIRS or k == "pending" and custom_dir_ok(v)):
                raise ConfigError(L("設定檔 {path} 的 [wiki] {key} 只能是 {names}:{value}", path=path, key=k,
                                     names=L("、").join(SYSTEM_DIRS), value=repr(v)))
        # 不分大小寫比:Mac、Windows 的磁碟 _inbox 與 _Inbox 是同一個資料夾
        if len({v.casefold() for v in names.values()}) < len(names):
            raise ConfigError(L("設定檔 {path} 的 [wiki] pending、discard、intake 不可以是同一個資料夾:{names}",
                                 path=path, names=L("、").join(names.values())))
        return cls(
            # 收件區不可與原件樹的待處理同一個:收件區的檔搬進待處理時會把自己改名成 X_2
            pending_dir=raw / names["intake"],
            raw_roots=(raw,),
            # 自訂的待處理資料夾也不算原件、也不是群組(系統名本來就在 SYSTEM_DIRS 裡)
            raw_skip_dirs=SYSTEM_DIRS + ((names["pending"],) if names["pending"] not in SYSTEM_DIRS else ()),
            pending_name=names["pending"],
            discard_name=names["discard"],
            state_dir=state,
            icloud_inbox=opt(inbox.get("icloud")),
            onedrive_inbox=opt(inbox.get("onedrive")),
            gdrive_inbox=opt(inbox.get("gdrive")),
            # 只有 Mac 的 iCloud 有 bird 要顧;Windows 的 iCloud 是另一套程式,不動
            icloud_restart=bool(inbox.get("icloud")) and PLATFORM == "darwin" and inbox.get("icloud_restart", True),
            auto_update=data.get("general", {}).get("auto_update", True),   # 朋友版兩個平台都預設打開(§7.9)
            glossary_dir=opt(sync_dir),
            orig_src=opt(orig.get("icloud")),
            orig_gdrive_src=opt(orig.get("gdrive")),
            orig_dest=opt(orig.get("raw")),
            orig_delete=orig.get("delete", False),
            receipts=True,
            futures=None,
            repos=(RepoConfig("main", wiki.get("label", L("知識庫", lang)), Path(wiki["dir"]), raw,
                              wiki.get("github", ""), wiki.get("branch", "master"), managed=True,
                              git_outside=wiki.get("git_outside", False)),),
            target_repo="main",
            backfill_repo="",
            claude_cmd=(tools.get("claude") or shutil.which("claude") or "claude",),
            ingest_tools_cmd=INGEST_TOOLS_CMD,
            mail_from=mail.get("from", ""),
            mail_to=mail.get("to", ""),
            doc2md_cmd=(tools["doc2md"],) if tools.get("doc2md") else (),
            doc2md_root=scribe_root_for(PLATFORM, Path.home(), os.environ),
            ffmpeg=tools.get("ffmpeg") or (find_ffmpeg(Path(tools["doc2md"])) if tools.get("doc2md") else ""),
            lang=lang,
        )
