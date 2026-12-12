"""攝入時 claude 能用的 svg-preview:把自繪的 .svg 示意圖轉成 PNG,讓它用 Read 逐張看(使用者 2026-12-06)。

兩庫 CLAUDE.md 2026-12-05／06 改成「每次攝入就畫 SVG 示意圖,commit 前轉成 PNG 逐張看」;攝入的 claude 不能執行
任意指令,打 qlmanage 被擋,只能讀原始碼目測(看不到線和箭頭疊在一起)。

svg 是攝入的 claude 寫的,不可信;轉檔是在渲染它(spec §6.2):
- 只收兩庫(公事庫、個人庫與它的副本)Wiki_Pages/ 底下 images/<頁名>/ 裡的 .svg,一般檔、不收 symlink;
- **渲染前先用白名單驗內容**:qlmanage 會把 `<image href="file:///…">` 指到的本機圖檔畫進 PNG
  (2026-12-06 實測;網路沒連出去,但不賭),所以只准白名單裡的元素,href 只准 `#…`、url( 只准 `url(#…)`,
  DOCTYPE／ENTITY、處理指令、事件屬性一律擋。用黑名單的話 xlink:href、<use>、feImage 這些會漏;
- 驗過的位元組放進 claude 寫不到的系統暫存目錄再轉(放在它的暫存資料夾的話,驗完到 qlmanage 讀之間
  它的子代理能換掉內容);PNG 轉好才搬進暫存資料夾(寫進副本會被回填退回,寫進公事庫是沒追蹤的檔、會 STOP);
- qlmanage 有逾時、整個行程群組砍;看輸出檔有沒有生出來,不信結束碼。
只有 macOS 有 qlmanage:其他平台(朋友的 Windows)明確失敗,提示也不列這個指令。
"""
from __future__ import annotations

import re
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from .i18n import L
from .pagetools import PageToolError
from .proc import run_net

SVG_NS = "http://www.w3.org/2000/svg"
SVG_MAX_BYTES = 1_000_000        # 示意圖幾 KB 到幾十 KB;太大的不是手畫的圖
RENDER_TIMEOUT = 30          # qlmanage 一張 0.3 秒(2026-12-06 實測)
# 輸出的長邊像素:Claude 讀圖會把長邊縮到 1568 左右,再大沒有用;直式長圖靠這個讓字還看得清
RENDER_SIZE = 1568
OUT_DIR = "svg-preview"      # 暫存資料夾底下
QLMANAGE = "/usr/bin/qlmanage"
# 手畫示意圖用得到的元素。沒有 image、foreignObject、script、feImage、a(連結)
ALLOWED_ELEMENTS = frozenset({
    "svg", "g", "defs", "symbol", "use", "title", "desc", "metadata", "style",
    "rect", "circle", "ellipse", "line", "polyline", "polygon", "path",
    "text", "tspan", "textPath",
    "marker", "linearGradient", "radialGradient", "stop", "pattern", "clipPath", "mask",
    "filter", "feGaussianBlur", "feOffset", "feBlend", "feFlood", "feComposite", "feMerge", "feMergeNode",
    "feColorMatrix", "feDropShadow", "feMorphology",
})
XML_NS = "http://www.w3.org/XML/1998/namespace"
XLINK_NS = "http://www.w3.org/1999/xlink"
# 帶命名空間的屬性只准這幾個:xml:base 會改相對路徑的基準(指到 file:///)
ALLOWED_NS_ATTRS = frozenset({(XML_NS, "space"), (XML_NS, "lang"), (XLINK_NS, "href"), (XLINK_NS, "title")})
# 樣式與屬性值裡的 CSS 函式也走白名單:黑名單擋 url( 的話,image-set('file:///…')、CSS 跳脫 u\72l(…)
# 都會把本機圖畫進 PNG(2026-12-06 實測)。顏色、變形、計算之外一律擋;url 另外只准 #id
ALLOWED_FUNCS = frozenset({
    "rgb", "rgba", "hsl", "hsla", "url", "calc", "min", "max", "var",
    "translate", "translatex", "translatey", "rotate", "scale", "scalex", "scaley", "skewx", "skewy", "matrix",
})
_FUNC = re.compile(r"([A-Za-z_][\w-]*)?\s*\(")
_URL_ARG = re.compile(r"url\s*\(\s*(['\"]?)\s*([^'\")\s]*)", re.I)


