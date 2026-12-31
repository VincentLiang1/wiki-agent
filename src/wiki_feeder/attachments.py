"""會議的附件(spec §2.10、§5.18,使用者 2026-12-31):手機在「電腦知識庫」模式替會議加的簡報、報價單、照片。

跟會議助手 App 的約定:會議 md 放收件匣根目錄,附件放 `_attachments/<會議 md 主檔名>/<檔名>`;以前單獨送過的
列在會議 md 檔頭的 `attachments`／`attachments_sha256`。附件是原檔(PDF、PPTX),寫不進檔頭,所以靠資料夾認。

整理方式以手機模式的規則為準(scribe2md-ios CloudRules 第 9 條;使用者 2026-12-31「都以手機模式為準」):
- 會議收到了、還沒寫好:附件排在它後面(`waiting`),重點寫進會議頁,值得單獨一頁的才另開
- 會議還沒到:不等,當一般文件編頁;會議到了再把重點補進會議頁、兩頁互連
- 以前單獨送過的:只互連

會議與附件寫進哪幾頁由程式從處理紀錄查好、放進提示。頁面清單來自先前的攝入回報(不可信):只給真的存在的內容頁。
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from .config import Config, RepoConfig
from .ledger import Ledger, Received
from .receipts import _exists, _said, is_page

DIR = "_attachments"                 # 收件匣第一層的固定名稱:跟 App 的約定,改前先問 scribe2md-ios
PERSONAL_INBOX_DIR = "Personal"      # 收件匣裡這個資料夾的檔:使用者指定只進個人庫(§3.5)
MAX_PAGES = 5
_STAMP = re.compile(r"\d{4}-\d{2}-\d{2}_\d{6}_")
_SHA = re.compile(r"\b[0-9a-f]{64}\b")


def _parts(rel: str) -> list[str]:
    parts = rel.split("/")
    return parts[1:] if len(parts) > 1 and parts[0].casefold() == PERSONAL_INBOX_DIR.casefold() else parts


def meeting_of(rel: str) -> str | None:
    """附件的「原路徑」→ 那場會議 md 的主檔名;不是附件回 None。使用者自己建的子資料夾不算。"""
    parts = _parts(rel)
    return parts[1] if len(parts) > 2 and parts[0].casefold() == DIR else None


def _meeting_stem(rel: str) -> str | None:
    """會議 md 一定在收件匣根目錄(或 Personal/ 底下)。"""
    parts = _parts(rel)
    return parts[0][:-3] if len(parts) == 1 and parts[0].lower().endswith(".md") else None


def _key(stem: str) -> str:
    return unicodedata.normalize("NFC", stem).casefold()


def _same(a: str, b: str) -> bool:
    """同一場:主檔名相同,或開頭的日期時間相同(會議改過標題重送,只有後半變)。"""
    m = _STAMP.match(a)
    return _key(a) == _key(b) or (m is not None and b.startswith(m.group()))


def _meetings(ledger: Ledger, stem: str) -> list[Received]:
    """這場會議收過的每一份,舊的在前。主檔名完全相同的優先,沒有才比日期時間:兩場可能同一秒開始(2026-12-31 審查)。"""
    rows = _same_time(ledger, stem)
    return [r for r in rows if _key(_meeting_stem(r.original_path) or "") == _key(stem)] or rows


def _same_time(ledger: Ledger, stem: str) -> list[Received]:
    """主檔名相同、或日期時間相同的每一份(改過標題的同一場,或同一秒的另一場)。"""
    return [r for r in ledger.received() if (s := _meeting_stem(r.original_path)) is not None and _same(stem, s)]


def _one_meeting(rows: list[Received]) -> bool:
    return len({_key(_meeting_stem(r.original_path) or "") for r in rows}) == 1


def waiting(cfg: Config, ledger: Ledger, rel: str) -> bool:
    """附件的那場會議收到了、還會攝入:附件這輪先不攝入。會議停止重試、不收、STOP 過、檔案被移走都不再等,不會永遠卡著。"""
    stem = meeting_of(rel)
    if stem is None:
        return False
    for m in _meetings(ledger, stem):
        if m.convert_status == "failed" and m.convert_attempts >= cfg.convert_max_attempts:
            continue
        todo = m.status in (None, "moving", "moved") or (m.status == "failed" and m.attempts < cfg.ingest_max_attempts)
        if todo and Path(m.path).exists():
            return True
    return False


def said_private(result: str | None) -> bool:
    """存下的攝入回報(`ingests.result`)說這份只進個人庫;失敗過的也看得出來(`private` 由程式記,重試清空回報時留著)。"""
    try:
        saved = json.loads(result or "{}")
    except ValueError:
        return False
    if not isinstance(saved, dict):
        return False
    said = saved.get("claude")
    return bool(saved.get("private")) or (isinstance(said, dict) and said.get("scope") == "personal")


def follows_private(ledger: Ledger, rel: str, personal: str) -> bool:
    """附件的那場會議是私人的:只進個人庫(personal 是它的代號)。會議一直沒攝入成功也要看得出來——投遞在 Personal/、
    或攝入時判成個人卻寫不回去——不然它的附件會被當成一般文件進公事庫。分不出是哪一場時,有一場是私人的就算。"""
    stem = meeting_of(rel)
    if stem is None:
        return False
    rows = _meetings(ledger, stem)
    if not any(m.status == "done" for m in rows):
        rows = _same_time(ledger, stem)     # 這個名稱的沒攝入成功:可能改了標題重送,私不私人記在另一個名稱上
    each: dict[str, list[Received]] = {}
    for m in rows:
        each.setdefault(_key(_meeting_stem(m.original_path) or ""), []).append(m)
    return any(_private(rows, personal) for rows in each.values())


def _private(rows: list[Received], personal: str) -> bool:
    """同一場會議收過的每一份:攝入成功過就看進了哪個庫,都沒有才看投遞位置與失敗時的判斷。"""
    if done := [m for m in rows if m.status == "done"]:
        return any(m.repo == personal for m in done)
    return any(m.original_path.split("/")[0].casefold() == PERSONAL_INBOX_DIR.casefold() or said_private(m.result)
               for m in rows)


@dataclass
class Known:
    """已經攝入的一份:原件在原件樹的位置、寫進的頁。"""
    raw: str
    pages: list[str] = field(default_factory=list)
    early: bool = False      # 當這場的附件送來、會議還沒到就先編了頁的:重點要補進會議頁;其餘只互連
    folder: str = ""         # 附件資料夾寫的是另一個會議名稱(日期時間相同):改過標題的同一場,或同一秒的另一場


def _raw_name(rc: RepoConfig, p: Path) -> str:
    return "\\".join((rc.raw_root.name, *p.relative_to(rc.raw_root).parts)) if p.is_relative_to(rc.raw_root) else p.name


def _known(cfg: Config, rc: RepoConfig, r: Received) -> Known | None:
    if r.status != "done" or r.repo != rc.key:
        return None      # 進了另一個庫的不給:個人 WIKI 的頁不可提到公事庫
    try:
        reported = json.loads(r.result or "{}").get("pages")
    except (ValueError, AttributeError):
        reported = None
    # 只排除寫明是另一個庫的:庫名是 LLM 填的,會寫成「個人 WIKI」這類說法(2026-12-31 端到端實測),頁在不在由下面查
    others = {o.repo_dir.name for o in cfg.repos if o.key != rc.key}
    here = [p for p in (reported if isinstance(reported, list) else [])
            if isinstance(p, dict) and str(p.get("repo")) not in others]
    pages = [p for p in _said(here) if is_page(p) and _exists(rc, p)]
    return Known(_raw_name(rc, Path(r.path)), list(dict.fromkeys(pages))[:MAX_PAGES])


def _listed(raw: Path) -> list[str]:
    """會議 md 檔頭 `attachments_sha256` 列的(約定寫成一行)。"""
    try:
        lines = raw.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    except OSError:
        return []
    if not lines or lines[0].strip() != "---":
        return []
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if line.startswith("attachments_sha256:"):
            return _SHA.findall(line)
    return []


def _attached(cfg: Config, ledger: Ledger, rc: RepoConfig, stem: str, raw: Path) -> list[Known]:
    """這場會議以前收過的附件:放在它的附件資料夾送來的(含內容早就收過、被當重複清掉的),與檔頭列的。"""
    def ours(rel: str) -> bool:
        return (m := meeting_of(rel)) is not None and _same(m, stem)

    rows = {r.sha256: r for r in ledger.received()}
    meetings = {_key(s) for r in rows.values() if (s := _meeting_stem(r.original_path)) is not None}
    out = []
    for sha in dict.fromkeys([s for s, rel in ledger.arrivals() if ours(rel)] + _listed(raw)):
        if sha in rows:
            k = _known(cfg, rc, rows[sha])
            if k is not None:
                k.early = ours(rows[sha].original_path)
                folder = meeting_of(rows[sha].original_path) if k.early else None
                if folder is not None and _key(folder) != _key(stem) and _key(folder) in meetings:
                    k.folder = " ".join(folder.split())
        else:
            # 沒經過本程式的(Windows 上手動攝入):只知道原件在哪,頁讓 claude 照來源找
            there = ledger.raw_lookup(sha, rc.raw_root)
            k = Known(_raw_name(rc, Path(there))) if there and Path(there).is_relative_to(rc.raw_root) else None
        if k is not None:
            out.append(k)
    return out


def _line(k: Known, prefix: str) -> str:
    # 同一秒的另一場:程式分不出來,交給讀得到內容的 claude 判斷
    maybe = (f"(送來時寫的會議是 `{k.folder}`:跟這份是同一場、只是改過標題才照做,是另一場就不要理它)" if k.folder else "")
    return f"原件 `{k.raw}`{maybe}," + (f"寫進的頁:{'、'.join(f'`{prefix}{p}`' for p in k.pages)}" if k.pages
                               else "寫進哪一頁沒有紀錄,用 Grep 找來源寫著它的頁")


def prompt(cfg: Config, ledger: Ledger, rc: RepoConfig, rel: str, raw: Path, stage: Path | None = None,
           judged: bool = False) -> str:
    """附件、或以前收過附件的會議,要加進攝入提示的段落;都不是就空字串。

    rc 是這一份會進的庫;進個人庫時 stage 是它的副本(頁面路徑要寫副本的)。judged:歸屬還要 claude 自己判斷。"""
    prefix = f"{stage}/" if stage is not None else ""
    stem = meeting_of(rel)
    if stem is not None:
        name = " ".join(stem.split())
        how = ("**把這份附件的重點寫進會議那一頁對應的段落**,那一頁的來源加列這份附件,不要替附件另開新頁;"
               "只有值得單獨一頁的(合約、規格書)才另開,跟會議頁互相加上連結")
        rows = _meetings(ledger, stem)
        done = [k for m in rows if (k := _known(cfg, rc, m)) is not None]
        other = ("  這份的 scope 填 personal 時,會議的頁在另一個庫:不要改、不要連、不要提,當一般文件在副本編頁\n" if judged else "")
        if done and _one_meeting(rows):
            return (f"- ⚠️ 這份是一場會議的**附件**,那場會議(`{name}`)已經攝入:{_line(done[-1], prefix)}\n"
                    f"  {how}(優先於下面第 1 條)。原件放的群組跟會議原件同一個,回報的 pages 第一個放會議那一頁\n{other}")
        m = _STAMP.match(stem)
        if stage is not None:
            return (f"- 這份是一場會議的**附件**,那場會議(`{name}`)在個人 WIKI 裡還沒有紀錄。先用 Grep 在副本 `{prefix}Wiki_Pages/` "
                    f"的頁面來源找 `{m.group() if m else name}`:有那場會議的頁,就{how};沒有就當一般文件在副本編頁。"
                    "**不要找、不要連、不要提本庫裡的會議頁**\n")
        return (f"- 這份是一場會議的**附件**,那場會議(`{name}`)還沒有攝入的紀錄。先用 Grep 在頁面的來源找 "
                f"`{m.group() if m else name}`:有那場會議的頁,就{how};沒有就當一般文件編頁,不必等會議、也不必寫進 questions"
                f"(會議到了,程式會叫人把重點補進會議頁、兩頁互連)\n{other}")
    mine = _meeting_stem(rel)
    known = _attached(cfg, ledger, rc, mine, raw) if mine is not None else []
    if not known:
        return ""
    early, old = [k for k in known if k.early], [k for k in known if not k.early]
    text = "- ⚠️ 這份是會議逐字稿,它有附件以前已經攝入:\n"
    if early:
        text += ("".join(f"  - {_line(k, prefix)}\n" for k in early)
                 + "    以上:讀附件的頁,**把重點補進這場會議頁對應的段落**,會議頁的來源加列附件的原件,附件的頁與會議頁**互相加上連結**。"
                 "本來就寫在會議頁裡的(這是會議重送):改寫時保留附件的重點與來源\n")
    if old:
        text += ("".join(f"  - {_line(k, prefix)}\n" for k in old)
                 + "    以上是更早就單獨收過的:附件的頁與會議頁**互相加上連結**、會議頁的來源加列它就好,不要把內容搬過來\n")
    if judged:
        text += "  這份的 scope 填 personal 時,上面的附件頁在另一個庫:不要連、不要提\n"
    return text
