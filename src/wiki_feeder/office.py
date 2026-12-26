"""Office 原件的只讀傾印:給攝入時的 claude 核對 doc2md 轉不出來的東西。

doc2md 轉出的 md 會繁化人名(「遊定森」其實是「游定森」這類要回原件核對),
也看不到儲存格的底色、字色與公式。這台 Mac 沒有裝 Office,改用 openpyxl／python-docx／
python-pptx 直接讀檔——只讀、不寫回,攝入時的白名單只開放這一個指令(不開放任意 python)。
舊版 .doc／.xls／.ppt 先用 LibreOffice 在暫存資料夾轉成新格式再傾印(沒裝就說要裝,不退回別的方式)。
"""
from __future__ import annotations

import os
import subprocess
import tempfile
from decimal import Decimal
from pathlib import Path

from .i18n import L
from .osplat import WINDOWS, group_kwargs, kill_group


class OfficeDumpError(Exception):
    pass


def _color(c) -> str | None:
    """openpyxl 的顏色物件 → 可讀字串;預設色(黑字、系統預設索引色)回 None。

    ⚠️ 三種都要認:只認 RGB 會漏掉佈景主題色與索引色——實測一份名單 RGB 只抓到 1 格,
    其餘標註全是佈景主題色。
    """
    if c is None:
        return None
    kind = getattr(c, "type", None)
    if kind == "rgb" and isinstance(c.rgb, str):
        rgb = c.rgb[-6:].upper()
        return None if rgb == "000000" or c.rgb.upper() == "00000000" else f"#{rgb}"
    if kind == "theme" and isinstance(c.theme, int):
        tint = L("、明暗 {tint}", tint=f"{c.tint:+.2f}") if getattr(c, "tint", 0) else ""
        return None if c.theme == 1 and not tint else L("佈景主題色 {n}{tint}", n=c.theme, tint=tint)
    if kind == "indexed" and isinstance(c.indexed, int):
        return None if c.indexed in (8, 64) else L("索引色 {n}", n=c.indexed)   # 8 黑、64 系統預設
    return None


def _mark(text: str, fmt: tuple[str, ...]) -> str:
    """有格式的一段字 → ⟦刪除線、字色 #FF0000:文字⟧;沒有格式、或只有空白就原樣。"""
    return f"⟦{L('、').join(fmt)}:{text}⟧" if fmt and text.strip() else text


def _plain_rgb(rgb: str) -> bool:
    """不算標註的字色:白(深底表頭、簡報的反白字)、黑與接近黑的(簡報範本的內文色,例如 1E2430:
    一份簡報 872 段全是這種,輸出多六成,真的標註反而找不到)。"""
    try:
        return rgb == "FFFFFF" or max(bytes.fromhex(rgb)) <= 0x40
    except ValueError:
        return True


def _rich_text(value: object) -> str | None:
    """儲存格裡只有幾個字有刪除線、底線、字色時,標出是哪幾個字;沒有分段格式回 None。
    cell.font 只有整格的格式,看不到這些(2026-12-23 盤點表 xlsx 只能寫「未驗」)。"""
    from openpyxl.cell.rich_text import CellRichText, TextBlock
    if not isinstance(value, CellRichText):
        return None
    out, any_fmt = [], False
    for part in value:
        if isinstance(part, TextBlock):
            f = part.font
            color = _color(f.color)
            fmt = tuple(x for x in (L("刪除線") if f.strike else "", L("底線") if f.u and f.u != "none" else "",
                                    L("字色 {color}", color=color) if color else "") if x)
            any_fmt = any_fmt or bool(fmt)
            out.append(_mark(part.text, fmt))
        else:
            out.append(str(part))
    return "".join(out) if any_fmt else None


