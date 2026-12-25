"""原件同步(spec §3.8):手機 App 放進雲端「原件資料夾」的原件 → 本機原件樹的同一個相對路徑。

會議助手 V2(行動知識庫)的原件不進 git:App 寫進雲端的原件資料夾(預設 `LLM_Wiki/Raw_Sources/`),
雲端 Claude 決定 `群組/檔名`、App 照著歸位,這裡再複製到本機的原件樹(iOS repo spec §11.7,使用者 2026-12-18、12-21 定)。
來源有兩個、規則相同(`sources`):iPhone 的 iCloud(`orig_src`)、Android 的 Google 雲端硬碟(`orig_gdrive_src`,
使用者 2026-12-21 在 Android 那邊選);收據與狀態各自分開,Android 讀 Drive 那份的 `_moved.jsonl`。

規則(對齊 iOS §11.7 的 (1)~(8)):
- **只增不刪**:本機原件樹的檔一律不刪、不覆蓋;已有同內容跳過,已有不同內容(手機重送改過的新版)→ 另存 `檔名_2`
- 不同步的:最上層「_」開頭的(`_pending/` 是歸檔位置還沒定的、`_moved.jsonl` 是收據)、任何一層「.」開頭的、
  `~$` 開頭、`.tmp` 結尾、`Icon\\r`;最上層撞到本機原件樹的系統資料夾名(`raw_skip_dirs`)的也不收
- 複製一律走 `mover.copy_verified`(暫存名 → 比對 SHA-256 → 不覆蓋地落正式名);來源要連續兩輪大小與修改時間不變才複製
- 佔位檔(還沒下載):請 iCloud 下載,這輪不做、不算失敗
- **收據 + 刪除預設關閉**(`orig_delete`;朋友的 Wiki Agent 只複製):本機那份從磁碟重算對上、來源重算也對上 →
  先在原件資料夾最上層 `_moved.jsonl` 加一行、fsync、讀回確認 → 才刪 iCloud 那份。順序反了 App 會看到
  「不見了又沒收據」而誤報。收據格式是跟 App 的共用約定(`receipt_line`),要改先跟 scribe2md-ios 講

只複製模式下檔案永遠留在 iCloud:每輪重算全部雜湊太貴,`originals.json` 記下(大小、修改時間 → 已核對的 sha256)。
這份快取只用來「略過複製」,**絕不拿來決定刪除**——刪除前一律從磁碟重算兩邊。
"""
from __future__ import annotations

import datetime
import errno
import json
import logging
import os
import stat
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .config import Config, paths_overlap
from .i18n import N_, L
from .inboxes import _ignored as ignored
from .inboxes import request_download
from .mover import VerifyError, copy_verified, sha256_of, suffixed
from .osplat import fsync_path, icloud_stub_target, is_placeholder

log = logging.getLogger(__name__)

RECEIPT = "_moved.jsonl"          # App 讀它標「已移到電腦」(iOS §11.7 規則 (8))
STATE_FILE = "originals.json"
STATE_VERSION = 3                 # 2:狀態照來源分開(加了 Google 雲端硬碟);3:記另存的檔名 `to`
MAX_SUFFIX = 99                   # 同名不同內容最多另存到 _99,再多就停下來寄信
BUSY_ROUNDS = 10                  # 資料夾還是佔位、連續幾輪都下載不下來才寄信(一輪約一分鐘)
BEAT_EVERY = 10                   # 心跳最多每 10 秒一次:每個檔都跳的話,上千個檔每輪就是上千次讀寫
ICLOUD, GDRIVE = N_("iCloud"), N_("Google 雲端硬碟")


@dataclass(frozen=True)
class Source:
    name: str                     # N_ 登記過的名稱,用的時候再 L()
    root: Path
    read_download: bool = False   # Drive 沒有 brctl:讀一個位元組觸發下載(同收件匣,§3.5)

    @property
    def where(self) -> str:
        return L(self.name)


def sources(cfg: Config) -> list[Source]:
    out = []
    if cfg.orig_src is not None:
        out.append(Source(ICLOUD, cfg.orig_src))
    if cfg.orig_gdrive_src is not None:
        out.append(Source(GDRIVE, cfg.orig_gdrive_src, read_download=True))
    return out


