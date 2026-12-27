"""回填頁的來源原件:複製一份到個人原件樹(spec §5.17,使用者 2026-12-27)。

公事庫攝入時寫進個人庫的頁,兩庫不可互相引用,來源只能寫 `Raw_Sources\\群組\\檔名`;原件卻只在公事原件樹,照頁面找不到。
做法:**頁面的來源寫了哪裡、那裡還沒有檔,就把這一筆的原件複製過去**。兩條路共用:
- 電腦攝入(`after_backfill`):回填寫回個人庫之後,看這次新寫的來源
- 手機送的(`queue`／`catch_up`,原件同步叫):雲端 Claude 改頁、推到個人庫,原件之後才同步到這台;照檔名找

頁面是照不可信的內容寫的,所以程式守三件事:只複製「這一筆的原件」、只放進個人原件樹既有的群組(`safe_subpath`)、
**文字或檔名有公司字眼(`Config.backfill_forbidden`)、或沒有文字可查的一律不複製**。只增不刪、絕不覆蓋。
"""
from __future__ import annotations

import logging
import re
import time
import unicodedata
from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING

from .config import Config, RepoConfig
from .doc2md import TEXT_EXTS
from .i18n import L
from .mover import VerifyError, copy_verified, sha256_of

if TYPE_CHECKING:
    from .originals import Filing

log = logging.getLogger(__name__)

RETRY = 600              # 秒;頁面還沒推上來,隔多久再看一次(兩個庫分開推,2026-12-27 實測差 3 分鐘)
GIVE_UP = 3 * 3600       # 秒;多久都沒有頁面寫它就是沒回填(多數原件都這樣),不再找
GIT_GIVE_UP = 86400      # 秒;同一份一直查不了(git 每次都出錯)多久就請人看


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def personal_repo(cfg: Config) -> RepoConfig | None:
    """公事庫回填的那個個人庫(原件複製到它的原件樹、判斷歸屬 §5.12 也用它);單庫、代管的庫(朋友版)沒有。"""
    if not cfg.has_backfill or cfg.repo(cfg.target_repo).managed:
        return None
    return cfg.repo(cfg.backfill_repo)


def refusal(cfg: Config, names: Iterable[str], text: str | None) -> str:
    """這份原件為什麼不可複製到個人原件樹;可以就回空字串。"""
    if text is None:
        return L("沒有文字可以檢查有沒有公司內容")
    hay = _nfc("\n".join([*names, text])).casefold()
    if any(_nfc(w).casefold() in hay for w in cfg.backfill_forbidden):
        return L("檔名或內容提到公司")
    return ""


def read_text(p: Path) -> str | None:
    """嚴格解碼:解不開的(Big5、壞檔)當成沒有文字可查——解成亂碼就比對不到公司字眼、照樣放行(2026-12-28 審查)。"""
    try:
        data = p.read_bytes()
        text = data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except (OSError, UnicodeError):
        return None
    return None if "\x00" in text else text


_FRONT = re.compile(r"\A---\n(.*?)\n---(?:\n|\Z)", re.S)
_KINDS = re.compile(r"^lossy_kinds:(.*(?:\n[ \t-].*)*)", re.M)
# 只認得這些「字都在、只掉了格式」的失真(doc2md 的 docmd.KIND_*):其他的(沒辨識出來、被截掉、圖表、附件…)與沒看過的,
# 都當成有字沒讀到(script_data、blank_page 聽起來無害,但真的掉了字才會寫進檔頭)——讀得到的部分沒有公司字眼,不代表沒讀到的那一頁也沒有
_HARMLESS = frozenset({"merged_cells", "cell_color", "strike", "cell_comment", "side_by_side_layout", "nested_table",
                       "conditional_format", "numbering", "ocr", "scanned_page", "legacy_upgrade", "speaker_check"})
# scanned_page 辨識成功也會記,要看那一頁自己的註記
_UNREAD = re.compile(r"^[〔\[].*(?:沒有辨識出|無法渲染|尚未取出|no text was recognized|couldn't be rendered|hasn't been extracted)",
                     re.M | re.I)
_PHOTO_INFO = re.compile(r"^\*\*(?:拍攝資訊|Photo details)\*\*(?:\n- .*)*", re.M)
_NOT_BODY = re.compile(r"(?:#.*|〔.*〕|\[[^\]]*\]|!\[.*\)|<!--.*-->)?")


def checkable(text: str | None) -> str | None:
    """轉寫、辨識文字查不查得了:有字沒讀到,或去掉檔頭、標題、拍攝資訊、〔…〕註記之後沒有內文,就當成沒有文字(回 None)。"""
    if text is None or "\ufffd" in text:
        return None
    text = text.removeprefix("\ufeff").replace("\r\n", "\n")
    front = _FRONT.match(text)
    kinds = _KINDS.search(front.group(1)) if front else None
    if kinds and set(re.findall(r"\w+", kinds.group(1))) - _HARMLESS:
        return None
    body = text[front.end():] if front else text
    if front and _UNREAD.search(body):
        return None
    lines = _PHOTO_INFO.sub("", body).split("\n")
    return text if any(not _NOT_BODY.fullmatch(ln.strip()) for ln in lines) else None


