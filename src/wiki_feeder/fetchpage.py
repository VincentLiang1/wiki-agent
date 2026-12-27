"""攝入時 claude 能用的 fetch-page:把一個網頁的整頁文字抓進攝入的暫存資料夾,再用 Grep／Read 分段讀(使用者 2026-12-28)。

WebFetch 一次只給前面一段:2026-12-27 一張講 Claude Code 的照片要查官方 Hooks 文件(三十萬字元),後段讀不到、只能寫成未驗。
下載沿用 fetchimage 的防線(只收 https、非公開位址一律擋、連查過的 IP、轉址每跳重查、大小與時限),這裡只多管三件事(§6.2):
- 只收文字(網頁、Markdown、純文字):PDF、圖片、二進位檔明確拒絕;HTML 只留文字,script／style 不收
- 只寫暫存資料夾第一層的 `<檔名>.txt`、不覆蓋:不會進任何庫;不收 .md,暫存資料夾不可冒出 CLAUDE.md 這類會被當成規則載入的檔
- **內容不印出來**,只印路徑、行數、字數:輸出太長時 Claude Code 會改存到攝入讀不到的地方;過長的行先折開,Read 才分得了段
"""
from __future__ import annotations

import re
import socket
from functools import partial
from pathlib import Path

from .convert import _TextOnly
from .fetchimage import _https_get, download
from .i18n import L
from .pagetools import PageToolError

PAGE_ACCEPT = "text/markdown, text/html;q=0.9, text/plain;q=0.8"
PAGE_WRAP = 1000                  # 一行最多幾個字元:Read 會截掉太長的行
_get_page = partial(_https_get, accept=PAGE_ACCEPT)
# 註解不可跨過 `-->`、量詞都用佔有式(*+):不然開頭幾十個註解就指數回溯、卡死(2026-12-28 審查,320 位元組就夠)
_HTML = re.compile(r"\s*+(?:<\?xml[^>]*>\s*+)?(?:<!--(?:(?!-->).)*+-->\s*+)*+<(?:!doctype\s+html|html|head|body)\b", re.I | re.S)
_CHARSET = re.compile(rb"<meta[^>]{0,200}?charset\s*=\s*[\"']?([\w-]{2,30})", re.I)
# 只認網頁常見的編碼(宣告是網頁自己寫的);宣告得比實際窄的換成涵蓋它的那一種,瀏覽器也這樣做
_KNOWN = re.compile(r"big5|gb|euc-|shift_jis|iso-8859-|windows-125|koi8-|utf-8", re.I)
_WIDER = {"big5": "cp950", "gb2312": "gb18030", "gbk": "gb18030", "iso-8859-1": "cp1252"}
BAD_SHARE = 0.01                  # 解不開的字最多佔多少還算文字:瀏覽器會照樣顯示,不為幾個壞位元組整頁不收
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


class _PageText(_TextOnly):
    """網頁 → 純文字:標題留 `#`(Grep 找得到段落),表格的格子用 | 隔開(不隔開會黏成一串)。"""

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        if self._skip:
            return
        if re.fullmatch(r"h[1-6]", tag):
            self.parts.append("#" * int(tag[1]) + " ")
        elif tag in ("td", "th"):
            self.parts.append(" | ")


def _decode(body: bytes) -> str:
    if body.lstrip()[:5] == b"%PDF-":
        raise PageToolError(L("這是 PDF,不是網頁,fetch-page 只收網頁與純文字"))
    try:
        return body.decode("utf-8-sig") if b"\x00" not in body else _not_text()
    except UnicodeDecodeError:
        pass
    m = _CHARSET.search(body[:4096])
    said = m.group(1).decode("ascii", "replace").lower() if m else ""
    for enc in ([_WIDER.get(said, said)] if _KNOWN.match(said) else []) + ["utf-8-sig"]:
        try:
            text = body.decode(enc, "replace")
        except (UnicodeError, LookupError):
            continue
        if _readable(text):
            return text
    return _not_text()


def _readable(text: str) -> bool:
    return text.count("\ufffd") <= len(text) * BAD_SHARE


def _not_text() -> str:
    raise PageToolError(L("讀不成文字(不是網頁或純文字,或編碼認不得),不收"))


def _wrap(line: str) -> list[str]:
    out = []
    while len(line) > PAGE_WRAP:
        cut = line.rfind(" ", PAGE_WRAP // 2, PAGE_WRAP) + 1 or PAGE_WRAP
        out.append(line[:cut])
        line = line[cut:]
    return [*out, line]


def page_text(body: bytes) -> str:
    """下載的內容 → 分得了段的純文字。"""
    text = _decode(body).replace("\r\n", "\n").replace("\r", "\n")
    if _HTML.match(text):
        p = _PageText()
        p.feed(text)
        p.close()
        text = "".join(p.parts)
        if not _readable(text):      # 標記、script 多的頁會把壞字的比例稀釋掉,抽完再算一次
            _not_text()
    lines = [w.rstrip() for ln in _CONTROL.sub("", text).split("\n") for w in _wrap(ln.rstrip())]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def fetch_page(scratch: Path, url: str, dest: str, get=_get_page, resolve=socket.getaddrinfo) -> str:
    d = Path(dest)
    if (not d.is_absolute() or d.parent.resolve() != scratch.resolve()
            or not d.name.endswith(".txt") or d.name.startswith(".")):
        raise PageToolError(L("網頁文字只能放進暫存資料夾 {dir}/<檔名>.txt:{path}", dir=scratch, path=dest))
    out = scratch / d.name
    if out.exists():
        raise PageToolError(L("{path} 已經有檔,不覆蓋(換一個檔名)", path=d.name))
    text = page_text(download(url, get, resolve))
    if not text:
        raise PageToolError(L("這個網頁沒有文字(可能要執行網頁程式才看得到內容)"))
    with open(out, "x", encoding="utf-8", newline="\n") as f:   # x:目的地在這中間冒出來也不覆蓋
        f.write(text + "\n")
    return L("整頁文字已放進 {path}(共 {lines} 行、{chars} 字元)。先用 Grep 找到要的段落,再用 Read 指定行數讀那一段",
             path=out, lines=text.count("\n") + 1, chars=len(text))