@dataclass
class OrigReport:
    copied: list[str] = field(default_factory=list)     # 這輪複製到本機的(相對路徑)
    same: list[str] = field(default_factory=list)       # 本機已有同內容
    moved: list[str] = field(default_factory=list)      # 留了收據、刪了 iCloud 那份
    waiting: list[str] = field(default_factory=list)    # 佔位檔、還在變動:下一輪再看
    renamed: list[str] = field(default_factory=list)    # 本機已有不同內容的同名檔,另存成 _2、_3……
    conflicts: list[str] = field(default_factory=list)  # 另存到 MAX_SUFFIX 都撞名(停下來寄信)
    alerts: list[str] = field(default_factory=list)


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def receipt_line(rel: str, sha: str, size: int, when: datetime.datetime | None = None) -> str:
    """收據一行(不含換行)。path 用 `/`、相對原件資料夾、NFC;sha256 64 位小寫;moved_at ISO 8601 含時區。"""
    when = when or datetime.datetime.now().astimezone()
    return json.dumps({"path": nfc(rel), "sha256": sha.lower(), "size": size,
                       "moved_at": when.isoformat(timespec="seconds")}, ensure_ascii=False, separators=(",", ":"))


def refusal(cfg: Config) -> str | None:
    """原件資料夾、本機原件樹跟送出資料夾(收件匣)、scribe2md 同步資料夾重疊,或彼此重疊 → 拒絕的理由;沒問題回 None。

    原件資料夾在收件匣底下的話,原件會被當新檔收走、攝入;本機原件樹在收件匣或同步資料夾底下也一樣糟。
    本機原件樹包著待處理(收件的落點)是正常的:最上層「_」開頭與 `raw_skip_dirs` 本來就不寫。"""
    dest, srcs = cfg.orig_dest, sources(cfg)
    if dest is None or not srcs:
        return None
    for i, s in enumerate(srcs):
        if paths_overlap(s.root, dest):
            return L("原件同步沒有啟用:{where} 原件資料夾 {src} 與本機原件資料夾 {dest} 重疊",
                     where=s.where, src=s.root, dest=dest)
        for o in srcs[i + 1:]:
            if paths_overlap(s.root, o.root):
                return L("原件同步沒有啟用:{where} 原件資料夾 {src} 與 {p} 重疊", where=s.where, src=s.root, p=o.root)
    guarded = [cfg.icloud_inbox, cfg.onedrive_inbox, cfg.gdrive_inbox, *cfg.inboxes_off, cfg.glossary_dir,
               *cfg.glossary_extra_dirs, cfg.icloud_probe_dir]
    named = [(L("{where} 原件資料夾", where=s.where), s.root) for s in srcs] + [(L("本機原件資料夾"), dest)]
    for p in (p for p in guarded if p is not None):
        for which, d in named:
            if paths_overlap(d, p):
                return L("原件同步沒有啟用:{which} {d} 與 {p} 重疊(收件匣或 scribe2md 同步資料夾)",
                         which=which, d=d, p=p)
    # 雲端那邊不可在原件樹、知識庫或待處理裡面(或包著它們):會跟攝入搶同一批檔
    for s in srcs:
        for p in (cfg.pending_dir, *cfg.raw_roots, *(rc.repo_dir for rc in cfg.repos)):
            if paths_overlap(s.root, p):
                return L("原件同步沒有啟用:{where} 原件資料夾 {src} 與 {p} 重疊", where=s.where, src=s.root, p=p)
    pend = cfg.pending_dir.resolve()
    if dest.resolve() == pend or pend in dest.resolve().parents:
        return L("原件同步沒有啟用:本機原件資料夾 {dest} 在待處理 {p} 裡面", dest=dest, p=cfg.pending_dir)
    return None


def scan(src: Path, skip_top: tuple[str, ...] = ()) -> tuple[list[tuple[Path, str]], list[Path], list[OSError]]:
    """列出要同步的檔:(實際位置, NFC 的相對路徑)、舊式佔位檔 `.名稱.icloud` 對應的真名(請它下載用),
    以及列不出來的資料夾(os.walk 預設安靜跳過:手機建的群組資料夾還是佔位時,整個群組會永遠不同步、log 一個字都沒有)。
    不跟符號連結、只收一般檔。略過的檔名跟收件匣同一套(inboxes._ignored,含 Google 雲端硬碟沒有內容的 `.gdoc` 等捷徑檔)。"""
    skip = {s.casefold() for s in skip_top}
    found: list[tuple[Path, str]] = []
    stubs: list[Path] = []
    errors: list[OSError] = []
    for dirpath, dirnames, filenames in os.walk(src, onerror=errors.append):
        top = Path(dirpath) == src
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".")
                             and not (top and (d.startswith("_") or d.casefold() in skip)))
        for fn in sorted(filenames):
            p = Path(dirpath) / fn
            if (real := icloud_stub_target(fn)) is not None:
                stubs.append(p.with_name(real))
                continue
            if ignored(fn) or (top and fn.startswith("_")):
                continue
            found.append((p, nfc(p.relative_to(src).as_posix())))
    return found, stubs, errors