def raw_text(raw: Path, side: dict) -> str | None:
    """拿來檢查的文字:轉寫;原件本身是文字檔就是它自己。都沒有回 None。"""
    if raw.suffix.lower() in TEXT_EXTS:
        return checkable(read_text(raw))
    md = (side.get("轉寫") or {}).get("md")
    return checkable(read_text(Path(md))) if md else None


def why_not(cfg: Config, raw: Path, side: dict) -> str:
    """電腦攝入的這一筆為什麼不可複製(叫 claude 之前就查好、寫進提示);可以就回空字串。"""
    if side.get("來源") == "FUTURES":
        return L("公司端投遞的檔")
    return refusal(cfg, [raw.name, str(side.get("原路徑") or "")], raw_text(raw, side))


def cited(text: str, rc: RepoConfig, groups: Iterable[str], suffix: str) -> tuple[set[tuple[str, ...]], set[str]]:
    """頁面裡 `Raw_Sources\\群組\\…\\檔名` 這種來源(反引號包著)→ (合格的相對路徑, 不合格的原文)。
    合格:副檔名相同、群組是既有的、`safe_subpath` 收。"""
    from .ingest import safe_subpath
    known = {_nfc(g): g for g in groups}
    good, bad = set(), set()
    for m in re.finditer(r"`" + re.escape(rc.raw_root.name) + r"[\\/]([^`\n]+)`", text):
        parts = safe_subpath(_nfc(m.group(1)), suffix)
        if parts and len(parts) >= 2 and parts[0] in known:
            good.add((known[parts[0]], *parts[1:]))
        else:
            bad.add(_nfc(m.group(1)))
    return good, bad


def _last(where: str) -> str:
    return re.split(r"[\\/]", where)[-1].strip()


def _copy(src: Path, rc: RepoConfig, parts: tuple[str, ...]) -> str:
    """複製到頁面寫的位置。成功(或已經是同一份)回空字串,不行回原因。"""
    dest = rc.raw_root.joinpath(*parts)
    try:
        if not dest.resolve().is_relative_to(rc.raw_root.resolve()):
            return L("位置不在個人原件樹裡")
        sha = sha256_of(src)
        if dest.exists() or dest.is_symlink():
            return "" if dest.is_file() and sha256_of(dest) == sha else L("那裡已有內容不同的同名檔,不覆蓋")
        copy_verified(src, dest.parent, dest.name, sha)
    except (OSError, VerifyError) as e:
        return str(e)
    log.info(L("%s 複製一份到個人原件樹:%s"), src.name, "/".join(parts))
    return ""


def _place(src: Path, rc: RepoConfig, want: set[tuple[str, ...]], bad: set[str], why: str) -> tuple[str, str]:
    """頁面寫了 want(合格)與 bad(不合格)這些位置 → (給人看的位置, 沒複製成的原因;複製了或本來就有就空字串)。
    本來就有一樣的那份回 ("", "")。位置是照不可信的內容寫的:一次只收一個,不照頁面寫幾個就複製幾份。"""
    shown = L("、").join([*("\\".join((rc.raw_root.name, *p)) for p in sorted(want)[:3]),
                         *(f"{rc.raw_root.name}\\{b[:120]}" for b in sorted(bad)[:3])])
    if want:
        sha = sha256_of(src)
        there = {p for p in want if (d := rc.raw_root.joinpath(*p)).is_file() and sha256_of(d) == sha}
        want = want - there
        if there and not want and not bad:
            return "", ""
    if why:
        return shown, why
    if bad:
        return shown, L("那個位置不能放(群組資料夾不存在,或路徑、檔名不合規則)")
    if len(want) > 1:
        return shown, L("一次寫了 {n} 個不存在的位置,不知道是哪一個", n=len(want))
    return shown, _copy(src, rc, next(iter(want)))


# -- 電腦攝入 ------------------------------------------------------------------