def dump_xlsx(path: Path) -> list[str]:
    import warnings

    import openpyxl

    warnings.filterwarnings("ignore", module="openpyxl")  # 「Data Validation extension」之類的提示不影響讀值

    values = openpyxl.load_workbook(path, data_only=True)    # 公式算出來的值
    formulas = openpyxl.load_workbook(path, data_only=False, rich_text=True)  # 公式本身、分段格式
    out = []
    for ws in values.worksheets:
        fws = formulas[ws.title]
        out.append(L("## 工作表:{title}({rows} 列 × {cols} 欄)", title=ws.title, rows=ws.max_row,
                      cols=ws.max_column))
        blank_styled = []
        for row in ws.iter_rows():
            for cell in row:
                f = fws[cell.coordinate].value
                fill = _color(cell.fill.fgColor) if cell.fill and cell.fill.fill_type == "solid" else None
                font = _color(cell.font.color) if cell.font else None
                if cell.value is None and not (isinstance(f, str) and f.startswith("=")):
                    if fill or font:
                        blank_styled.append(cell.coordinate)
                    continue
                parts = [f"{cell.coordinate}: {cell.value!r}"]
                if isinstance(f, str) and f.startswith("="):
                    parts.append(L("公式 {formula}", formula=f))
                if fill:
                    parts.append(L("底色 {color}", color=fill))
                if font:
                    parts.append(L("字色 {color}", color=font))
                if cell.font and cell.font.strike:
                    parts.append(L("刪除線"))
                if cell.font and cell.font.u and cell.font.u != "none":
                    parts.append(L("底線"))
                if rich := _rich_text(f):
                    parts.append(L("分段格式 {text}", text=repr(rich)))
                if cell.comment:
                    parts.append(L("註解 {text}", text=repr(cell.comment.text.strip())))
                out.append("  " + "|".join(parts))
        if blank_styled:
            # 範本預先設好格式、還沒填內容的列:不是標註(doc2md 會把它們也算進「以顏色標註的儲存格」)
            out.append(L("  (另有 {n} 個空白儲存格只有預設格式、沒有內容:{cells}{more})", n=len(blank_styled),
                         cells=L("、").join(blank_styled[:6]), more=' …' if len(blank_styled) > 6 else ''))
    return out


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
# 追蹤修訂:插入的字在 w:ins／w:moveTo 底下的 w:r,刪掉的在 w:del／w:moveFrom 底下、字放 w:delText。
# python-docx 的 Paragraph.text 只取直屬的 w:r 與 w:hyperlink——插入的字整段看不到、整段都是插入的段落直接消失
# (2026-12-09 修訂稿附件一、三各有 122、249 處插入,攝入只能照頁面舊稿比對;§4.8)
_INS = {_W + "ins", _W + "moveTo"}
_DEL = {_W + "del", _W + "moveFrom"}


def _run_state(r, p) -> str:
    """這個 w:r 是插入(+)、刪除(-)還是原文(空字串):往上找到所屬段落為止。"""
    e = r.getparent()
    while e is not None and e is not p:
        if e.tag in _INS:
            return "+"
        if e.tag in _DEL:
            return "-"
        e = e.getparent()
    return ""


def _run_format(r) -> tuple[str, ...]:
    """這個 w:r 直接設的刪除線、底線、字色、螢光標記(樣式帶來的不算:標題的藍色不是標註)。
    法規修正對照、白名單常用刪除線＋紅字標改了哪裡,p.text 看不到(2026-12-24 證券版附錄四,91 段刪除線)。"""
    pr = r.find(_W + "rPr")
    if pr is None:
        return ()

    def val(tag: str) -> str | None:   # 沒有這個元素 → None;`<w:strike/>` 沒寫 val 就是開
        e = pr.find(_W + tag)
        return None if e is None else e.get(_W + "val", "on")

    off = (None, "0", "false", "off", "none")
    out = []
    if val("strike") not in off or val("dstrike") not in off:
        out.append(L("刪除線"))
    if val("u") not in off:
        out.append(L("底線"))
    color = (val("color") or "auto").upper()
    if color not in ("AUTO", "ON") and not _plain_rgb(color):
        out.append(L("字色 {color}", color=f"#{color}"))
    mark = val("highlight")
    if mark is not None and mark not in off:
        out.append(L("螢光 {color}", color=mark))
    return tuple(out)


