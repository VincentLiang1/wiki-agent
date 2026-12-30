"""收件紀錄 `_receipts.jsonl`(spec §2.9、§5.16):手機送來的檔寫進了哪幾頁,讓手機的會議頁點得過去。

使用者 2026-12-27 同意做(scribe2md-ios 轉述);格式是跟手機 App 的共用約定,要改先跟 scribe2md-ios、scribe2md-android 講:
- 庫的根目錄,一行一筆、只加不改:{"sha256": 收件當下原始位元組, "pages": ["Wiki_Pages/群組/頁.md"], "at": ISO 8601}
- 以前的只補一次(「只要做一次,不要一直做」):補的內容與記號 {"backfilled": ISO 8601} 同一個 commit,跟著 git 走

代管的庫(朋友版)接了 GitHub 才寫(`wanted`):手機從 GitHub 讀,只在本機的庫寫了沒有人看。之後才接上 GitHub 的,
那時再補以前的。舊版的進門檢查不認得這個檔會整輪不攝入,同一個庫有兩台電腦、一台還沒更新時,等它自動更新就恢復
(更新跟攝入分開跑,不受影響;使用者 2026-12-27 決定認得與開始寫同一版發)。

攝入完成先進待寫佇列(`receipts_pending.json`),庫乾淨、沒有沒驗證過的 commit 才由程式寫檔、另外 commit。
寫不成就留在佇列、下一輪再試,**絕不讓那一筆攝入變成失敗**。STOP 補完的只排佇列:STOP 期間多一個 commit 就不能自動解除。
"""
from __future__ import annotations

import json
import logging
import os
import re
import stat
import subprocess
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path

from .config import Config, RepoConfig
from .i18n import L
from .ledger import Ledger
from .proc import run_net

log = logging.getLogger(__name__)

FILE = "_receipts.jsonl"
PHONE_SOURCES = ("iCloud", "Google Drive")     # collect.build_inboxes 的入口名稱;公司端與 OneDrive 的不寫
PENDING_FILE = "receipts_pending.json"
CHECKED_FILE = "receipts_checked.json"          # 查過、這台沒有東西要補的庫:只記在這台,不寫進庫
ROOT = "Wiki_Pages/"
WRITING_FILE = "receipts_writing.json"          # {庫的代號: 動手前的 HEAD}:先記再做,斷電、鎖檔之後看得出做到哪
MAX_BYTES = 5 * 1024 * 1024                     # 跟手機的上限一樣:超過的手機當成沒有,這邊也不讀(遠端來的,不可信)
ALERT_AFTER = timedelta(days=1)                 # 排著這麼久還寫不進去就寄信
NOT_PAGES = ("index.md", "readme.md")
# 只補相關連結的一行:`- [頁](頁.md)`,後面沒字、或照庫的規則接「— 類型：一句話」(三語的類型,wikitemplate.py)。
# 條列內文夾連結的不是這個樣子,算內容;認不得的一律算內容(寧可多列)
_LINK_LINE = re.compile(r"\s*[-*+]\s+(?:★\s*)?\[[^\]]*\]\([^)]+\.md(?:#[^)]*)?\)\s*(?:[—–-]+\s*"
                        r"(?:基礎|進階|對比|對立|基础|进阶|对比|对立|basics|further|comparison|opposing)\s*[:：].*)?", re.I)
# 跟著連結一起動的:這一區的標題、分隔線、只有日期的更新日期
_LINK_TRIM = re.compile(r"\s*|---+\s*|#{2,6}\s*(?:相關(?:頁面|連結)|相关(?:页面|链接)|延伸閱讀|延伸阅读|Related pages)\s*"
                        r"|\W*(?:更新日期|最後更新|最后更新|更新|updated|last updated)\W*\d{4}[-/]\d{1,2}[-/]\d{1,2}\W*", re.I)


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def is_page(rel: str) -> bool:
    return rel.startswith(ROOT) and rel.endswith(".md") and rel.rsplit("/", 1)[-1].casefold() not in NOT_PAGES


def _exists(rc: RepoConfig, p: object) -> bool:
    """這一頁在庫裡。p 是遠端來的或攝入回報的(不可信):先看寫法才碰磁碟——Windows 上 `\\\\主機\\…` 光是查有沒有就會連出去。"""
    if not isinstance(p, str) or not is_page(p) or re.search(r"[\\:\x00]", p) or ".." in p.split("/"):
        return False
    try:
        return (rc.repo_dir / p).is_file()
    except (OSError, ValueError):       # 名字太長、含不成對的代理字元
        return False