class Receipts:
    """原件資料夾最上層的 `_moved.jsonl`:只加不改。"""

    def __init__(self, path: Path):
        self.path = path
        self._seen: set[tuple[str, str]] | None = None

    def ready(self) -> bool:
        """收據檔是佔位檔(被 iCloud 釋放了空間)就不寫:append 到佔位檔在 launchd 底下會失敗或卡住。"""
        try:
            return not is_placeholder(os.stat(self.path))
        except FileNotFoundError:
            return True

    def _load(self) -> set[tuple[str, str]]:
        seen: set[tuple[str, str]] = set()
        try:
            text = self.path.read_text(encoding="utf-8", errors="replace")   # 壞掉的位元組只壞那一行
        except FileNotFoundError:
            return seen
        for line in text.splitlines():
            try:
                rec = json.loads(line)
                seen.add((nfc(rec["path"]), str(rec["sha256"]).lower()))
            except (ValueError, KeyError, TypeError):
                continue   # 壞掉的一行不影響其他行(App 也照這樣讀)
        return seen

    def has(self, rel: str, sha: str) -> bool:
        if self._seen is None:
            self._seen = self._load()
        return (nfc(rel), sha.lower()) in self._seen

    def add(self, rel: str, sha: str, size: int) -> None:
        """加一行並確認寫進去了(讀回來找得到);任何一步不對就丟例外,呼叫的人不可刪來源。"""
        if self.has(rel, sha):
            return
        line = receipt_line(rel, sha, size)
        need_nl, start = False, 0
        try:
            with open(self.path, "rb") as f:
                start = f.seek(0, os.SEEK_END)
                if start > 0:
                    f.seek(-1, os.SEEK_END)
                    need_nl = f.read(1) != b"\n"   # 上一行沒換行結尾:先補,免得兩行黏在一起
        except FileNotFoundError:
            pass
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(("\n" if need_nl else "") + line + "\n")
            f.flush()
            os.fsync(f.fileno())
        # 讀回確認:只讀這次寫的位置之後(一輪搬很多份時,每份都整份重讀會越來越慢)
        with open(self.path, "rb") as f:
            f.seek(start)
            tail = f.read().decode("utf-8", errors="replace")
        if line not in tail.splitlines():
            raise OSError(L("收據 {path} 讀回來找不到剛寫的那一行", path=self.path))
        if self._seen is not None:
            self._seen.add((nfc(rel), sha.lower()))


def _load_state(cfg: Config) -> dict:
    try:
        st = json.loads((cfg.state_dir / STATE_FILE).read_text(encoding="utf-8"))
        if st.get("version") == STATE_VERSION and isinstance(st.get("sources"), dict):
            return st
    except (OSError, ValueError, AttributeError):
        pass
    return {"version": STATE_VERSION, "sources": {}}


def _save_state(cfg: Config, st: dict) -> None:
    path = cfg.state_dir / STATE_FILE
    text = json.dumps(st, ensure_ascii=False)
    try:
        if path.read_text(encoding="utf-8") == text:
            return     # 只複製模式幾乎每輪都沒變:不必每 60 秒重寫一次
    except OSError:
        pass
    tmp = path.with_name("." + path.name + ".tmp")
    cfg.state_dir.mkdir(parents=True, exist_ok=True)
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _request_download(path: Path, src: Source) -> None:
    request_download(path, src.read_download, L("原件同步"))


def _dataless_dir(src: Source) -> Path | None:
    """原件資料夾(或它上面某一層)本身還是佔位、列不出來 → 要請雲端下載的那一層;讀得到、還沒有都回 None。

    手機第一次備份原件,Mac 先收到的是沒有內容的資料夾;launchd 底下的行程不准展開它,列目錄、甚至看它底下的路徑都回
    EDEADLK「Resource deadlock avoided」(2026-12-25 使用者的手機第一次備份就碰到,每輪都讀不了、寄了兩封警示)。"""
    p = src.root
    while True:
        try:
            with os.scandir(p):
                return None
        except OSError as e:
            if e.errno != errno.EDEADLK:
                return None
        try:
            os.stat(p)
            return p            # 看得到它、只是列不出來:就是這一層
        except OSError as e:
            if e.errno != errno.EDEADLK or p.parent == p:
                return p
        p = p.parent            # 連看都看不到:上面那一層也還是佔位


