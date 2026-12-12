"""svg-preview(svgpreview.py):攝入的 claude 把自繪示意圖轉成 PNG 看(使用者 2026-12-06)。

svg 是攝入的 claude 寫的、不可信:qlmanage 會把 `<image href="file:///…">` 指到的本機圖檔畫進 PNG(2026-12-06 實測),
所以渲染前用白名單驗內容;只收兩庫與副本 images/<頁名>/ 裡的 .svg;PNG 只寫進暫存資料夾。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from wiki_feeder import svgpreview
from wiki_feeder.pagetools import PageToolError
from wiki_feeder.svgpreview import svg_preview, unsafe_reason

GOOD = ('<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 650 300" font-family="sans-serif">'
        '<defs><marker id="a" markerWidth="10" markerHeight="10" refX="5" refY="5" orient="auto">'
        '<path d="M0,0 L10,5 L0,10 z" fill="#333"/></marker>'
        '<linearGradient id="g"><stop offset="0" stop-color="#fff"/></linearGradient></defs>'
        '<style>.t { font-size: 14px; fill: url(#g); }</style>'
        '<rect width="650" height="300" fill="white"/><g><text class="t" x="10" y="30">流程<tspan>一</tspan></text>'
        '<line x1="10" y1="40" x2="200" y2="40" stroke="#333" marker-end="url(#a)"/>'
        '<use href="#a"/></g></svg>')


def _svg(inner: str, extra_ns: str = "") -> bytes:
    """extra_ns 放進根元素的開頭標籤(命名空間宣告、style 屬性)。"""
    return (f'<svg xmlns="http://www.w3.org/2000/svg"{extra_ns} width="100%"><rect width="10" height="10" fill="white"/>'
            f'{inner}</svg>').encode()


XLINK = ' xmlns:xlink="http://www.w3.org/1999/xlink"'


def test_a_plain_diagram_passes():
    assert unsafe_reason(GOOD.encode()) is None


@pytest.mark.parametrize("data", [
    pytest.param(_svg('<image href="file:///Users/x/secret.jpg" width="10" height="10"/>'), id="image-file"),
    pytest.param(_svg('<image xlink:href="https://evil.example/x.png"/>', XLINK), id="image-xlink"),
    pytest.param(_svg('<use xlink:href="file:///etc/passwd#x"/>', XLINK), id="use-external"),
    pytest.param(_svg('<filter id="f"><feImage href="file:///Users/x/a.png"/></filter>'), id="feImage"),
    pytest.param(_svg('<foreignObject><div xmlns="http://www.w3.org/1999/xhtml">x</div></foreignObject>'), id="foreignObject"),
    pytest.param(_svg('<script>fetch("http://x")</script>'), id="script"),
    pytest.param(_svg('<a href="https://x"><text>x</text></a>'), id="link"),
    pytest.param(_svg('<rect onload="alert(1)"/>'), id="event-attr"),
    pytest.param(_svg('<style>@import url("http://x/a.css");</style>'), id="css-import"),
    pytest.param(_svg('<rect style="fill: url(http://x/p.png)"/>'), id="css-url-attr"),
    pytest.param(_svg('<style>rect { fill: url(file:///a.png) }</style>'), id="css-url-style"),
    pytest.param(_svg('<rect fill="url(https://x/#g)"/>'), id="url-attr"),
    # CSS 層:2026-12-06 實測這幾種都會把本機圖畫進 PNG,黑名單擋 url( 擋不住
    pytest.param(_svg('', ' style="background-image: image-set(\'file:///a.jpg\' 1x)"'), id="image-set"),
    pytest.param(_svg('', ' style="background-image: u\\72l(file:///a.jpg)"'), id="css-escape"),
    # 跳脫字元一律擋(能把任何字拼出來),就算拼出來的不是函式
    pytest.param(_svg('<style>.t { font-family: \\41 rial }</style>'), id="css-escape-plain"),
    pytest.param(_svg('<style>svg { background: -webkit-image-set("file:///a.jpg" 1x) }</style>'), id="webkit-image-set"),
    pytest.param(_svg('<style>svg { background: ur/**/l(file:///a.jpg) }</style>'), id="css-comment"),
    pytest.param(_svg('<style>@font-face { font-family: x; src: local(x) }</style>'), id="at-rule"),
    pytest.param(_svg('<g xml:base="file:///Users/x/"><rect/></g>'), id="xml-base"),
    # 子元素後面的字 WebKit 照樣當樣式表讀(2026-12-13 資安審查實測畫出本機圖)
    pytest.param(_svg('<style>rect{}<desc/>svg{background-image:url(file:///a.png)}</style>'), id="style-child-tail"),
    pytest.param(b'<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
                 b'<svg xmlns="http://www.w3.org/2000/svg"><text>&x;</text></svg>', id="entity"),
    pytest.param(b'<?xml-stylesheet href="http://x/a.css"?><svg xmlns="http://www.w3.org/2000/svg"/>', id="xml-stylesheet"),
    pytest.param(b'<svg><rect/></svg>', id="no-namespace"),
    pytest.param(b'<svg xmlns="http://www.w3.org/2000/svg">', id="broken-xml"),
    pytest.param(b'\xff\xfe<svg/>', id="not-utf8"),
    pytest.param(_svg("<desc>" + "x" * 1_000_001 + "</desc>"), id="too-big"),
])
def test_anything_that_can_reach_outside_the_file_is_refused(data):
    assert unsafe_reason(data) is not None


@pytest.fixture
def roots(tmp_path, monkeypatch):
    # 路徑與內容的檢查在每個平台都要測:Windows 沒有 qlmanage,不換掉的話全部停在「沒有 qlmanage」
    monkeypatch.setattr(svgpreview, "available", lambda: True)
    fwiki = tmp_path / "FWIKI"
    stage = tmp_path / "wiki-stage"
    for r in (fwiki, stage):
        (r / "Wiki_Pages" / "群組" / "images" / "頁").mkdir(parents=True)
    return fwiki, stage


@pytest.mark.skipif(sys.platform != "darwin", reason="只有 macOS 有 qlmanage")
def test_renders_into_the_scratch_folder_only(roots, tmp_path):
    fwiki, stage = roots
    svg = stage / "Wiki_Pages" / "群組" / "images" / "頁" / "-流程.svg"   # - 開頭也不會被當成選項
    svg.write_text(GOOD, encoding="utf-8")
    before = sorted(p for p in tmp_path.rglob("*") if p.is_file())
    out = svg_preview([fwiki, stage], tmp_path / "scratch", str(svg))
    png = tmp_path / "scratch" / svgpreview.OUT_DIR / "-流程.png"
    assert out.splitlines()[0] == str(png)
    assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    after = sorted(p for p in tmp_path.rglob("*") if p.is_file())
    assert set(after) - set(before) == {png}   # 庫與副本裡沒有多出任何檔


@pytest.mark.parametrize("rel", [
    "Wiki_Pages/群組/頁.svg",                      # 不在 images/<頁名>/ 裡
    "tools/images/頁/x.svg",                       # 不在 Wiki_Pages/ 底下
    "Wiki_Pages/群組/images/頁/x.md",              # 不是 svg
])
def test_only_diagrams_in_page_image_folders(roots, tmp_path, rel):
    fwiki, _ = roots
    p = fwiki / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(GOOD, encoding="utf-8")
    with pytest.raises(PageToolError):
        svg_preview([fwiki], tmp_path / "scratch", str(p))


def test_paths_outside_the_libraries_and_symlinks_are_refused(roots, tmp_path):
    fwiki, _ = roots
    outside = tmp_path / "elsewhere" / "Wiki_Pages" / "g" / "images" / "p" / "x.svg"
    outside.parent.mkdir(parents=True)
    outside.write_text(GOOD, encoding="utf-8")
    with pytest.raises(PageToolError, match="不在"):
        svg_preview([fwiki], tmp_path / "scratch", str(outside))
    with pytest.raises(PageToolError, match="完整路徑"):
        svg_preview([fwiki], tmp_path / "scratch", "Wiki_Pages/群組/images/頁/x.svg")
    link = fwiki / "Wiki_Pages" / "群組" / "images" / "頁" / "連結.svg"
    try:
        link.symlink_to(outside)
    except OSError as e:   # Windows 建符號連結要開發人員模式或系統管理員(WinError 1314)
        pytest.skip(f"這台建不了符號連結:{e}")
    with pytest.raises(PageToolError, match="symlink"):
        svg_preview([fwiki], tmp_path / "scratch", str(link))


def test_unsafe_content_is_not_rendered(roots, tmp_path, monkeypatch):
    fwiki, _ = roots
    p = fwiki / "Wiki_Pages" / "群組" / "images" / "頁" / "壞.svg"
    p.write_bytes(_svg('<image href="file:///Users/x/secret.jpg"/>'))
    monkeypatch.setattr(svgpreview, "run_net", lambda *a, **k: pytest.fail("不安全的內容不可交給 qlmanage"))
    with pytest.raises(PageToolError, match="不轉"):
        svg_preview([fwiki], tmp_path / "scratch", str(p))


def test_a_render_that_produced_nothing_is_a_failure(roots, tmp_path, monkeypatch):
    """結束碼 0 但沒有 PNG(或上一張留下的同名檔)不算轉好。"""
    import subprocess
    fwiki, _ = roots
    p = fwiki / "Wiki_Pages" / "群組" / "images" / "頁" / "a.svg"
    p.write_text(GOOD, encoding="utf-8")
    stale = tmp_path / "scratch" / svgpreview.OUT_DIR / "preview.svg.png"
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"old")
    monkeypatch.setattr(svgpreview, "run_net", lambda cmd, *a, **k: subprocess.CompletedProcess(cmd, 0, b"", b""))
    with pytest.raises(PageToolError, match="轉檔失敗"):
        svg_preview([fwiki], tmp_path / "scratch", str(p))


def test_render_happens_where_claude_cannot_write(roots, tmp_path, monkeypatch):
    """驗過的 svg 不放在 claude 的暫存資料夾給 qlmanage 讀:驗完到渲染之間它的子代理能換掉內容。"""
    fwiki, _ = roots
    p = fwiki / "Wiki_Pages" / "群組" / "images" / "頁" / "a.svg"
    p.write_text(GOOD, encoding="utf-8")
    scratch = tmp_path / "scratch"
    seen = []

    def fake(cmd, *a, **k):
        import subprocess
        src = Path(cmd[-1])
        seen.append(src)
        (src.parent / (src.name + ".png")).write_bytes(b"png")
        return subprocess.CompletedProcess(cmd, 0, b"", b"")
    monkeypatch.setattr(svgpreview, "run_net", fake)
    msg = svg_preview([fwiki], scratch, str(p))
    assert seen and not seen[0].is_relative_to(scratch)
    out = scratch / svgpreview.OUT_DIR / "a.png"
    assert out.read_bytes() == b"png" and msg.startswith(str(out))


def test_machines_without_qlmanage_fail_clearly(roots, tmp_path, monkeypatch):
    fwiki, _ = roots
    monkeypatch.setattr(svgpreview, "available", lambda: False)
    with pytest.raises(PageToolError, match="qlmanage"):
        svg_preview([fwiki], tmp_path / "scratch", str(fwiki / "Wiki_Pages" / "群組" / "images" / "頁" / "a.svg"))