def unsafe_reason(data: bytes) -> str | None:
    """svg 內容不准渲染的原因;可以的話回傳 None。"""
    if len(data) > SVG_MAX_BYTES:
        return L("檔案太大(超過 {n} KB)", n=SVG_MAX_BYTES // 1000)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return L("不是 UTF-8")
    # 先看原文再解析:DOCTYPE 可以宣告實體(外部檔、指數展開);xml-stylesheet 會叫渲染器去抓樣式表
    if re.search(r"<!DOCTYPE|<!ENTITY", text, re.I):
        return L("含 DOCTYPE／ENTITY")
    if re.search(r"<\?(?!xml\s)", text):
        return L("含 XML 處理指令(例如 xml-stylesheet)")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        return L("XML 格式錯誤:{e}", e=e)
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        ns, _, name = el.tag[1:].partition("}") if el.tag.startswith("{") else ("", "", el.tag)
        if ns != SVG_NS or name not in ALLOWED_ELEMENTS:
            return L("含不允許的元素 <{name}>(示意圖只准畫圖形與文字,不嵌圖片、連結或程式)", name=name or el.tag)
        if name == "style":
            # 子元素後面的字(ElementTree 的 tail)WebKit 照樣當樣式表讀:只看 el.text 的話
            # <style>x{}<desc/>svg{background:url(file:///…)}</style> 會漏(2026-12-13 資安審查實測)
            if len(el):
                return L("<style> 裡不准有子元素")
            if bad := _css_problem(el.text or ""):
                return bad
        for key, value in el.attrib.items():
            kns, _, local = key[1:].partition("}") if key.startswith("{") else ("", "", key)
            if kns and (kns, local) not in ALLOWED_NS_ATTRS:
                return L("含不允許的屬性 {key}", key=local)
            if local.lower().startswith("on"):
                return L("含事件屬性 {key}", key=local)
            if local == "href" and not value.strip().startswith("#"):
                return L("<{name}> 的 href 指到外面({value}):只准指到本檔的 #id", name=name, value=value[:60])
            if (bad := _css_problem(value)) is not None:
                return bad
    return None


def _css_problem(css: str) -> str | None:
    """樣式(<style> 與屬性值)只准白名單裡的函式;跳脫字元、@ 規則一律擋(跳脫能把任何字拼出來)。"""
    if "\\" in css or "@" in css:
        return L("樣式含跳脫字元或 @ 規則")
    for m in _FUNC.finditer(css):
        if (m.group(1) or "").lower() not in ALLOWED_FUNCS:
            return L("樣式含不允許的函式 {name}(", name=m.group(1) or "")
    for m in _URL_ARG.finditer(css):
        if not m.group(2).startswith("#"):
            return L("url( 指到外面:只准 url(#id)")
    return None


def _locate(roots: list[Path], path: str) -> Path:
    """解析後要在某個根目錄的 Wiki_Pages/…/images/<頁名>/ 裡、是一般檔、不是 symlink。"""
    p = Path(path)
    if not p.is_absolute():
        raise PageToolError(L("請給 .svg 的完整路徑"))
    if p.suffix.lower() != ".svg":
        raise PageToolError(L("只收 .svg"))
    if p.is_symlink():
        raise PageToolError(L("{path} 是 symlink", path=path))
    real = p.resolve()
    for root in roots:
        base = root.resolve()
        if not real.is_relative_to(base):
            continue
        parts = real.relative_to(base).parts
        if len(parts) >= 4 and parts[0] == "Wiki_Pages" and parts[-3] == "images":
            if not real.is_file():
                raise PageToolError(L("找不到 {path}", path=path))
            return real
    raise PageToolError(L("{path} 不在知識庫(或個人庫副本)Wiki_Pages/ 底下的 images/<頁名>/ 裡", path=path))


def available() -> bool:
    """這台轉得了(macOS 才有 qlmanage):攝入提示照這個決定列不列 svg-preview。"""
    return sys.platform == "darwin" and Path(QLMANAGE).exists()


def svg_preview(roots: list[Path], scratch: Path, path: str) -> str:
    """把一張 svg 轉成 PNG 放進暫存資料夾,回傳給人(claude)看的訊息,第一行是 PNG 的路徑。"""
    if not available():
        raise PageToolError(L("這台沒有 qlmanage(只有 macOS 有),不能轉 PNG"))
    src = _locate(roots, path)
    data = src.read_bytes()
    if (why := unsafe_reason(data)) is not None:
        raise PageToolError(L("{name} 不轉:{why}。照庫規則改成只用圖形與文字的示意圖再試", name=src.name, why=why))
    out = scratch / OUT_DIR
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="wf-svg-") as tmp:
        work = Path(tmp)
        # 檔名換成固定的英文:原檔名可能以 - 開頭(被當成選項)或很長;內容就是剛驗過的那份位元組
        copy = work / "preview.svg"
        png = work / "preview.svg.png"
        copy.write_bytes(data)
        r = run_net([QLMANAGE, "-t", "-s", str(RENDER_SIZE), "-o", str(work), str(copy)], RENDER_TIMEOUT)
        if not png.is_file() or png.stat().st_size == 0:
            detail = (r.stderr or b"").decode("utf-8", "replace").strip()[:200] if isinstance(r.stderr, bytes) else ""
            raise PageToolError(L("轉檔失敗(結束碼 {code}){detail}", code=r.returncode, detail=f":{detail}" if detail else ""))
        final = out / (src.stem + ".png")
        final.unlink(missing_ok=True)   # 上一張同名的不可留著當成這一張
        shutil.move(png, final)   # 系統暫存目錄可能在別的磁碟區,replace 會失敗
    return L("{png}\n已轉好:用 Read 打開上面這個 PNG 看(線、箭頭、文字有沒有重疊或超出畫布)。"
             "圖是正方形、四周留白屬正常", png=final)
