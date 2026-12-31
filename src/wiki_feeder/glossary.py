"""名詞對照表:知識庫裡的名詞校正 → 會議助手用的 `name-corrections.json`,放進 scribe2md 同步資料夾(spec §5.14;
裡面是手機 App 與電腦版共用的聲紋與這份對照表,使用者本人的叫 _聲紋同步)。

會議助手產生會議草稿前(電腦版;手機版 2026-12-30 起不用了,使用者拿掉),用它把語音辨識聽錯的人名、公司、術語換成正確寫法;
逐字稿 md 本身不動。對照表含真名:**只寫到同步資料夾**,絕不寫進收件匣、原件樹或知識庫(`unsafe_out`)。

兩種來源:
- 使用者本人的公事庫(`cfg.glossary_fwiki`):校正檔加上各場整理頁的「## 名詞與人名校正」一節。校正檔有
  `memory/name-corrections.md`(跟朋友版同一種表格)就只讀它;還沒有才讀舊的 `memory/asr-name-corrections.md`
  (「誤譯／誤譯」＝**正確**,`- <會議系列> MMDD …` 開頭的是那個系列的分組)。使用者 2026-12-30:「轉成新的格式，舊的以後就不要維護」。
  2026-10-24 從 scribe2md-ios 的 `scripts/name_corrections.py` 移過來(使用者:「這樣才不會忘記改」),結果與它逐條相同
- 朋友的庫:`memory/name-corrections.md`(攝入的 claude、使用者開的 Claude、雲端排程、手機 App 都會寫;兩邊同時改的
  由 ingest.merge_table 合併),一張表 `| 聽錯的寫法 | 正確寫法 | 分組 |`
  (使用者 2026-10-24 選:英文、簡中的朋友也能用);只看欄位位置,不看表頭的字

**通用裡兩個字的中文誤譯一律不收**(2026-10-19 實測:「基金」「政策」這類在別場是正常用語,每場都換會改壞),
分組裡的照收。每一輪攝入後看庫的 HEAD、校正檔與分組規則有沒有變(`_stamp`),沒變不解析;內容沒變不寫(不吵 iCloud)。

輸出可以有好幾份(`cfg.glossary_dir` 給手機的 iCloud 那份,`cfg.glossary_extra_dirs` 給電腦版 meeting-scribe 的
OneDrive 那份,2026-10-29):每一份各自過 `unsafe_out`、不存在就安靜略過,要寫的用同一份位元組(`write_all`)。
"""
from __future__ import annotations

import datetime
import json
import logging
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any

from .config import Config, paths_overlap
from .i18n import N_, L, variants

log = logging.getLogger(__name__)

FWIKI_MEMORY = "memory/asr-name-corrections.md"      # 公事庫的舊寫法:有 TABLE_FILE 就不讀
TABLE_FILE = "memory/name-corrections.md"   # 朋友的庫、公事庫的新寫法;ingest._managed_commit 另外收這一個檔
OUT_NAME = "name-corrections.json"          # 手機 App 的 NameCorrections.fileName
MAX_BYTES = 2_000_000                        # 校正檔是攝入的 claude 寫的(不可信):太大就不解析,留著舊的對照表
MAX_WRONGS = 20_000
STAMP_VERSION = 2                            # 解析規則改了就加一:換版後重產一次

UNSURE = re.compile(r"疑|判讀|待確認|（音|\(音|全名")
SEP = re.compile(r"[／/、]")
TABLE_SEP = re.compile(r"[／/、,，;；]")
# 「誤譯／誤譯」＝**正確**(memory 檔);＝ 與 ** 之間不能有別的字(「＝視語境指**…**」這種不是對照)
QUOTED = re.compile(r"「([^」]{1,40})」(?:「[^」]{1,40}」)*＝\*\*([^*]{1,30})\*\*")
# 頁面的「誤譯／誤譯＝**正確**」:誤譯那段到前一個「；」「。」「：」或行首為止
INLINE = re.compile(r"(?:^|[；;。：:\n])\s*([^；;。：:\n＝*]{1,60})＝\*\*([^*]{1,30})\*\*")
# memory 檔大多數條目是「- 大中華會議 0824 逐字稿(…)判讀:「…」＝**…**」:那場說的誤譯只在那個系列換
MEETING_LINE = re.compile(r"^- (?:\*\*)?([^「：:（(*\d]{2,24}?)\s?\d{4}")
CJK2 = re.compile(r"^[㐀-鿿]{2}$")
SEPARATOR_CELL = re.compile(r"^:?-+:?$")
_PIPE = re.compile(r"(?<!\\)\|")
_END_PIPE = re.compile(r"(?<!\\)\|\s*$")