def _revised_text(p) -> tuple[str, bool]:
    """段落文字含追蹤修訂:插入的標成 {+…+}、刪掉的標成 [-…-];有格式的字標成 ⟦刪除線:…⟧。回傳 (文字, 有沒有修訂)。
    沒有修訂也沒有格式時與 python-docx 的 p.text 相同。文字方塊裡的段落(w:txbxContent)另算,不併進這一段。"""
    pieces: list[tuple[str, list[tuple[tuple[str, ...], str]]]] = []   # (修訂狀態, [(格式, 文字)…])
    for r in p.iter(_W + "r"):
        owner = r.getparent()
        while owner is not None and owner.tag != _W + "p":
            owner = owner.getparent()
        if owner is not p:
            continue
        state = _run_state(r, p)
        text = r.text + ("".join(t.text or "" for t in r.iter(_W + "delText")) if state == "-" else "")
        if not text:
            continue
        fmt = _run_format(r)
        if not pieces or pieces[-1][0] != state:
            pieces.append((state, []))
        segs = pieces[-1][1]
        if segs and segs[-1][0] == fmt:   # Word 常把同一句拆成好幾個 run:同格式的接起來
            segs[-1] = (fmt, segs[-1][1] + text)
        else:
            segs.append((fmt, text))
    wrap = {"": "{}", "+": "{{+{}+}}", "-": "[-{}-]"}
    return ("".join(wrap[s].format("".join(_mark(t, f) for f, t in segs)) for s, segs in pieces),
            any(s for s, _ in pieces))


def _format_note(out: list[str]) -> list[str]:
    """有標格式就在最前面說明讀法;沒有就不加。"""
    if any("⟦" in line for line in out):
        out.insert(0, L("(⟦刪除線、字色 #FF0000:文字⟧ 是原件那幾個字的格式,不是原文的一部分;有刪除線的字多半是要刪掉的內容)"))
    return out


def dump_docx(path: Path) -> list[str]:
    import docx

    d = docx.Document(str(path))
    out = [L("## 段落")]
    revised = False
    for i, p in enumerate(d.paragraphs, 1):
        text, rev = _revised_text(p._p)
        revised |= rev
        if text.strip():
            out.append(f"  {i}[{p.style.name if p.style else ''}]: {text}")
    for t, table in enumerate(d.tables, 1):
        out.append(L("## 表格 {n}", n=t))
        for r, row in enumerate(table.rows, 1):
            cells = []
            for c in row.cells:
                texts = [_revised_text(cp._p) for cp in c.paragraphs]
                revised |= any(rev for _, rev in texts)
                cells.append("\n".join(x for x, _ in texts).strip())
            out.append(f"  {r}: " + " | ".join(cells))
    if revised:
        out.insert(0, L("(這份有追蹤修訂:{+…+} 是插入的字、[-…-] 是刪掉的字;接受全部修訂後的定稿＝保留 {+…+} 裡的字、"
                        "去掉 [-…-] 整段)"))
    return _format_note(out)


_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _slide_format(r) -> tuple[str, ...]:
    """簡報一個 a:r 直接設的刪除線、底線、字色(佈景主題的文字／背景色是版面、不是標註)。"""
    pr = r.find(_A + "rPr")
    if pr is None:
        return ()
    out = []
    if pr.get("strike", "noStrike") != "noStrike":
        out.append(L("刪除線"))
    if pr.get("u", "none") != "none":
        out.append(L("底線"))
    rgb, theme = pr.find(f"{_A}solidFill/{_A}srgbClr"), pr.find(f"{_A}solidFill/{_A}schemeClr")
    if rgb is not None and rgb.get("val") and not _plain_rgb(rgb.get("val", "").upper()):
        out.append(L("字色 {color}", color=f"#{rgb.get('val', '').upper()}"))
    elif theme is not None and theme.get("val", "").startswith("accent"):
        out.append(L("字色 {color}", color=L("佈景主題色 {n}{tint}", n=theme.get("val"), tint="")))
    return tuple(out)


def _slide_text(frame) -> str:
    """文字框的字,有格式的標成 ⟦…⟧;沒有格式時與 python-pptx 的 text_frame.text 相同。"""
    lines = []
    for p in frame.paragraphs:
        segs: list[tuple[tuple[str, ...], str]] = []
        for e in p._p:
            if e.tag in (_A + "r", _A + "fld"):
                fmt, text = _slide_format(e), "".join(t.text or "" for t in e.iter(_A + "t"))
            elif e.tag == _A + "br":
                fmt, text = segs[-1][0] if segs else (), "\v"
            else:
                continue
            if segs and segs[-1][0] == fmt:
                segs[-1] = (fmt, segs[-1][1] + text)
            else:
                segs.append((fmt, text))
        lines.append("".join(_mark(t, f) for f, t in segs))
    return "\n".join(lines)