def after_backfill(rc: RepoConfig, src: Path, names: Iterable[str], why: str,
                   pages: Iterable[tuple[str, str]], groups: list[str]) -> list[str]:
    """回填已寫回個人庫。pages 是每一頁 (原本的內容, 新的內容),只看這次新寫的來源。回傳摘要備註。"""
    new: set[tuple[str, ...]] = set()
    odd: set[str] = set()
    for old, text in pages:
        (good, bad), (good0, bad0) = cited(text, rc, groups, src.suffix), cited(old, rc, groups, src.suffix)
        new |= good - good0
        odd |= bad - bad0
    mine = {_nfc(n) for n in names}
    want = {p for p in new if p[-1] in mine}
    odd = {b for b in odd if _last(b) in mine}
    # 檔名不是這一筆的:指到已經有的檔是引用別的原件;不存在的不照它的檔名放(頁面決定檔名,就能放成 CLAUDE.md)
    others = sorted("\\".join((rc.raw_root.name, *p)) for p in new - want if not rc.raw_root.joinpath(*p).exists())
    notes = [_not_copied(L("、").join(others[:3]), L("那裡沒有這個檔,檔名也不是這一筆的原件"))] if others else []
    if not want and not odd:
        return notes
    try:
        where, bad_why = _place(src, rc, want, odd, why)
    except OSError as e:
        where, bad_why = "\\".join((rc.raw_root.name, src.name)), str(e)
    if bad_why:
        return [_not_copied(where, bad_why), *notes]
    return [L("原件另複製一份給個人 WIKI:{where}", where=where), *notes] if where else notes


def _not_copied(where: str, why: str) -> str:
    return L("個人 WIKI 的頁面來源寫 {where},原件沒有複製過去:{why};請改掉頁面的來源", where=where, why=why)


# -- 手機送的 ------------------------------------------------------------------

def queue(waiting: dict, placed: Path, rel: str) -> None:
    """公事庫收的手機原件剛落地:記下來,之後看個人庫的頁有沒有寫它。waiting 是原件同步狀態檔裡的一段。"""
    waiting[rel] = {"path": str(placed), "since": time.time(), "tried": 0}


def catch_up(cfg: Config, waiting: dict, filing: Filing) -> list[str]:
    """看個人庫最新的頁(抓進自己的 ref)有沒有把來源寫成這份原件。就地改 waiting,回傳警示。"""
    from .ingest import groups_of
    rc, now = personal_repo(cfg), time.time()
    alerts: list[str] = []
    if rc is None:
        waiting.clear()
        return alerts
    due = {rel: w for rel, w in waiting.items() if not 0 <= now - w["tried"] < RETRY}
    if not due:
        return alerts
    for w in due.values():
        w["tried"] = now         # 先記:抓不到(斷網)也等下一次,不必每輪重抓
    ref, groups = filing.fetch(rc), groups_of(rc.raw_root, cfg.raw_skip_dirs)
    for rel, w in due.items():
        src = Path(w["path"])
        try:
            done, alert = _settle(cfg, rc, filing, ref, groups, rel, src, now - w["since"] >= GIVE_UP)
        except OSError as e:     # 一份出錯只影響它自己:留著下次再試,別份的警示與進度照算
            log.warning(L("原件同步:%s 查不了個人 WIKI 的頁有沒有寫它,下一次再試:%s"), rel, e)
            done = now - w["since"] >= GIT_GIVE_UP
            alert = L("原件同步:{rel} 一直查不了要不要複製給個人 WIKI,不再試;原件在 {src}", rel=rel, src=src) if done else ""
        if alert:
            alerts.append(alert)
        if done:
            del waiting[rel]
    return alerts


def _settle(cfg: Config, rc: RepoConfig, filing: Filing, ref: str, groups: list[str], rel: str, src: Path,
            expired: bool) -> tuple[bool, str]:
    """一份原件:(處理完了沒, 警示)。"""
    name = _nfc(Path(rel).name)
    good, odd = cited(filing.git(rc, "grep", "-hF", "-e", name, ref, "--", "Wiki_Pages/*.md"), rc, groups, src.suffix)
    want, bad = {p for p in good if p[-1] == name}, {b for b in odd if _last(b) == name}
    if not src.is_file():
        return True, ""
    if not want and not bad:
        return expired, ""
    text = read_text(src) if src.suffix.lower() in TEXT_EXTS else _inbox_text(filing, cfg.repo(cfg.target_repo), name)
    where, why = _place(src, rc, want, bad, refusal(cfg, [rel], checkable(text)))
    if not why:
        return True, ""
    return True, L("個人 WIKI 的頁面來源寫 {where},原件沒有複製過去:{why}。原件在 {src};"
                   "沒有公司內容的話請自己複製,有的話請改掉頁面的來源", where=where, why=why, src=src)


def _inbox_text(filing: Filing, rc: RepoConfig, name: str) -> str | None:
    """照片、PDF 沒有本機轉寫:手機送的辨識文字在 `_inbox/<同主檔名>.md`,處理完刪了,從 git 歷史拿。"""
    ref, path = filing.fetch(rc), f"_inbox/{Path(name).stem}.md"
    gone = filing.git(rc, "--literal-pathspecs", "log", "-1", "--format=%H", "--diff-filter=D", ref, "--", path).strip()
    return filing.git(rc, "show", f"{gone}^:{path}") or None if gone else None