Table = dict[str, set[str]]


class GlossaryError(Exception):
    pass


# 朋友知識庫的 CLAUDE.md 最後由程式補上的一節(使用者 2026-10-24:對照表是「平常告訴 AI 哪場會議哪裡不正確,
# 逐步累積下來的」,不是另外維護一個檔)。朋友自己開 Claude 桌面版說「這裡寫錯了」時讀的是 CLAUDE.md、不是攝入提示,
# 沒有這一節就只改頁面、不記進表,下一場照樣錯。固定文字、不交給 claude 寫;安裝時補(scripts/winsetup.py 的
# add_glossary_section,比照「版本紀錄」那一節)
# 標題就是「已經有這一節」的依據:2026-12-30 前三語的標題後面多一段括號(手機的會議草稿用),新標題都是舊標題的開頭、
# 認得出來;再改標題時要保持這樣,不然朋友重跑安裝會多補一節
RULE_HEADING = N_("## 名詞校正表")
RULE_BODY = N_("""語音辨識常把人名、公司、產品、術語聽成同音字。這個庫把確定的更正記在 `{file}`,
整理會議時照它寫正確寫法;會議助手有設同步資料夾的,wiki-feeder 也會轉一份給它產生會議草稿時用。

- **使用者指出哪場會議哪裡寫錯時**(例如「10/21 業務週會那頁的『王小明』應該是『王筱明』」):改正頁面,**同時把這條記進這個表**
  (新增一列,或補進既有那一列)。是語音辨識聽錯的才記;單純筆誤、內容本身的更正不記
- 攝入逐字稿前先讀這個表,頁面照它寫正確寫法;攝入時自己確定是聽錯的,也記進來
- 格式:第一行 `# 名詞校正`,接著一張表 `| 聽錯的寫法 | 正確寫法 | 分組 |`;一個正確寫法一列,聽錯的寫法有好幾種用「、」隔開
- 分組:只在某個會議系列會聽錯、換到別場會改壞的,填那個系列的名字(只用在名稱含這幾個字的會議);每場都適用就空白。
  **兩個字的中文詞只有填了分組,會議草稿才會自動換**
- 沒把握的不要記;正確寫法還不確定就在後面加 `?`(不會被套用)。使用者說換錯了才刪那一列
""")


def has_rule(text: str) -> bool:
    """三種語言的標題都算(換了語言不再補一次)。"""
    return any(h in text for h in variants(RULE_HEADING))


def rule_section(lang: str) -> str:
    return "\n" + L(RULE_HEADING, lang) + "\n\n" + L(RULE_BODY, lang, file=TABLE_FILE)


def clean_right(s: str) -> str:
    return s.strip().strip("「」")


def split_wrong(s: str, sep: re.Pattern = SEP) -> list[str]:
    out = []
    for w in sep.split(s):
        w = w.strip().strip("「」*`").strip()
        if len(w) >= 2:
            out.append(w)
    return out


def add(table: Table, wrongs: list[str], right: str, skipped: list[str]) -> None:
    right = clean_right(right)
    if not right or UNSURE.search(right):
        skipped.append(f"{'/'.join(wrongs)} → {right}(未確定)")
        return
    ws = [w for w in wrongs if w != right and not UNSURE.search(w)]
    if ws:
        table.setdefault(right, set()).update(ws)


def series(name: str) -> str:
    return re.sub(r"\s+", " ", name).strip()


def _drop_short(wrongs: list[str], right: str, skipped: list[str], why: str) -> list[str]:
    short = [w for w in wrongs if CJK2.match(w)]
    if short:
        skipped.append(f"{'/'.join(short)} → {right}({why})")
    return [w for w in wrongs if not CJK2.match(w)]


# -- 公事庫的寫法 ----------------------------------------------------------------------