def dump_pptx(path: Path) -> list[str]:
    import pptx

    prs = pptx.Presentation(str(path))
    out = []
    for i, slide in enumerate(prs.slides, 1):
        out.append(L("## 第 {n} 頁", n=i))
        for shape in slide.shapes:
            if shape.has_text_frame and shape.text_frame.text.strip():
                out.append(f"  [{shape.name}] {_slide_text(shape.text_frame)}")
            if getattr(shape, "has_table", False) and shape.has_table:
                for r, row in enumerate(shape.table.rows, 1):
                    out.append(L("  表格 {n}: ", n=r) + " | ".join(
                        _slide_text(c.text_frame).strip() for c in row.cells))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame.text.strip():
            out.append(L("  備忘稿:{text}", text=slide.notes_slide.notes_text_frame.text))
    return _format_note(out)


DUMPERS = {".xlsx": dump_xlsx, ".xlsm": dump_xlsx, ".docx": dump_docx, ".docm": dump_docx,
           ".pptx": dump_pptx, ".pptm": dump_pptx}


# 舊版格式 → (新副檔名, LibreOffice 的輸出篩選器)。原件樹裡早年攝入的 .doc 沒有轉寫快取(7 天後刪),
# 新一版進來時 claude 要逐字比對上一版只能靠這裡(2026-11-02 摘要信:「舊版是 .doc,office-dump 不支援」)
LEGACY = {".doc": ("docx", "MS Word 2007 XML"), ".xls": ("xlsx", "Calc MS Excel 2007 XML"),
          ".ppt": ("pptx", "Impress MS PowerPoint 2007 XML")}
CONVERT_TIMEOUT = 180   # soffice 卡死(profile 鎖、等不到 UNO)是常態,沒有上限攝入就停在這一條指令


def find_soffice() -> Path | None:
    """照完整路徑找:launchd 的 PATH 沒有 /opt/homebrew/bin;找不到就回 None,不退回別的轉檔方式。
    Windows 另找 scribe2md 自己裝的那份(%LOCALAPPDATA%\\meeting-scribe\\libreoffice,沒裝 LibreOffice 的電腦它會自己下載);
    用同目錄的 soffice.com:soffice.exe 從沒有主控台的行程叫會自己開黑視窗、等人按 Enter。"""
    if WINDOWS:
        dirs = [Path(b) / "LibreOffice" for v in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)", "LOCALAPPDATA")
                if (b := os.environ.get(v))]
        if local := os.environ.get("LOCALAPPDATA"):
            dirs.append(Path(local) / "meeting-scribe" / "libreoffice")
        cands = [d / "program" / exe for d in dirs for exe in ("soffice.com", "soffice.exe")]
    else:
        cands = [Path(b).expanduser() / "LibreOffice.app" / "Contents" / "MacOS" / "soffice"
                 for b in ("/Applications", "~/Applications")]
    return next((p for p in cands if p.is_file()), None)


def soffice_command(soffice: Path, src: Path, work: Path) -> list[str]:
    """一定要另給一份 profile(-env:UserInstallation):用預設的那份,使用者自己開著 LibreOffice 時轉檔會失敗。"""
    ext, filt = LEGACY[src.suffix.lower()]
    return [str(soffice), "--headless", "--norestore", "--nolockcheck", "--nodefault", "--nofirststartwizard",
            f"-env:UserInstallation={(work / 'profile').as_uri()}",
            "--convert-to", f"{ext}:{filt}", "--outdir", str(work), str(src)]