def _dump(row: dict) -> str:
    return json.dumps(row, ensure_ascii=False, separators=(",", ":"))


def read(repo: Path) -> tuple[list[dict], bool]:
    """(各筆紀錄, 補過以前的沒)。壞行、不認得的行略過,跟手機的讀法一樣。"""
    f = repo / FILE
    try:
        st = os.lstat(f)
    except FileNotFoundError:
        return [], False
    if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_BYTES:
        raise OSError(L("{repo} 的 {file} 不是一般檔案、或超過 {mb} MB,不讀也不寫", repo=repo.name, file=FILE,
                        mb=MAX_BYTES // 1024 // 1024))
    text = f.read_text(encoding="utf-8", errors="replace")
    rows, done = [], False
    for line in text.split("\n"):
        try:
            row = json.loads(line)
        except (ValueError, RecursionError):      # RecursionError:一行上萬個 `[`
            continue
        if isinstance(row, dict):
            done = done or "backfilled" in row
            if isinstance(row.get("sha256"), str):
                rows.append(row)
    return rows, done


def _load(path: Path, empty):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, type(empty)) else empty
    except (OSError, ValueError):
        return empty


def _save(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _said(reported: list) -> list[str]:
    out = []
    for x in reported:
        p = _nfc(str(x.get("path", "")) if isinstance(x, dict) else str(x)).replace("\\", "/")
        out.append(p[p.index(ROOT):] if ROOT in p else p)
    return out


LINK_MAX = 2000


def _only_links(rc: RepoConfig, before: str, page: str) -> bool:
    """這一頁這次加的、刪的每一行都只是相關連結。"""
    from .ingest import NET_TIMEOUT, IngestError
    # 不經 git():手動放的 Big5 頁解不開,Mac 丟例外、Windows 是 stdout 變 None,整筆紀錄就寫不成。
    # 換成替代字元,對不上連結的樣子就算改了內容
    r = run_net(["git", "diff", "-U0", "--no-renames", "--no-ext-diff", before, "HEAD", "--", f":(literal){page}"],
                NET_TIMEOUT, cwd=rc.repo_dir, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise IngestError(L("git {args}({repo})失敗:{err}", args="diff", repo=rc.repo_dir.name, err=r.stderr.strip()))
    body = r.stdout.partition("\n@@")[2].split("\n")[1:]
    # 很長的一行一定是內容;不先擋,特製的一行會讓正則跑幾十秒(2026-12-30 資安審查)
    return all(len(x) <= LINK_MAX and (_LINK_LINE.fullmatch(x[1:]) or _LINK_TRIM.fullmatch(x[1:]))
               for x in body if x[:1] in ("+", "-"))


def changed_pages(rc: RepoConfig, before: str, reported: list) -> list[str]:
    """這一筆寫進的頁:攝入回報的、而且 commit 真的改到、檔案還在的(回報是不可信的輸出)。
    一頁都對不上(沒交回報、路徑寫錯)就用 commit 改到的全部內容頁。

    加進最多行的排第一:手機照這個順序列,主要的那頁要在最上面;一樣多的照路徑順序。
    只補了相關連結的頁也列、放最後(使用者 2026-12-30,推翻 12-29 的「不列」:手機把主要那頁以外的收成一列了)。"""
    from .ingest import git
    stat_out = git(rc.repo_dir, "diff", "-z", "--no-renames", "--numstat", "--diff-filter=d", before, "HEAD")
    rows = [x.split("\t", 2) for x in stat_out.split("\0") if x.count("\t") >= 2]      # 加的行數、刪的行數、路徑
    rows.sort(key=lambda r: -int(r[0]) if r[0].isdigit() else 0)      # git 當成二進位的寫 `-`:算 0 行
    changed = [r for r in rows if is_page(_nfc(r[2]))]
    said = _said(reported)
    pages = [r for r in changed if _nfc(r[2]) in said] or changed
    # 二進位的看不出改了什麼,當成改了內容
    pages.sort(key=lambda r: r[0] != "-" and _only_links(rc, before, r[2]))
    return [_nfc(r[2]) for r in pages]


def wanted(cfg: Config, rc: RepoConfig) -> bool:
    from .ingest import _shared_remote
    return cfg.receipts and (not rc.managed or _shared_remote(cfg, rc))


def queue(cfg: Config, ledger: Ledger, sha: str, before: dict[str, str], reported: list) -> None:
    """攝入完成(驗證過)的那一筆排進待寫佇列;不是手機送來的不排。每個庫只記自己的頁。"""
    if not cfg.receipts or ledger.item_source(sha) not in PHONE_SOURCES:
        return
    from .ingest import IngestError
    path = cfg.state_dir / PENDING_FILE
    waiting, at = _load(path, []), _now()
    for rc in (r for r in cfg.repos if wanted(cfg, r)):
        try:
            pages = changed_pages(rc, before[rc.key], reported)
        except IngestError as e:                  # git 一時出錯:退回用回報裡真的存在的頁,不然這筆永遠沒有紀錄
            log.warning(L("%s:收件紀錄查不到 commit 改了哪些頁,改用攝入回報的:%s"), rc.repo_dir.name, e)
            pages = [p for p in dict.fromkeys(_said(reported)) if _exists(rc, p)]
        if pages:
            waiting.append({"repo": rc.key, "row": {"sha256": sha, "pages": pages, "at": at}})
    _save(path, waiting)


def _content(path: Path) -> str | None:
    """逐字稿除了「檔名」與「標題」兩行以外的全部內容;不是 .md、讀不到、沒內容回 None。"""
    if path.suffix.lower() != ".md":
        return None
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return None
    text = re.sub(r"^source_file:.*$", "", _nfc(text), count=1, flags=re.M)
    return re.sub(r"^#{1,2} .*$", "", text, count=1, flags=re.M).strip() or None


def queue_same(cfg: Config, ledger: Ledger, sha: str, raw: Path) -> int:
    """判為重複、沒有攝入的那一份:App 改了標題再送一次,手機記得的是後一份的 sha256,點不到筆記頁(2026-12-27 遇到)。
    內容跟有收件紀錄的某一份一模一樣(只差檔名與標題)就用自己的 sha256 記一行、頁照抄那一份的。回傳排了幾行。

    由程式比內容、不看攝入說的理由(不可信的輸出);找不到那一份、或它的頁都不在了就不記:寧可點不到,不可點到別場。"""
    if not cfg.receipts or ledger.item_source(sha) not in PHONE_SOURCES or (mine := _content(raw)) is None:
        return 0
    path = cfg.state_dir / PENDING_FILE
    waiting, new = _load(path, []), []
    for rc in (r for r in cfg.repos if wanted(cfg, r)):
        rows = read(rc.repo_dir)[0] + [w["row"] for w in waiting if w["repo"] == rc.key]
        if any(r["sha256"] == sha for r in rows):
            continue
        last = {r["sha256"]: r.get("pages") for r in rows}      # 同一份取最後一行,跟手機的讀法一樣
        for other, pages in last.items():
            first = ledger.raw_lookup(other) if re.fullmatch(r"[0-9a-f]{64}", other) else None
            if not first or not isinstance(pages, list) or _content(Path(first)) != mine:
                continue
            if there := [p for p in pages if _exists(rc, p)]:
                new.append({"repo": rc.key, "row": {"sha256": sha, "pages": there, "at": _now()}})
                break
    if new:
        _save(path, waiting + new)
    return len(new)


def _undo(rc: RepoConfig) -> None:
    """只把這個檔還原成 HEAD 的樣子,別人的修改不碰。"""
    from .ingest import git
    git(rc.repo_dir, "reset", "-q", "--", FILE)
    if git(rc.repo_dir, "ls-tree", "--name-only", "HEAD", "--", FILE):
        git(rc.repo_dir, "checkout", "-q", "HEAD", "--", FILE)
    else:
        (rc.repo_dir / FILE).unlink(missing_ok=True)


def settle(cfg: Config, rc: RepoConfig) -> bool:
    """收拾寫到一半的(每輪攝入開頭、每次寫完都叫)。commit 進去了回 True。

    動手前記了 HEAD:HEAD 沒變就是還沒 commit,還原那個檔(佇列還在,之後再寫);HEAD 剛好多一個、而且只動到這個檔,
    就是寫成了,記成已驗證。其他情形(別人同時 commit 了)不認可,交給「沒驗證過的 commit」那條規則。
    不收拾的話:留下沒 commit 的檔每輪都不攝入;commit 了沒記已驗證會 STOP(2026-12-27 審查重現)。"""
    from .ingest import git, mark_verified
    path = cfg.state_dir / WRITING_FILE
    writing = _load(path, {})
    head = writing.get(rc.key)
    if head is None:
        return False
    repo = rc.repo_dir
    now, ok = git(repo, "rev-parse", "HEAD"), False
    if now == head:
        _undo(rc)                                 # 鎖檔還在就丟例外:記號留著,下一輪再收
    elif (git(repo, "rev-parse", "HEAD^@").split() == [head]
          and git(repo, "diff", "--name-only", head, "HEAD").splitlines() == [FILE]):
        mark_verified(cfg, rc)
        ok = True
    _save(path, {k: v for k, v in writing.items() if k != rc.key})
    return ok


def _commit(cfg: Config, rc: RepoConfig, lines: list[str], message: str) -> None:
    """在檔尾加行、commit、記成已驗證。庫不乾淨、或本機有沒驗證過的 commit 就不做(mark_verified 會連它一起認可)。"""
    from .ingest import IngestError, git, unverified_commits
    repo, f = rc.repo_dir, rc.repo_dir / FILE
    if git(repo, "status", "--porcelain") or unverified_commits(cfg, rc):
        raise IngestError(L("{repo} 不乾淨或有沒驗證過的 commit,收件紀錄下一輪再寫", repo=repo.name))
    read(repo)                                    # 不是一般檔案、太大的在這裡擋下
    old = f.read_bytes() if f.exists() else b""
    if old and not old.endswith(b"\n"):
        old += b"\n"
    path = cfg.state_dir / WRITING_FILE
    _save(path, {**_load(path, {}), rc.key: git(repo, "rev-parse", "HEAD")})
    err: Exception | None = None
    try:
        f.write_bytes(old + "".join(x + "\n" for x in lines).encode("utf-8"))
        git(repo, "add", "-f", "--", FILE)        # -f:庫的 .gitignore 是遠端來的,寫了這個檔名就永遠加不進去
        git(repo, "commit", "-q", "-m", message, "--", FILE)      # 只帶這個檔:別人剛好暫存的半成品不可跟著推上去
    except (IngestError, OSError, subprocess.SubprocessError) as e:
        err = e
    if not settle(cfg, rc):
        raise IngestError(L("{repo} 的收件紀錄沒有 commit 成:{e}", repo=repo.name, e=err or L("有人同時在 commit")))


def flush(cfg: Config, rc: RepoConfig) -> bool:
    """把這個庫排著的紀錄寫進去、commit(推送由呼叫的人做)。有 commit 回 True。"""
    path = cfg.state_dir / PENDING_FILE
    waiting = _load(path, [])
    mine = [w["row"] for w in waiting if w["repo"] == rc.key]
    if not mine or not wanted(cfg, rc):
        return False
    there = read(rc.repo_dir)[0]
    new = [r for r in mine if r not in there]     # 上次 commit 了、佇列還沒清就中斷:不重複寫
    if new:
        _commit(cfg, rc, [_dump(r) for r in new], L("收件紀錄:手機送來的 {n} 份寫進了哪些頁", n=len(new)))
    _save(path, [w for w in waiting if w["repo"] != rc.key])
    return bool(new)


# -- 以前的:只補一次 -----------------------------------------------------------------

def _wants_backfill(cfg: Config, rc: RepoConfig) -> bool:
    return not read(rc.repo_dir)[1] and rc.key not in _load(cfg.state_dir / CHECKED_FILE, [])


def old_rows(cfg: Config, rc: RepoConfig, ledger: Ledger) -> list[dict]:
    """以前手機送來、這個庫有頁寫到它的:從頁面內文的原件路徑反查(攝入回報存的頁名多半已經改過,2026-12-27 試算)。

    先比完整路徑;沒有才比檔名,而且那個檔名在原件樹裡只能有一份(`1.pdf` 這種會認錯)。"""
    texts = {_nfc(p.relative_to(rc.repo_dir).as_posix()):
             _nfc(p.read_text(encoding="utf-8", errors="replace")).replace("\\", "/")
             for p in sorted((rc.repo_dir / ROOT).rglob("*.md"))}
    texts = {k: v for k, v in texts.items() if is_page(k)}
    by_sha: dict[str, list[str]] = {}
    names: dict[str, set[str]] = {}
    for path, sha in ledger.raw_paths_under(rc.raw_root).items():
        rel = _nfc(Path(path).relative_to(rc.raw_root).as_posix())
        by_sha.setdefault(sha, []).append(rel)
        names.setdefault(rel.rsplit("/", 1)[-1], set()).add(sha)
    have = {r["sha256"] for r in read(rc.repo_dir)[0]}
    have |= {w["row"]["sha256"] for w in _load(cfg.state_dir / PENDING_FILE, []) if w["repo"] == rc.key}

    def citing(needles: list[str]) -> list[str]:
        # 前面不可接著字母數字:Raw_Sources/… 是 FRaw_Sources/… 的尾巴,2.pdf 是 12.pdf 的尾巴
        pats = [re.compile(r"(?<![\w-])" + re.escape(n)) for n in needles]
        return [k for k, t in texts.items() if any(p.search(t) for p in pats)]

    out = []
    for sha, at in ledger.finished_from(PHONE_SOURCES):
        rels = by_sha.get(sha, [])
        if sha in have or not rels:
            continue
        pages = citing([f"{_nfc(rc.raw_root.name)}/{r}" for r in rels])
        if not pages:
            pages = citing([n for r in rels if len(names[n := r.rsplit("/", 1)[-1]]) == 1])
        if pages:
            out.append({"sha256": sha, "pages": pages, "at": at})
    return out


def backfill(cfg: Config, rc: RepoConfig, ledger: Ledger) -> bool:
    """補以前的,一個庫只做一次;內容與記號同一個 commit,所以沒有補到一半的狀態。有 commit 回 True。
    沒有東西要補:只記在這台。帳本每台電腦各自的,新電腦是空的,先寫了記號的話有紀錄的那台就補不了。"""
    rows = old_rows(cfg, rc, ledger)
    if not rows:
        path = cfg.state_dir / CHECKED_FILE
        _save(path, sorted({*_load(path, []), rc.key}))
        return False
    _commit(cfg, rc, [*map(_dump, rows), _dump({"backfilled": _now()})],
            L("收件紀錄:補以前手機送來的 {n} 份(只做這一次)", n=len(rows)))
    log.info(L("收件紀錄:%s 補了以前的 %d 份"), rc.repo_dir.name, len(rows))
    return True


def catch_up(cfg: Config, ledger: Ledger, merged: list[str]) -> list[str]:
    """每輪攝入最後:寫上次沒寫成的、補以前的。平常兩樣都沒有,不連網。出錯只寫 log、下一輪再試;
    排了一天還寫不進去的回傳警示(文字每輪一樣,警示以全文去重)。"""
    from .ingest import IngestError, ensure_clean_and_current, push
    alerts: list[str] = []
    if not cfg.receipts:
        return alerts
    for rc in cfg.repos:
        try:
            if not wanted(cfg, rc):
                continue
            waiting = any(w["repo"] == rc.key for w in _load(cfg.state_dir / PENDING_FILE, []))
            if not waiting and not _wants_backfill(cfg, rc):
                continue
            ensure_clean_and_current(cfg, rc, merged)     # 別台補過的記號要先拿到
            wrote = flush(cfg, rc)
            if _wants_backfill(cfg, rc):
                ledger.refresh_raw_index((rc.raw_root,), cfg.raw_skip_dirs)
                wrote = backfill(cfg, rc, ledger) or wrote
            if wrote:
                push(cfg, rc, merged)
        except (IngestError, OSError, subprocess.SubprocessError) as e:
            log.warning(L("%s:收件紀錄這輪沒寫成,下一輪再試:%s"), rc.repo_dir.name, e)
            late = (datetime.now().astimezone() - ALERT_AFTER).isoformat(timespec="seconds")
            if any(w["repo"] == rc.key and w["row"]["at"] < late for w in _load(cfg.state_dir / PENDING_FILE, [])):
                alerts.append(L("{repo} 的收件紀錄 {file} 超過一天寫不進去,手機點不到這幾份的筆記頁;筆記本身沒事,原因在 feeder.log",
                                repo=rc.repo_dir.name, file=FILE))
    return alerts