def parse_memory(text: str, skipped: list[str]) -> tuple[Table, dict[str, Table]]:
    """→(通用, 各系列)。沒寫是哪一場的條目才算通用。"""
    common: Table = {}
    groups: dict[str, Table] = {}
    for line in text.splitlines():
        mm = MEETING_LINE.match(line)
        target = groups.setdefault(series(mm.group(1)), {}) if mm else common
        for m in QUOTED.finditer(line):
            # 同一個 match 前面可能還有幾個「…」:全部當誤譯
            head = m.group(0).split("＝")[0]
            wrongs = [w for q in re.findall(r"「([^」]+)」", head) for w in split_wrong(q)]
            if target is common:
                wrongs = _drop_short(wrongs, m.group(2), skipped, "通用不收兩字")
            add(target, wrongs, m.group(2), skipped)
    return common, {k: v for k, v in groups.items() if v}


def parse_page_section(text: str, skipped: list[str]) -> Table:
    table: Table = {}
    for line in text.splitlines():
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) >= 2 and "**" in cells[1] and not set(cells[0]) <= set("-: "):
                m = re.search(r"\*\*([^*]+)\*\*", cells[1])
                if m is None:   # 只有「****」之類、沒有內容的粗體:不是對照列
                    continue
                right = m.group(1)
                if UNSURE.search(cells[1].replace(f"**{right}**", "")) and "判讀" in cells[1]:
                    skipped.append(f"{cells[0]} → {cells[1]}(未確定)")
                    continue
                add(table, split_wrong(cells[0]), right, skipped)
            continue
        for m in INLINE.finditer(line):
            seg = re.sub(r"^\**[^*]*\**[：:]", "", m.group(1))   # 「**沿用既有對照**：」這類開頭
            add(table, split_wrong(seg), m.group(2), skipped)
    return table


def section(md: str, heading_re: str) -> str | None:
    m = re.search(rf"^## {heading_re}\s*$(.*?)(?=^## |\Z)", md, re.M | re.S)
    return m.group(1) if m else None


def apply_rules(rules: dict, common: Table, groups: dict[str, Table], skipped: list[str]) -> tuple[dict[str, Table], list[str]]:
    """merge:併成一組;toCommon:一次性的會議併進通用(兩個字的中文不收,同通用的規則);keep 與其他照原樣。
    回傳(整理後的分組, 規則沒提到的組名)"""
    merged_from = {g: k for k, gs in rules.get("merge", {}).items() for g in gs}
    to_common = set(rules.get("toCommon", []))
    # 併成的組名也算提到過:表格的分組可以直接寫它
    known = set(merged_from) | set(merged_from.values()) | to_common | set(rules.get("keep", []))
    out: dict[str, Table] = {}
    for name, table in groups.items():
        if name in to_common:
            for r, ws in table.items():
                add(common, _drop_short(list(ws), r, skipped, "併進通用、不收兩字"), r, skipped)
            continue
        target = out.setdefault(merged_from.get(name, name), {})
        for r, ws in table.items():
            target.setdefault(r, set()).update(ws)
    return out, sorted(n for n in groups if n not in known)


def _read(p: Path) -> str:
    if p.stat().st_size > MAX_BYTES:
        raise GlossaryError(L("{path} 超過 {n} bytes,不解析", path=p, n=MAX_BYTES))
    return p.read_text(encoding="utf-8-sig")


def fwiki_source(repo: Path) -> Path:
    """公事庫的校正檔:有新的表格就只讀它。兩份都讀的話,在新表改掉、刪掉的更正會從停止維護的舊檔跑回來。"""
    table = repo / TABLE_FILE
    return table if table.is_file() else repo / FWIKI_MEMORY


def parse_fwiki(repo: Path, skipped: list[str], before: str | None = None) -> tuple[Table, dict[str, Table]]:
    source = fwiki_source(repo)
    common, groups = (parse_table if source.name == Path(TABLE_FILE).name else parse_memory)(_read(source), skipped)
    for p in sorted((repo / "Wiki_Pages").rglob("*.md")):
        d = re.search(r"(\d{4}-\d{2}-\d{2})$", p.stem)
        if before and d and d.group(1) >= before:
            continue
        sec = section(_read(p), r"名詞(?:與人名)?校正")
        if sec is None:
            continue
        name = series(re.sub(r"[-_ ]?\d{4}-?\d{2}-?\d{2}$", "", p.stem))
        g = groups.setdefault(name, {})
        for r, ws in parse_page_section(sec, skipped).items():
            g.setdefault(r, set()).update(ws)
    return common, groups