def upgrade(src: Path, work: Path) -> Path:
    """在 work(暫存資料夾)轉成新格式,回傳轉好的檔;原件旁邊不寫任何東西。失敗丟 OfficeDumpError。"""
    soffice = find_soffice()
    if soffice is None:
        raise OfficeDumpError(L("{name} 是舊版格式,要裝 LibreOffice 才傾印得了;這份請以 doc2md 的轉檔為準",
                                name=src.name))
    out = work / f"{src.stem}.{LEGACY[src.suffix.lower()][0]}"
    p = subprocess.Popen(soffice_command(soffice, src, work), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                         **group_kwargs())
    try:
        _, err = p.communicate(timeout=CONVERT_TIMEOUT)
    except subprocess.TimeoutExpired:
        kill_group(p.pid)
        p.wait()
        raise OfficeDumpError(L("LibreOffice 轉換 {name} 超過 {sec} 秒沒有完成,已中止", name=src.name,
                                sec=CONVERT_TIMEOUT)) from None
    # soffice 轉失敗常常照樣回 0:結束碼與成品兩個都要看
    if p.returncode != 0 or not out.is_file():
        raise OfficeDumpError(L("LibreOffice 轉不出 {name}(可能損壞或有密碼):{err}", name=src.name,
                                err=err.decode("utf-8", "replace").strip()[-200:]))
    return out


def inside(sources: list[Path], src: str) -> Path:
    """解析後要在這幾個資料夾(原件樹、轉寫快取)裡的一般檔。攝入的 claude 讀檔只放行這幾處,
    指令卻由常駐程式(有完整磁碟取用權限)執行:不限的話任何位置的 Office 檔都傾印得出來(2026-12-13 資安審查)。"""
    p = Path(src).resolve()
    if not any(p.is_relative_to(s.resolve()) for s in sources) or not p.is_file():
        raise OfficeDumpError(L("{path} 不是原件樹或轉寫快取裡的檔", path=src))
    return p


def dump(path: Path) -> str:
    head = L("# {name}(原件原文,未經繁化)", name=path.name)
    if path.suffix.lower() in LEGACY:
        # ignore_cleanup_errors:Windows 上 soffice 結束後有時還按著剛寫出的檔,清暫存不該讓轉好的傾印失敗
        with tempfile.TemporaryDirectory(prefix="wiki-feeder-office-", ignore_cleanup_errors=True) as tmp:
            try:
                new = upgrade(path, Path(tmp))
            except OfficeDumpError as e:
                return str(e)
            return "\n".join([head, L("(舊版格式,已用 LibreOffice 轉成 {ext} 再傾印;版面可能略有出入)",
                                       ext=new.suffix), *DUMPERS[new.suffix](new)])
    fn = DUMPERS.get(path.suffix.lower())
    if fn is None:
        return L("不支援 {suffix}(只支援 {supported})", suffix=path.suffix,
                 supported=L("、").join(sorted([*DUMPERS, *LEGACY])))
    return "\n".join([head, *fn(path)])


SHEET_SUFFIXES = (".xlsx", ".xlsm", ".xls")
SHEET_PREVIEW_ROWS = 6     # 不給欄號時每張工作表印前幾個有內容的列
SHEET_PREVIEW_CELLS = 60
SHEET_MAX_KEYS = 200       # 分組後超過這麼多列(或 SHEET_MAX_COLS 欄):多半選錯欄,不印一大片
SHEET_MAX_COLS = 30


def _amount(v: object) -> Decimal | None:
    """儲存格 → 數值;文字格只收整格就是一個數字的(跟 table-sums 同一套規則),百分比不收。"""
    from .pagetools import _number
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        d = Decimal(repr(round(v, 9)) if isinstance(v, float) else v)   # 0.1+0.2 這種尾數不帶進加總
        return d if d.is_finite() else None
    n = _number(v) if isinstance(v, str) else None
    return n[0] if n and not n[1] else None


def _plain(d: Decimal) -> str:
    s = f"{d:,f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


