"""fetch-page:攝入時把整頁文字抓進暫存資料夾分段讀(使用者 2026-12-28)。網路一律用假的,不連外。"""
from __future__ import annotations

import socket
import subprocess
import sys
from types import SimpleNamespace

import pytest

from wiki_feeder import cli, fetchpage
from wiki_feeder.fetchpage import PAGE_WRAP, fetch_page, page_text
from wiki_feeder.pagetools import PageToolError

URL = "https://docs.example.com/hooks.md"


def _net(body: bytes, ip: str = "93.184.216.34") -> dict:
    return {"get": lambda host, addr, port, target, deadline: (200, None, body),
            "resolve": lambda host, port, type=0: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]}


@pytest.fixture
def scratch(tmp_path):
    d = tmp_path / "ingest-tmp"
    d.mkdir()
    return d


def test_long_page_is_saved_whole_and_not_printed(scratch, capsys):
    body = "\n".join(f"第 {i} 行 內文" for i in range(30000)) + "\n## 最後一節\n結尾"
    out = fetch_page(scratch, URL, str(scratch / "hooks.txt"), **_net(body.encode()))
    saved = (scratch / "hooks.txt").read_text(encoding="utf-8")
    assert saved == body + "\n"
    assert str(scratch / "hooks.txt") in out and "30002 行" in out
    assert "內文" not in out + capsys.readouterr().out


def test_html_keeps_headings_and_table_cells_and_drops_scripts():
    html = ("<!DOCTYPE html><html><head><style>p{}</style><script>var x='壞'</script></head><body><h2>事件</h2>"
            "<table><tr><th>名稱</th><th>時機</th></tr><tr><td>Stop</td><td>回覆完</td></tr></table><p>a &lt; b</p></body></html>")
    text = page_text(html.encode())
    assert "## 事件" in text and "Stop | 回覆完" in text and "a < b" in text
    assert "壞" not in text and "p{}" not in text


def test_markdown_with_html_snippets_is_left_alone():
    md = "# 說明\n\n<Note>用 `<html>` 標籤</Note>\n"
    assert page_text(md.encode()) == md.strip()


def test_other_encodings_and_control_characters():
    html = '<html><head><meta charset="big5"></head><body>期貨\x1b[31m</body></html>'
    assert page_text(html.encode("big5")) == "期貨[31m"


def test_long_lines_are_folded_without_losing_text():
    words = " ".join(f"w{i}" for i in range(2000))
    text = page_text((words + "\n" + "字" * 2500).encode())
    assert max(map(len, text.split("\n"))) <= PAGE_WRAP
    assert text.split()[:2000] == words.split()
    assert text.count("字") == 2500


@pytest.mark.parametrize("body", [b"%PDF-1.7\n...", b"\x89PNG\r\n\x1a\n\x00\x00", b"\xff\xfe\xfa\xfb", b""])
def test_non_text_is_refused(scratch, body):
    with pytest.raises(PageToolError):
        fetch_page(scratch, URL, str(scratch / "x.txt"), **_net(body))
    assert not list(scratch.iterdir())


def test_page_without_text_is_refused(scratch):
    with pytest.raises(PageToolError, match="沒有文字"):
        fetch_page(scratch, URL, str(scratch / "x.txt"), **_net(b"<html><script>app()</script></html>"))


def test_only_writes_txt_into_the_scratch_folder(scratch, tmp_path):
    (scratch / "sub").mkdir()
    for bad in (tmp_path / "x.txt", scratch / "sub/x.txt", scratch / "../x.txt", scratch / "CLAUDE.md", scratch / ".x.txt", "x.txt"):
        with pytest.raises(PageToolError, match="只能放進暫存資料夾"):
            fetch_page(scratch, URL, str(bad), **_net(b"hi"))
    assert not list(tmp_path.rglob("*.txt")) and not (scratch / "CLAUDE.md").exists()


def test_never_overwrites(scratch):
    (scratch / "x.txt").write_text("old")
    with pytest.raises(PageToolError, match="不覆蓋"):
        fetch_page(scratch, URL, str(scratch / "x.txt"), **_net(b"new"))
    assert (scratch / "x.txt").read_text() == "old"


def test_private_addresses_are_refused(scratch):
    with pytest.raises(PageToolError, match="不是公開網路上的位址"):
        fetch_page(scratch, URL, str(scratch / "x.txt"), **_net(b"router", ip="192.168.0.1"))


def test_cli_writes_into_the_ingest_scratch_folder(tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(fetchpage, "fetch_page", lambda *a: called.append(a) or "已放進")
    cfg = SimpleNamespace(lang="zh-Hant", pending_dir=tmp_path, has_backfill=False, ingest_scratch_dir=tmp_path)
    assert cli.main(["fetch-page", URL, str(tmp_path / "x.txt")], cfg=cfg) == 0
    assert called == [(tmp_path, URL, str(tmp_path / "x.txt"))]


def test_many_comments_before_the_page_do_not_hang():
    """開頭幾十個註解就讓比對指數回溯(2026-12-28 審查):在另一個行程跑,卡住就算失敗。"""
    code = ("from wiki_feeder.fetchpage import page_text\n"
            "assert page_text(b'<!--a-->' * 5000 + b'<div>x</div>')\n"
            "assert page_text(b'<!--a-->' * 5000 + b'<html><p>hi</p>') == 'hi'")
    subprocess.run([sys.executable, "-c", code], check=True, timeout=20)


@pytest.mark.parametrize("body,want", [
    ("期貨".encode() * 200 + b"\xff" + "交易".encode(), "交易"),
    ('<html><meta charset="big5"><p>碁恒裏</p>'.encode("cp950"), "碁恒裏"),
    ('<html><meta charset="gb2312"><p>朱镕</p>'.encode("gb18030"), "朱镕"),
    ('<html><meta charset="undefined"><p>期貨</p>'.encode() + b"\xff" + b"a" * 200, "期貨")])
def test_pages_a_browser_can_show_are_accepted(body, want):
    assert want in page_text(body)


def test_mostly_unreadable_text_is_refused_even_with_lots_of_markup():
    """編碼只寫在 HTTP 標頭的 Big5 頁:標記與 script 把壞字比例稀釋掉,抽出來的字大半是亂碼。"""
    with pytest.raises(PageToolError):
        page_text(b"<html><script>" + b"x" * 100_000 + b"</script><p>" + ("期貨交易" * 30).encode("big5"))


def test_bom_and_one_bad_byte_is_still_html():
    text = page_text(b"\xef\xbb\xbf<html><script>var a</script><p>" + "期貨".encode() * 200 + b"\xff")
    assert "期貨" in text and "script" not in text and "var a" not in text