# -- 朋友的表格 ------------------------------------------------------------------------

def _cells(line: str) -> list[str]:
    r"""一列的各欄。`\|` 是內容裡的直線、不是分隔:合併會把這一列寫回去,切錯就改壞了。"""
    return [c.strip() for c in _PIPE.split(line.strip().removeprefix("|"))][:None if not _END_PIPE.search(line) else -1]


def _is_separator(line: str) -> bool:
    s = line.strip()
    return s.startswith("|") and all(SEPARATOR_CELL.match(c) for c in _cells(s))


def _table_rows(text: str) -> list[tuple[int, list[str]]]:
    """表格的資料列 [(第幾行, 各欄)]:表頭(下一行是分隔列的那一行)與分隔列不算。"""
    lines = text.splitlines()
    out = []
    for i, line in enumerate(lines):
        if not line.strip().startswith("|") or _is_separator(line):
            continue
        if i + 1 < len(lines) and _is_separator(lines[i + 1]):
            continue
        cells = _cells(line)
        if len(cells) >= 2:
            out.append((i, cells))
    return out


Fix = tuple[str, str, str]     # (聽錯的一種寫法, 分組, 正確寫法)


def table_fixes(text: str) -> set[Fix]:
    """表裡的每一條更正,什麼都不濾(還沒確定的、兩個字的也算):合併之後拿來核對有沒有多、有沒有少。"""
    return {(w.strip(), series(c[2]) if len(c) >= 3 else "", c[1])
            for _, c in _table_rows(text) for w in TABLE_SEP.split(c[0]) if w.strip()}


def join_new_tables(upstream: str, mine: str) -> str | None:
    """兩邊各自新建了校正表(沒有共同的舊版):留遠端那份,這邊的資料列接在它最後一列後面。逐行合併會出錯:分隔列的
    寫法、表頭的語言不同時,接在後面的那一行會被當成表頭或一條更正。這邊有表格以外的文字、遠端沒有表格 → None。"""
    ups, own = upstream.splitlines(), mine.splitlines()
    rows = {i for i, _ in _table_rows(mine)}
    extra = [x for i, x in enumerate(own) if x.strip() and not x.startswith("# ") and not x.strip().startswith("|")]
    last = max((i for i, x in enumerate(ups) if x.strip().startswith("|")), default=-1)
    if any(x not in ups for x in extra) or last < 0:
        return None
    add_rows = [own[i] for i in sorted(rows) if own[i] not in ups]
    return "\n".join(ups[:last + 1] + add_rows + ups[last + 1:]) + "\n"


Key = tuple[str, str]           # (聽錯的一種寫法, 分組)


def _rights(fixes: set[Fix]) -> dict[Key, set[str]]:
    out: dict[Key, set[str]] = {}
    for wrong, group, right in fixes:
        out.setdefault((wrong, group), set()).add(right)
    return out


def _sure(right: str) -> bool:
    return bool(right) and "?" not in right and "？" not in right


def _shown(text: str) -> str:
    """表裡的字會印進信裡,而遠端的表不可信:拿掉控制字元、反引號與網址的樣子並截短。"""
    return "".join(c if c.isprintable() and c != "`" else "?" for c in text.replace("://", "?"))[:40]


def _added(base: set[Fix], side: str, other: dict[Key, set[str]]) -> set[Fix]:
    """這一邊(side:整張表)比舊版多的更正。補在既有那一列裡的字,另一邊把同一列原有的字都改成同一個新的正確寫法時,
    跟著用新的;要看是不是同一列:只比正確寫法的話,別列剛好寫一樣的也會被改掉(2026-12-30 審查)。"""
    out: set[Fix] = set()
    for _, cells in _table_rows(side):
        words, group, right = _words(cells), _group(cells), cells[1]
        moved = {frozenset(other.get((w, group), {right})) for w in words if (w, group, right) in base}
        new = next(iter(moved)) if len(moved) == 1 else frozenset({right})
        for w in words:
            if (w, group, right) not in base:
                out.add((w, group, next(iter(new)) if len(new) == 1 and (w, group) not in other else right))
    return out