def sheet_sums(sources: list[Path], src: str, sheet: str | None = None, rows: str | None = None,
               cols: str | None = None, value: str | None = None, start: int = 1) -> str:
    """Excel 明細依一個或兩個欄位分組加總(sheet-sums):攝入要從幾百筆明細編「專案 × 用途」這種交叉表時用。
    2026-11-30 工時報告 345 筆明細,攝入不能跑 python、那張表就沒編。只讀原件樹與轉寫快取裡的檔,不收算式與條件。
    欄位只用欄號(A、B…):表頭常常是空的(那份的專案、用途兩欄都沒有表頭)。不給欄號就列出工作表與前幾列,讓人找欄號。
    ⚠️ 沒算進去的一定要印出來(分組欄空白、不是數字、公式沒有存下結果):默默丟掉的話,加總少了也看不出來。"""
    p = inside(sources, src)
    if p.suffix.lower() not in SHEET_SUFFIXES:
        raise OfficeDumpError(L("不支援 {suffix}(只支援 {supported})", suffix=p.suffix,
                                supported=L("、").join(SHEET_SUFFIXES)))
    if p.suffix.lower() in LEGACY:
        with tempfile.TemporaryDirectory(prefix="wiki-feeder-office-", ignore_cleanup_errors=True) as tmp:
            return _sheet_sums(upgrade(p, Path(tmp)), sheet, rows, cols, value, start)
    return _sheet_sums(p, sheet, rows, cols, value, start)


def head(items: list[str], n: int = 10) -> str:
    """最多列前 n 個,多的接「 …」。"""
    return L("、").join(items[:n]) + (" …" if len(items) > n else "")