def conflict_alert(rel: str, where: str) -> str:
    # 警示以全文去重、一天一封:只放相對路徑與來源,不放每輪會變的東西
    return L("原件同步:{rel} 在本機原件資料夾已有內容不同的同名檔,不覆蓋、{where} 那份留著;請比對後自己決定留哪份",
             rel=rel, where=where)


def sync(cfg: Config, beat: Callable[[], None] | None = None) -> OrigReport:
    rep = OrigReport()
    dest, srcs = cfg.orig_dest, sources(cfg)
    if dest is None or not srcs:
        return rep
    why = refusal(cfg)
    if why:
        log.warning(why)
        rep.alerts.append(why)
        return rep
    st = _load_state(cfg)
    old_busy, busy = st.get("busy") or {}, {}
    live = []
    for s in srcs:
        waiting = _dataless_dir(s)
        if waiting is not None:
            log.info(L("原件同步:資料夾 %s 還在雲端、內容沒下載,已要求下載,這輪先不做"), waiting)
            _request_download(waiting, s)
            rep.waiting.append(str(waiting))
            n = busy[str(s.root)] = old_busy.get(str(s.root), 0) + 1
            if n >= BUSY_ROUNDS:
                rep.alerts.append(L("原件同步:{where} 原件資料夾 {src} 一直下載不下來,請在 Finder 打開它看看",
                                    where=s.where, src=s.root))
        elif s.root.is_dir():      # App 還沒送過原件(或沒打開這個模式):資料夾還沒有,安靜略過
            live.append(s)
    if busy != old_busy:
        st["busy"] = busy
        _save_state(cfg, st)
    if not live:
        return rep
    if not dest.is_dir():
        rep.alerts.append(L("原件同步:本機原件資料夾 {dest} 不存在,先不同步", dest=dest))
        return rep
    for s in live:
        st["sources"][str(s.root)] = _sync_source(cfg, s, dest, st["sources"].get(str(s.root)) or {}, rep, beat)
    keep = {str(s.root) for s in srcs}
    st["sources"] = {k: v for k, v in st["sources"].items() if k in keep}
    _save_state(cfg, st)
    if rep.copied or rep.moved:
        log.info(L("原件同步:複製 %d 份、移到本機並刪掉雲端那份 %d 份"), len(rep.copied), len(rep.moved))
    return rep


def _sync_source(cfg: Config, src: Source, dest: Path, files: dict, rep: OrigReport,
                 beat: Callable[[], None] | None) -> dict:
    """一個來源一輪;回傳這個來源的新狀態(只留這輪還看得到的檔)。"""
    found, stubs, errors = scan(src.root, cfg.raw_skip_dirs)
    for e in errors:
        if e.filename is not None and Path(e.filename) == src.root:
            rep.alerts.append(L("原件同步:{where} 原件資料夾 {src} 讀不了:{e}", where=src.where, src=src.root,
                                e=e.strerror or e))
            return files
        log.warning(L("原件同步:資料夾 %s 這輪列不出來,下一輪再試:%s"), e.filename, e.strerror or e)
        rep.waiting.append(str(e.filename))
        if e.errno == errno.EDEADLK and e.filename is not None:
            _request_download(Path(e.filename), src)     # 群組資料夾本身還是佔位:不請它下載就永遠列不出來
    for p in stubs:
        _request_download(p, src)
    receipts = Receipts(src.root / RECEIPT)
    last = 0.0
    for path, rel in found:
        if beat is not None and time.monotonic() - last >= BEAT_EVERY:
            beat()
            last = time.monotonic()
        try:
            _one(cfg, src, path, rel, dest / rel, files, receipts, rep)
        except FileNotFoundError:
            files.pop(rel, None)          # 列檔之後才被刪(使用者在「檔案」App 刪了、App 剛歸位搬走)
        except (OSError, ValueError) as e:
            # 一份出事只影響它自己:例外跑出去的話整輪中斷、狀態沒存,下一輪每份都從「等一輪」重來
            log.warning(L("原件同步:%s 這輪沒做完,下一輪再試:%s"), rel, e)
            rep.waiting.append(rel)
    seen = {rel for _, rel in found}
    return {k: v for k, v in files.items() if k in seen}