def _wanted(base: str, upstream: str, mine: str) -> tuple[set[Fix], list[str]]:
    """三份的表 → (合完該有的更正, 替使用者選了什麼)。各加各的都留、任一邊刪的不留。同一個聽錯的寫法兩邊答案不同
    → 留這台電腦的(GitHub 上那個寫法還在歷史裡、找得回來;這邊的 commit 重放之後就沒有了),
    只有這台的還沒確定(空白、帶問號)才留另一邊。"""
    b, u, m = (table_fixes(t) for t in (base, upstream, mine))
    up, my, old = _rights(u), _rights(m), _rights(b)
    my_new = _added(b, mine, up)
    want = (b & u & m) | _added(b, upstream, my) | my_new
    said: list[str] = []
    for (wrong, group), rights in sorted(_rights(want).items()):
        key = (wrong, group)
        name = f"{_shown(wrong)}({_shown(group)})" if group else _shown(wrong)
        if len(rights) > 1 and len(up.get(key, ())) < 2 and len(my.get(key, ())) < 2:     # 一邊自己就有兩種的不管
            keep = max(sorted(rights), key=lambda r: (_sure(r), (wrong, group, r) in my_new))
            want -= {(wrong, group, r) for r in rights - {keep}}
            said.append(L("「{wrong}」兩邊的正確寫法不同:留「{keep}」,沒用「{drop}」", wrong=name, keep=_shown(keep),
                          drop=L("、").join(_shown(r) for r in sorted(rights - {keep}))))
        elif key in old and rights != old[key] and (key not in up or key not in my):
            said.append(L("「{wrong}」一邊刪掉、另一邊改成「{keep}」:留著改過的", wrong=name,
                          keep=L("、").join(_shown(r) for r in sorted(rights))))
    return want, said


def settle(base: str, upstream: str, mine: str) -> tuple[str, list[str]] | None:
    """逐行合併接不住時(兩邊改到同一列、答案不同、各自新建又寫了別的字)照更正的內容合,不停下來等人(使用者 2026-12-30
    「不希望停下來,可以自動處理,結果email给我」)。以遠端那份為底,只動有差別的列,這邊表格外新寫的字接在最後。
    回傳(合好的, 替使用者選了什麼);合出來的更正跟該有的對不上 → None。遠端的表可以很大,這裡不可有平方的成本。"""
    base, upstream, mine = (t.removeprefix("\ufeff") for t in (base, upstream, mine))
    want, said = _wanted(base, upstream, mine)
    ups, own = upstream.splitlines(), mine.splitlines()
    left, out = set(want), []           # out:一行一個 (各欄, 原文);不是資料列的各欄是空的
    rows = dict(_table_rows(upstream))
    for i, line in enumerate(ups):
        cells = rows.get(i, [])
        words = _words(cells)
        keep = [w for w in words if (w, _group(cells), cells[1]) in want]
        if words and not keep:
            continue
        left -= {(w, _group(cells), cells[1]) for w in keep}
        out.append((cells, line) if keep == words else _row(keep, cells))
    mine_rows = _table_rows(mine)
    order: dict[str, int] = {}
    for _, c in [*mine_rows, *rows.items()]:
        for w in _words(c):
            order.setdefault(w, len(order))
    more: dict[Key, list[str]] = {}                       # 要補的,照(分組, 正確寫法)一次補完
    for wrong, group, right in sorted(left, key=lambda f: (order[f[0]], f)):
        more.setdefault((group, right), []).append(wrong)
    for n, (cells, _) in enumerate(out):
        if _words(cells) and (add_words := more.pop((_group(cells), cells[1]), None)):
            out[n] = _row([*_words(cells), *add_words], cells)
    full = {(_group(c), c[1]): c for _, c in reversed(mine_rows)}
    new = [_row(ws, full.get((group, right)) or ["", right, group]) for (group, right), ws in more.items()]
    seen = {*base.splitlines(), *ups}
    new += [(c, own[i]) for i, c in mine_rows if not _words(c) and any(c) and own[i] not in seen]   # 只填了一半的列也不丟
    seps = [i for i, x in enumerate(own) if _is_separator(x)]
    if new:
        last = max((i for i, (_, x) in enumerate(out) if x.strip().startswith("|")), default=-1)
        if last < 0:                                      # 遠端那份沒有表格:先放表頭(照這邊的)
            head = own[seps[0] - 1:seps[0] + 1] if seps and seps[0] else ["| 聽錯的寫法 | 正確寫法 | 分組 |", "| --- | --- | --- |"]
            out += [([], x) for x in ("", *head)]
            last = len(out) - 1
        out[last + 1:last + 1] = new
    known = {i for i, _ in mine_rows} | {i for s in seps for i in (s - 1, s)}
    extra = [x for i, x in enumerate(own) if x.strip() and x not in seen and i not in known and not (i == 0 and x.startswith("# "))]
    lines = [line for _, line in out] + (["", *extra] if extra else [])
    text = "\n".join(lines) + "\n"
    return (text, said) if table_fixes(text) == want else None