def _sheet_sums(path: Path, sheet: str | None, rows: str | None, cols: str | None, value: str | None,
                start: int) -> str:
    import io
    import warnings
    from zipfile import BadZipFile

    import openpyxl
    from openpyxl.utils import column_index_from_string
    from openpyxl.utils.exceptions import InvalidFileException

    warnings.filterwarnings("ignore", module="openpyxl")
    data = path.read_bytes()
    try:
        # 從記憶體讀:不按著檔(Windows 上舊版格式轉出的暫存檔才刪得掉)
        values = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    except (OSError, ValueError, KeyError, BadZipFile, InvalidFileException) as e:
        raise OfficeDumpError(L("{name} 讀不成 Excel:{e}", name=path.name, e=e)) from e
    sheets = values.worksheets
    listing = L("、").join(f"{i} {ws.title}" for i, ws in enumerate(sheets, 1))
    if sheet is not None:
        # 轉寫是繁化過的,照它打的工作表名對不上簡體原檔:可以用第幾張
        hit = ([sheets[int(sheet) - 1]] if sheet.isdecimal() and 1 <= int(sheet) <= len(sheets)
               else [ws for ws in sheets if ws.title == sheet] or [ws for ws in sheets if sheet in ws.title])
        if len(hit) != 1:
            raise OfficeDumpError(L("「{sheet}」對不到剛好一張工作表,改用第幾張:{listing}", sheet=sheet, listing=listing))
        sheets = hit
    if rows is None and cols is None and value is None:
        out = [L("工作表:{listing}", listing=listing)]
        for ws in sheets:
            out.append(L("## 工作表:{title}({rows} 列 × {cols} 欄)", title=ws.title, rows=ws.max_row, cols=ws.max_column))
            shown = 0
            for row in ws.iter_rows():
                cells = [f"{c.coordinate}: {str(c.value)[:40]!r}" for c in row if c.value is not None]
                if cells:
                    out.append("  " + "|".join(cells[:SHEET_PREVIEW_CELLS])
                               + (" …" if len(cells) > SHEET_PREVIEW_CELLS else ""))
                    shown += 1
                if shown >= SHEET_PREVIEW_ROWS:
                    break
        return "\n".join(out)
    if rows is None or value is None:
        raise OfficeDumpError(L("要給 --rows(分組的欄)與 --value(加總的欄);都不給就列出工作表與前幾列"))
    if len(sheets) != 1:
        raise OfficeDumpError(L("有好幾張工作表,用 --sheet 指定一張:{listing}", listing=listing))
    # 公式本身只有加總時用得到(看哪些格沒存下結果):預覽模式不必再讀一遍整本
    formulas = openpyxl.load_workbook(io.BytesIO(data), data_only=False)
    ws, fws = sheets[0], formulas[sheets[0].title]

    def col(letter: str) -> int:
        try:
            n = column_index_from_string(letter.strip().upper())
        except ValueError:
            n = 0
        if not 1 <= n <= ws.max_column:
            raise OfficeDumpError(L("「{col}」不是這張工作表的欄號(A、B…)", col=letter))
        return n

    r_col, v_col = col(rows), col(value)
    c_col = col(cols) if cols is not None else None
    # 合併儲存格只有左上角有值:分組欄要當成整塊都是那個值
    merged = {(r, c): (m.min_row, m.min_col) for m in ws.merged_cells.ranges
              for c in (r_col, c_col) if c is not None and m.min_col <= c <= m.max_col
              for r in range(m.min_row, m.max_row + 1)}

    def key(r: int, c: int) -> str:
        v = ws.cell(*merged.get((r, c), (r, c))).value
        return "" if v is None else " ".join(str(v).split())

    table: dict[str, dict[str, Decimal]] = {}
    col_keys: list[str] = []
    used = 0
    blank: list[tuple[int, Decimal]] = []
    bad: list[str] = []
    uncached: list[str] = []
    for r in range(max(start, 1), ws.max_row + 1):
        cell = ws.cell(r, v_col)
        if cell.value is None:
            f = fws.cell(r, v_col).value
            if isinstance(f, str) and f.startswith("="):
                uncached.append(cell.coordinate)
            continue
        amount = _amount(cell.value)
        if amount is None:
            bad.append(f"{cell.coordinate} {str(cell.value)[:20]!r}")
            continue
        rk, ck = key(r, r_col), key(r, c_col) if c_col is not None else ""
        if not rk or (c_col is not None and not ck):
            blank.append((r, amount))
            continue
        used += 1
        if ck not in col_keys:
            col_keys.append(ck)
        line = table.setdefault(rk, {})
        line[ck] = line.get(ck, Decimal(0)) + amount
    if len(table) > SHEET_MAX_KEYS or len(col_keys) > SHEET_MAX_COLS:
        raise OfficeDumpError(L("分出 {rows} 列 × {cols} 欄,太多了,是不是選錯欄?", rows=len(table), cols=len(col_keys)))
    total = sum((v for line in table.values() for v in line.values()), Decimal(0))
    out = [L("工作表 {title},從第 {start} 列起:{n} 筆算進去,總計 {total}", title=ws.title, start=max(start, 1), n=used,
             total=_plain(total))]

    def esc(text: str) -> str:
        return text.replace("|", "\\|")

    def md(cells: list[str]) -> str:
        return "| " + " | ".join(cells) + " |"

    if table:
        both = c_col is not None
        out.append(md([rows.strip().upper(), *([esc(k) for k in col_keys] if both else []), L("合計")]))
        out.append("|---|" + "---:|" * ((len(col_keys) if both else 0) + 1))
        for rk, line in table.items():
            out.append(md([esc(rk), *([_plain(line.get(k, Decimal(0))) for k in col_keys] if both else []),
                           _plain(sum(line.values(), Decimal(0)))]))
        out.append(md([L("合計"), *([_plain(sum((x.get(k, Decimal(0)) for x in table.values()), Decimal(0)))
                                  for k in col_keys] if both else []), _plain(total)]))
    if blank:
        out.append(L("⚠️ 分組欄空白、沒算進去的有 {n} 列,共 {sum}(原件的合計列多半在這裡,可以拿來比對):{rows}", n=len(blank),
                     sum=_plain(sum((a for _, a in blank), Decimal(0))),
                     rows=head([L("第 {r} 列 {amount}", r=r, amount=_plain(a)) for r, a in blank])))
    if bad:
        out.append(L("⚠️ 加總欄不是數字、沒算進去的有 {n} 格:{cells}", n=len(bad), cells=head(bad)))
    if uncached:
        out.append(L("⚠️ 公式沒有存下計算結果、沒算進去的有 {n} 格:{cells}——這份加總不完整", n=len(uncached),
                     cells=head(uncached)))
    odd = [k for k in (*table, *col_keys) if any(w in k.lower() for w in ("合計", "合计", "總計", "总计", "小計", "小计", "total"))]
    if odd:
        out.append(L("⚠️ 分組裡有像合計列的名稱({names}):可能重複加總", names=L("、").join(odd)))
    return "\n".join(out)