def _one(cfg: Config, src: Source, path: Path, rel: str, target: Path, files: dict, receipts: Receipts,
         rep: OrigReport) -> None:
    s = os.lstat(path)
    if not stat.S_ISREG(s.st_mode):
        return
    if is_placeholder(s):
        log.info(L("原件同步:%s 是雲端佔位檔、內容還沒下載,這輪先不做"), rel)
        _request_download(path, src)
        rep.waiting.append(rel)
        return
    key = [s.st_size, s.st_mtime_ns]
    prev = files.get(rel) or {}
    if prev.get("stat") != key:
        # 第一次看到、或大小／修改時間變了:等下一輪確定不再變才複製(雲端還在寫、App 剛重送)
        files[rel] = {"stat": key}
        rep.waiting.append(rel)
        return
    if not cfg.orig_delete and prev.get("sha") and prev.get("to"):
        done = target.with_name(prev["to"])
        if _dest_key(done) == prev.get("dest"):
            return   # 已核對過、兩邊都沒變(只複製模式每輪都會走到這裡)
    # 大小與修改時間都沒變就沿用上一輪算的(撞名、複製失敗時也記了):每輪重算太貴。只用來挑落點、核對複製,
    # 刪除前 _move_out 一律從磁碟重算兩邊
    sha = prev.get("sha") or sha256_of(path)
    placed = _place(path, rel, target, sha, rep, src.where)
    if placed is None:
        files[rel] = {"stat": key, "sha": sha}
        return
    files[rel] = {"stat": key, "sha": sha, "to": placed.name, "dest": _dest_key(placed)}
    if cfg.orig_delete:
        _move_out(src, path, rel, placed, sha, receipts, rep)


def _place(path: Path, rel: str, target: Path, sha: str, rep: OrigReport, where: str) -> Path | None:
    """放進本機原件樹,回傳本機那份的位置;這輪放不了回 None。

    原名沒有就複製過去;原名已有同內容就是它。原名已有**不同內容**(手機重送改過的新版、兩個來源撞名)→
    另存成 `檔名_2`、`_3`……(已有同內容的那個就是它),絕不覆蓋(使用者 2026-12-21 選「另存 _2」)。
    收據照樣記手機那邊的路徑(App 照它標「已移到電腦」);Wiki 頁的「來源」仍指著原名那份。"""
    for n in range(1, MAX_SUFFIX + 1):
        cand = target.with_name(suffixed(target.name, n))
        if cand.exists() or cand.is_symlink():
            if cand.is_file() and not cand.is_symlink() and sha256_of(cand) == sha:
                rep.same.append(rel)
                return cand
            continue
        try:
            copy_verified(path, cand.parent, cand.name, sha)
        except (VerifyError, FileExistsError) as e:
            log.warning(L("原件同步:%s 複製沒成功,下一輪再試:%s"), rel, e)
            rep.waiting.append(rel)
            return None
        if n > 1:
            log.info(L("原件同步:%s 本機已有內容不同的同名檔,另存成 %s"), rel, cand.name)
            rep.renamed.append(rel)
        rep.copied.append(rel)
        return cand
    log.warning(L("原件同步:%s 本機已有內容不同的同名檔,不覆蓋"), rel)
    rep.conflicts.append(rel)
    rep.alerts.append(conflict_alert(rel, where))
    return None


def _dest_key(target: Path) -> list | None:
    try:
        s = os.lstat(target)
    except FileNotFoundError:
        return None
    return [s.st_size, s.st_mtime_ns]


def _move_out(src: Source, path: Path, rel: str, target: Path, sha: str, receipts: Receipts, rep: OrigReport) -> None:
    """收據先、刪除後。刪之前兩邊都從磁碟重算:本機那份要對得上,來源也要還是同一份(App 可能剛重送)。
    Google 雲端硬碟刪的檔會進它的垃圾桶(30 天),iCloud 進「最近刪除」——都不是本程式要靠的備份。"""
    if sha256_of(target) != sha:
        log.warning(L("原件同步:%s 本機那份核對不上,不刪雲端那份"), rel)
        return
    before = os.lstat(path)
    size = before.st_size
    if sha256_of(path) != sha:
        log.info(L("原件同步:%s 在雲端剛被換過,這輪不刪"), rel)
        return
    if not receipts.ready():
        log.info(L("原件同步:收據 %s 是雲端佔位檔,先請它下載,這輪不刪"), receipts.path)
        _request_download(receipts.path, src)
        rep.waiting.append(rel)
        return
    try:
        receipts.add(rel, sha, size)
    except OSError as e:
        log.warning(L("原件同步:%s 寫收據失敗,不刪雲端那份:%s"), rel, e)
        return
    fsync_path(target)
    now = os.lstat(path)
    if (now.st_ino, now.st_size, now.st_mtime_ns) != (before.st_ino, before.st_size, before.st_mtime_ns):
        # 重算之後 App 剛好重送:那是新的一份,收據的 sha256 對不上它,App 不會誤標;下一輪照新的一份處理
        log.info(L("原件同步:%s 在雲端剛被換過,這輪不刪"), rel)
        return
    os.unlink(path)
    rep.moved.append(rel)