def _words(cells: list[str]) -> list[str]:
    return [w.strip() for w in TABLE_SEP.split(cells[0]) if w.strip()] if cells else []


def _group(cells: list[str]) -> str:
    return series(cells[2]) if len(cells) >= 3 else ""


def _row(words: list[str], cells: list[str]) -> tuple[list[str], str]:
    new = ["、".join(words), *cells[1:]]
    return new, "| " + " | ".join(new) + " |"


def parse_table(text: str, skipped: list[str]) -> tuple[Table, dict[str, Table]]:
    """`| 聽錯的寫法 | 正確寫法 | 分組 |`:表頭(下一行是分隔列的那一行)與分隔列跳過,表頭寫什麼語言都可以。
    聽錯的寫法可以有好幾個(、／,; 隔開);分組空白 = 通用;正確寫法帶問號的不收(還沒確定)。"""
    common: Table = {}
    groups: dict[str, Table] = {}
    for _, cells in _table_rows(text):
        cells = [c.replace("\\|", "|") for c in cells]
        right = cells[1].strip("*` ").strip()
        group = series(cells[2].strip("*` ")) if len(cells) >= 3 else ""
        wrongs = split_wrong(cells[0], TABLE_SEP)
        if not right or len(right) > 40 or len(group) > 40 or "?" in right or "？" in right:
            skipped.append(f"{cells[0]} → {cells[1]}(未確定)")
            continue
        if not group:
            wrongs = _drop_short(wrongs, right, skipped, "通用不收兩字")
        ws = [w for w in wrongs if w != right and len(w) <= 40]
        if ws:
            (groups.setdefault(group, {}) if group else common).setdefault(right, set()).update(ws)
    return common, {k: v for k, v in groups.items() if v}


# -- 產生與寫出 ------------------------------------------------------------------------

def to_entries(table: Table) -> list[dict]:
    return [{"wrong": sorted(ws), "right": r} for r, ws in sorted(table.items())]


def build(repo: Path, fwiki: bool, rules: Path | None = None,
          before: str | None = None) -> tuple[dict, list[str], list[str]]:
    """→(對照表, 略過的條目, 規則沒列到的分組)。規則只用在公事庫(分組是會議系列名;朋友的表格自己寫好了分組)。"""
    skipped: list[str] = []
    if fwiki:
        common, groups = parse_fwiki(repo, skipped, before)
    else:
        common, groups = parse_table(_read(repo / TABLE_FILE), skipped)
    unruled: list[str] = []
    if fwiki and rules is not None and rules.exists():
        groups, unruled = apply_rules(json.loads(rules.read_text(encoding="utf-8")), common, groups, skipped)
    doc: dict[str, Any] = {"common": to_entries(common), "groups": {k: to_entries(v) for k, v in sorted(groups.items()) if v}}
    n = sum(len(e["wrong"]) for es in (doc["common"], *doc["groups"].values()) for e in es)
    if n > MAX_WRONGS:
        raise GlossaryError(L("名詞對照表有 {n} 個誤譯,超過上限 {max},不寫", n=n, max=MAX_WRONGS))
    return doc, skipped, unruled


def render(doc: dict) -> str:
    return json.dumps(doc, ensure_ascii=False, indent=1, sort_keys=True)


def write_all(out_dirs: list[Path], doc: dict) -> list[Path]:
    """每個資料夾各自:內容(不算 generatedAt)沒變就不寫。要寫的全部用同一份位元組——已經是最新的那份有就照抄它
    (第一次多一份輸出時 iCloud 那份不重寫,OneDrive 那份照抄它),一份都沒有才產生一次;幾份之間逐位元相同。
    回傳寫了哪些檔。"""
    want = json.loads(render(doc))
    current: bytes | None = None
    todo: list[Path] = []
    for out_dir in out_dirs:
        out = out_dir / OUT_NAME
        try:
            raw = out.read_bytes()
            old = json.loads(raw.decode("utf-8"))
            old.pop("generatedAt", None)
        except (OSError, ValueError, AttributeError):
            old = None
        if old == want:
            current = current or raw
        else:
            todo.append(out)
    if not todo:
        return []
    if current is None:
        stamped = dict(doc, generatedAt=datetime.datetime.now().astimezone().isoformat(timespec="seconds"))
        current = render(stamped).encode("utf-8")
    for out in todo:
        tmp = out.with_name("." + out.name)   # 「.」開頭:iCloud／OneDrive 不同步寫到一半的檔
        tmp.write_bytes(current)
        os.replace(tmp, out)
    return todo


def write(out_dir: Path, doc: dict) -> bool:
    """一份:內容(不算 generatedAt)沒變就不寫。回傳有沒有寫。"""
    return bool(write_all([out_dir], doc))


def counts(doc: dict) -> str:
    n_common = sum(len(e["wrong"]) for e in doc["common"])
    n_groups = {k: sum(len(e["wrong"]) for e in v) for k, v in doc["groups"].items()}
    return L("通用 {n} 個誤譯、分組 {groups}", n=n_common,
             groups=L("、").join(f"{k} {v}" for k, v in n_groups.items()) or L("(沒有)"))


def unsafe_out(cfg: Config, out: Path) -> Path | None:
    """輸出資料夾在收件匣、原件樹、知識庫裡(或包著它們)就回傳撞到的那一個:對照表含真名,
    放進收件匣會被收走、攝入(scribe2md-ios 的安裝腳本原本就擋 _WikiBox)。"""
    guarded = [cfg.icloud_inbox, cfg.onedrive_inbox, cfg.gdrive_inbox, cfg.pending_dir, *cfg.raw_roots,
               *(rc.repo_dir for rc in cfg.repos), *(rc.raw_root for rc in cfg.repos)]
    for p in (p for p in guarded if p is not None):
        if paths_overlap(out, p):
            return p
    return None


# -- 每一輪 ----------------------------------------------------------------------------

def _source(cfg: Config) -> Path:
    repo = cfg.repo(cfg.target_repo).repo_dir
    return fwiki_source(repo) if cfg.glossary_fwiki else repo / TABLE_FILE


def _stat(p: Path | None) -> list:
    try:
        st = p.stat() if p is not None else None
    except OSError:
        st = None
    return [st.st_mtime_ns, st.st_size] if st else []


def _stamp(cfg: Config) -> list:
    repo = cfg.repo(cfg.target_repo).repo_dir
    r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True)
    head = r.stdout.strip() if r.returncode == 0 else ""
    # 每一份輸出:資料夾在不在、檔在不在——OneDrive 那份被刪了、或第一次上線還沒有,下一輪才會補寫
    return [STAMP_VERSION, head, _stat(_source(cfg)), _stat(cfg.glossary_rules),
            [[d.is_dir(), (d / OUT_NAME).exists()] for d in _all_dirs(cfg)]]


def _state(cfg: Config) -> dict:
    try:
        return json.loads(cfg.glossary_state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(cfg: Config, state: dict) -> None:
    cfg.glossary_state_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = cfg.glossary_state_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, cfg.glossary_state_path)


# -- 合併校正表時替使用者選了什麼(settle):先落地,信寄到了才清 --------------------------------
# 只放記憶體的話,rebase 做到一半被砍、或那封信寄失敗,就沒有人知道選了哪個(2026-12-30 審查)

MAX_CHOICES = 10                # 一次最多列幾項(遠端塞一萬列進來,信不可被淹沒)
CHOICE_RETRY = 3600             # 信寄不出去時隔多久再試(秒);有別的信要寄就跟著附


def choices(cfg: Config) -> list[str]:
    return list(_state(cfg).get("choices", []))


def note_choices(cfg: Config, where: str, said: list[str]) -> list[str]:
    """記下來;回傳這次新記的幾條(合併最後沒做成時拿來 drop_choices)。"""
    state = _state(cfg)
    had = state.get("choices", [])
    lines = [f"{where}:{x}" for x in said[:MAX_CHOICES]]
    if len(said) > MAX_CHOICES:
        lines.append(L("{where}:⋯(共 {n} 項)", where=where, n=len(said)))
    new = [x for x in dict.fromkeys(lines) if x not in had]
    if new:
        state.update(choices=had + new, choices_tried=0)
        _save(cfg, state)
    return new


def drop_choices(cfg: Config, gone: list[str]) -> None:
    if gone:
        state = _state(cfg)
        state["choices"] = [x for x in state.get("choices", []) if x not in gone]
        _save(cfg, state)


def choices_due(cfg: Config) -> bool:
    state = _state(cfg)
    return bool(state.get("choices")) and not 0 <= time.time() - state.get("choices_tried", 0) < CHOICE_RETRY


def choices_failed(cfg: Config) -> None:
    _save(cfg, _state(cfg) | {"choices_tried": time.time()})


def _all_dirs(cfg: Config) -> list[Path]:
    return [d for d in (cfg.glossary_dir, *cfg.glossary_extra_dirs) if d is not None]


def targets(cfg: Config) -> tuple[list[Path], list[str]]:
    """這一輪可以寫的輸出資料夾,與警示。每一份各自判斷:跟收件匣、原件樹、知識庫重疊 → 那一份不寫、回警示;
    資料夾不存在(朋友沒做安裝說明第 7 節、沒裝 OneDrive)→ 安靜略過。一份沒寫成不影響別份。"""
    outs: list[Path] = []
    alerts: list[str] = []
    for out in _all_dirs(cfg):
        if (hit := unsafe_out(cfg, out)) is not None:
            alerts.append(L("名詞對照表不寫:輸出資料夾 {out} 跟 {hit} 重疊(對照表含真名,會被收件或攝入);"
                            "聲紋同步資料夾要另外建在雲碟最上層", out=out, hit=hit))
            continue
        if out.is_dir():
            outs.append(out)
    return outs, alerts


def refresh(cfg: Config) -> list[str]:
    """攝入那一輪結束時呼叫(STOP 中不叫:沒驗證過的內容不送到手機)。回傳警示。
    沒有任何同步資料夾、還沒有校正檔就什麼都不做。"""
    outs, alerts = targets(cfg)
    if not outs or not _source(cfg).is_file():
        return alerts
    state = _state(cfg)
    stamp = _stamp(cfg)
    if state.get("stamp") == stamp:
        return alerts
    try:
        doc, skipped, unruled = build(cfg.repo(cfg.target_repo).repo_dir, cfg.glossary_fwiki, cfg.glossary_rules)
        for written in write_all(outs, doc):
            log.info(L("名詞對照表已更新(%s):%s、略過 %d 條未確定"), written, counts(doc), len(skipped))
    except (OSError, ValueError, GlossaryError) as e:
        # 留著舊的對照表;記下這次的戳記,同一份內容不每分鐘重試、洗 log
        log.warning(L("名詞對照表沒更新:%s"), e)
        unruled = state.get("unruled", [])
    state.update(stamp=_stamp(cfg), unruled=unruled)
    _save(cfg, state)
    return alerts


def new_groups(cfg: Config) -> list[str]:
    """分組規則沒列到、還沒在摘要信提過的分組(使用者 2026-10-24 選:列進當日摘要信、同一組只提一次、不算警示)。
    只有設了分組規則才有(朋友的表格自己寫分組,沒有規則可列)。"""
    if cfg.glossary_rules is None:
        return []
    state = _state(cfg)
    told = set(state.get("notified", []))
    return [g for g in state.get("unruled", []) if g not in told]


def mark_notified(cfg: Config, groups: list[str]) -> None:
    state = _state(cfg)
    state["notified"] = sorted(set(state.get("notified", [])) | set(groups))
    _save(cfg, state)


def summary_lines(cfg: Config, groups: list[str]) -> list[str]:
    return [L("### 名詞對照表"),
            L("- 分組規則沒列到的新分組(先照原樣自成一組,手機照常能用):{groups}。要合併、獨立或併進通用,"
              "跟 Claude 說,改 `{rules}`", groups=L("、").join(groups), rules=cfg.glossary_rules)]
