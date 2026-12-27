"""fetch-image:攝入時把網頁上的圖抓進 images/<頁名>/(使用者 2026-12-13)。網路一律用假的,不連外。"""
from __future__ import annotations

import io
import socket

import pytest
from PIL import Image

from wiki_feeder import fetchimage
from wiki_feeder.fetchimage import download, fetch_image
from wiki_feeder.ingest import _backfill_problems, backfill_path_ok
from wiki_feeder.pagetools import PageToolError

PUBLIC = "93.184.216.34"
DEST = "Wiki_Pages/資安/images/某漏洞/攻擊流程.jpg"


def _png(size=(4, 3), exif=False) -> bytes:
    im = Image.new("RGBA", size, (255, 0, 0, 128))
    buf = io.BytesIO()
    if exif:
        e = Image.Exif()
        e[0x010F] = "SomeCamera"
        im.convert("RGB").save(buf, "JPEG", exif=e)
    else:
        im.save(buf, "PNG")
    return buf.getvalue()


def _resolver(table: dict[str, list[str]]):
    def resolve(host, port, type=0):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in table[host]]
    return resolve


def _server(pages: dict[str, tuple[int, str | None, bytes]], seen: list | None = None):
    """假的 GET:(網域, 路徑) → (狀態碼, Location, 內容);記下連到哪個 IP。"""
    def get(host, ip, port, target, deadline):
        if seen is not None:
            seen.append((host, ip, port, target))
        return pages[f"{host}{target}"]
    return get


@pytest.fixture
def repos(tmp_path):
    fwiki, stage, wiki = tmp_path / "FWIKI", tmp_path / "stage", tmp_path / "WIKI"
    for d in (fwiki, stage, wiki):
        (d / "Wiki_Pages").mkdir(parents=True)
    return fwiki, stage, wiki


def test_fetches_an_image_into_the_company_repo_as_jpeg(repos):
    fwiki, stage, wiki = repos
    seen: list = []
    get = _server({"img.example.com/a/b.png?x=1": (200, None, _png())}, seen)
    out = fetch_image(fwiki, stage, wiki, "https://img.example.com/a/b.png?x=1", DEST,
                      get=get, resolve=_resolver({"img.example.com": [PUBLIC]}))
    assert "已放進" in out
    with Image.open(fwiki / DEST) as im:
        assert im.format == "JPEG"
    assert seen == [("img.example.com", PUBLIC, 443, "/a/b.png?x=1")]     # 連的是查過的 IP


def test_exif_is_stripped(repos):
    fwiki, stage, wiki = repos
    get = _server({"img.example.com/p.jpg": (200, None, _png(exif=True))})
    fetch_image(fwiki, stage, wiki, "https://img.example.com/p.jpg", DEST, get=get,
                resolve=_resolver({"img.example.com": [PUBLIC]}))
    with Image.open(fwiki / DEST) as im:
        assert not im.getexif()                                         # 相機、GPS 這類資料不留


def test_writes_into_the_personal_wiki_stage_with_a_full_path(repos):
    fwiki, stage, wiki = repos
    get = _server({"img.example.com/p.png": (200, None, _png())})
    fetch_image(fwiki, stage, wiki, "https://img.example.com/p.png", str(stage / DEST), get=get,
                resolve=_resolver({"img.example.com": [PUBLIC]}))
    assert (stage / DEST).is_file() and not (fwiki / DEST).exists()


@pytest.mark.parametrize("ip", ["127.0.0.1", "192.168.0.1", "10.0.0.5", "100.100.1.1", "169.254.169.254",
                                "::1", "::ffff:10.0.0.1", "fd7a:115c:a1e0::1", "224.0.0.1",
                                "64:ff9b::c0a8:101", "::127.0.0.1", "fec0::1", "2002:c0a8:101::1"])
def test_private_addresses_are_refused(repos, ip):
    """區網、本機、Tailscale(100.64/10、fd7a:115c:a1e0::/48)、雲端中繼資料位址:原件夾帶的網址不能拿來探家裡的網路。"""
    fwiki, stage, wiki = repos
    get = _server({"evil.example.com/x.png": (200, None, _png())})
    with pytest.raises(PageToolError, match="不是公開網路上的位址"):
        fetch_image(fwiki, stage, wiki, "https://evil.example.com/x.png", DEST, get=get,
                    resolve=_resolver({"evil.example.com": [ip]}))
    assert not (fwiki / DEST).exists()


def test_a_host_with_one_private_address_among_public_ones_is_refused(repos):
    fwiki, stage, wiki = repos
    with pytest.raises(PageToolError, match="不是公開網路上的位址"):
        download("https://mixed.example.com/x.png", get=_server({}),
                 resolve=_resolver({"mixed.example.com": [PUBLIC, "192.168.1.1"]}))


def test_redirects_are_checked_again_at_every_hop():
    resolve = _resolver({"a.example.com": [PUBLIC], "b.example.com": [PUBLIC], "inside.example.com": ["192.168.0.10"]})
    ok = _server({"a.example.com/x": (302, "https://b.example.com/y.png", b""),
                  "b.example.com/y.png": (200, None, b"img")})
    assert download("https://a.example.com/x", get=ok, resolve=resolve) == b"img"
    bad = _server({"a.example.com/x": (302, "https://inside.example.com/y.png", b"")})
    with pytest.raises(PageToolError, match="不是公開網路上的位址"):
        download("https://a.example.com/x", get=bad, resolve=resolve)
    plain = _server({"a.example.com/x": (301, "http://b.example.com/y.png", b"")})
    with pytest.raises(PageToolError, match="只收 https"):
        download("https://a.example.com/x", get=plain, resolve=resolve)
    loop = _server({"a.example.com/x": (302, "/x", b"")})
    with pytest.raises(PageToolError, match="轉址超過"):
        download("https://a.example.com/x", get=loop, resolve=resolve)


@pytest.mark.parametrize("url", ["http://img.example.com/x.png", "file:///etc/passwd", "ftp://img.example.com/x",
                                 "https://user:pw" + "@img.example.com/x.png", "https:///x.png"])   # 拆開寫:公開檔案不可有 email 形狀的字串
def test_only_plain_https_urls(url):
    with pytest.raises(PageToolError):
        download(url, get=_server({}), resolve=_resolver({"img.example.com": [PUBLIC]}))


@pytest.mark.parametrize("body", [b"<html>not an image</html>",
                                  b'<svg xmlns="http://www.w3.org/2000/svg"><script>x()</script></svg>', b""])
def test_non_images_are_refused_and_nothing_is_written(repos, body):
    fwiki, stage, wiki = repos
    get = _server({"img.example.com/x.png": (200, None, body)})
    with pytest.raises(PageToolError, match="讀不成圖片"):
        fetch_image(fwiki, stage, wiki, "https://img.example.com/x.png", DEST, get=get,
                    resolve=_resolver({"img.example.com": [PUBLIC]}))
    assert not (fwiki / DEST).exists()


def test_preview_into_the_scratch_folder_first(repos, tmp_path):
    """規則要逐張看過才決定留不留、取描述性檔名;claude 不能刪檔改名,所以先抓到暫存資料夾看。"""
    fwiki, stage, wiki = repos
    scratch = tmp_path / "ingest-tmp"
    scratch.mkdir()
    args = dict(get=_server({"img.example.com/x.png": (200, None, _png())}),
                resolve=_resolver({"img.example.com": [PUBLIC]}), scratch=scratch)
    out = fetch_image(fwiki, stage, wiki, "https://img.example.com/x.png", str(scratch / "看看.jpg"), **args)
    assert (scratch / "看看.jpg").is_file() and str(scratch / "看看.jpg") in out
    assert not any((fwiki / "Wiki_Pages").rglob("*.jpg"))
    for bad in ("看看.png", "sub/看看.jpg", ".hidden.jpg"):
        with pytest.raises(PageToolError):
            fetch_image(fwiki, stage, wiki, "https://img.example.com/x.png", str(scratch / bad), **args)


def test_add_image_keeps_accepting_large_originals(tmp_path):
    """像素上限只套網路抓來的圖:大張掃描的 PNG 原件照樣放得進去。"""
    from wiki_feeder.filetools import add_image
    repo, raw = tmp_path / "FWIKI", tmp_path / "raw"
    (repo / "Wiki_Pages").mkdir(parents=True)
    raw.mkdir()
    (raw / "掃描.png").write_bytes(_png(size=(8000, 6000)))
    assert "已放進" in add_image(repo, [raw], str(raw / "掃描.png"), DEST)


def test_huge_pixel_counts_are_refused(repos):
    """解壓縮炸彈:檔案小、宣稱的像素多,不展開。"""
    fwiki, stage, wiki = repos
    get = _server({"img.example.com/x.png": (200, None, _png(size=(8000, 6000)))})
    with pytest.raises(PageToolError, match="太大"):
        fetch_image(fwiki, stage, wiki, "https://img.example.com/x.png", DEST, get=get,
                    resolve=_resolver({"img.example.com": [PUBLIC]}))


@pytest.mark.parametrize("dest", ["Wiki_Pages/資安/某漏洞.md", "Wiki_Pages/資安/images/某漏洞/x.png",
                                  "tools/x.jpg", "Wiki_Pages/資安/images/有 空格/x.jpg", "../x.jpg"])
def test_destination_must_be_a_page_image_folder_jpg(repos, dest):
    fwiki, stage, wiki = repos
    with pytest.raises(PageToolError):
        fetch_image(fwiki, stage, wiki, "https://img.example.com/x.png", dest,
                    get=_server({"img.example.com/x.png": (200, None, _png())}),
                    resolve=_resolver({"img.example.com": [PUBLIC]}))


def test_never_overwrites(repos):
    fwiki, stage, wiki = repos
    args = dict(get=_server({"img.example.com/x.png": (200, None, _png())}),
                resolve=_resolver({"img.example.com": [PUBLIC]}))
    (fwiki / DEST).parent.mkdir(parents=True)
    (fwiki / DEST).write_bytes(b"old")
    with pytest.raises(PageToolError, match="不覆蓋"):
        fetch_image(fwiki, stage, wiki, "https://img.example.com/x.png", DEST, **args)
    assert (fwiki / DEST).read_bytes() == b"old"
    # 副本只放 .md／.svg 的快照:同名的圖在真的個人庫裡也要擋
    (wiki / DEST).parent.mkdir(parents=True)
    (wiki / DEST).write_bytes(b"real")
    with pytest.raises(PageToolError, match="不覆蓋"):
        fetch_image(fwiki, stage, wiki, "https://img.example.com/x.png", str(stage / DEST), **args)


def test_stage_paths_follow_the_backfill_rules_and_the_real_wiki_is_out_of_reach(repos):
    fwiki, stage, wiki = repos
    args = dict(get=_server({"img.example.com/x.png": (200, None, _png())}),
                resolve=_resolver({"img.example.com": [PUBLIC]}))
    with pytest.raises(PageToolError, match="副本准寫"):
        fetch_image(fwiki, stage, wiki, "https://img.example.com/x.png",
                    str(stage / "Wiki_Pages/知識圖譜/images/圖/x.jpg"), **args)
    with pytest.raises(PageToolError, match="不在"):
        fetch_image(fwiki, stage, wiki, "https://img.example.com/x.png", str(wiki / DEST), **args)
    assert not (wiki / DEST).exists()


def test_pinned_connection_connects_to_the_checked_ip(monkeypatch):
    """查完位址到連線之間 DNS 換答案也沒用:直接連查過的 IP。"""
    seen = []

    def fake_connect(addr, timeout=None):
        seen.append(addr)
        raise OSError("refused")
    monkeypatch.setattr(fetchimage.socket, "create_connection", fake_connect)
    with pytest.raises(PageToolError, match="連不上"):
        fetchimage._https_get("img.example.com", PUBLIC, 443, "/x.png", fetchimage.time.monotonic() + 5)
    assert seen == [(PUBLIC, 443)]


class _Resp:
    def __init__(self, status=200, headers=None, body=b""):
        self.status, self._h, self._body = status, headers or {}, io.BytesIO(body)

    def getheader(self, k):
        return self._h.get(k)

    def read1(self, n):
        return self._body.read(n)


def _fake_conn(monkeypatch, resp):
    class Conn:
        def __init__(self, *a, **k):
            pass

        def request(self, *a, **k):
            pass

        def getresponse(self):
            return resp

        def close(self):
            pass
    monkeypatch.setattr(fetchimage, "_PinnedHTTPS", Conn)


def test_size_limit_by_header_and_by_actual_bytes(monkeypatch):
    monkeypatch.setattr(fetchimage, "IMAGE_FETCH_MAX_BYTES", 1000)
    _fake_conn(monkeypatch, _Resp(headers={"Content-Length": "5000"}))
    with pytest.raises(PageToolError, match="太大"):
        fetchimage._https_get("h", PUBLIC, 443, "/", fetchimage.time.monotonic() + 5)
    _fake_conn(monkeypatch, _Resp(body=b"x" * 5000))                      # 沒給長度、照樣邊讀邊算
    with pytest.raises(PageToolError, match="太大"):
        fetchimage._https_get("h", PUBLIC, 443, "/", fetchimage.time.monotonic() + 5)
    _fake_conn(monkeypatch, _Resp(status=404))
    with pytest.raises(PageToolError, match="404"):
        fetchimage._https_get("h", PUBLIC, 443, "/", fetchimage.time.monotonic() + 5)


# -- 寫回個人庫時程式再驗一次(ingest._backfill_problems)--------------------------------------------

def _jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (4, 3), "red").save(buf, "JPEG")
    return buf.getvalue()


def test_backfill_accepts_new_jpegs_only(repos):
    _, stage, wiki = repos
    assert backfill_path_ok(DEST) and not backfill_path_ok("Wiki_Pages/資安/x.jpg")
    assert not backfill_path_ok("Wiki_Pages/資安/images/某漏洞/x.png")
    (stage / DEST).parent.mkdir(parents=True)
    (stage / DEST).write_bytes(_jpeg())
    changed, problems = _backfill_problems(wiki, stage, {}, ())
    assert DEST in changed and not problems

    fake = "Wiki_Pages/資安/images/某漏洞/假的.jpg"
    (stage / fake).write_bytes(b"<svg onload=x()>")                      # Write 寫得出文字檔,不是圖
    _, problems = _backfill_problems(wiki, stage, {}, ())
    assert any("不是 JPEG" in p for p in problems)
    (stage / fake).unlink()

    (wiki / DEST).parent.mkdir(parents=True)
    (wiki / DEST).write_bytes(_jpeg())                                    # 個人庫已經有同名的圖
    _, problems = _backfill_problems(wiki, stage, {}, ())
    assert any("不覆蓋" in p for p in problems)


def test_slow_headers_are_cut_off_at_the_deadline(monkeypatch):
    """標頭一點一點慢慢送:每次接收都沒逾時,整次還是要在時限內放棄。"""
    ours, theirs = socket.socketpair()

    class Conn:
        sock = ours

        def __init__(self, *a, **k):
            pass

        def request(self, *a, **k):
            pass

        def getresponse(self):
            ours.settimeout(20)
            for _ in range(200):          # 對方一直慢慢送(完全不送的話 Windows 切不醒,等接收逾時)
                theirs.send(b"x")
                if not ours.recv(1):
                    break
                fetchimage.time.sleep(0.05)
            raise fetchimage.http.client.RemoteDisconnected("closed")

        def close(self):
            ours.close()
    monkeypatch.setattr(fetchimage, "_PinnedHTTPS", Conn)
    start = fetchimage.time.monotonic()
    with pytest.raises(PageToolError, match="下載超過"):
        fetchimage._https_get("h", PUBLIC, 443, "/", start + 0.3)
    assert fetchimage.time.monotonic() - start < 10
    theirs.close()


def test_a_download_cut_short_is_not_taken_as_complete(monkeypatch):
    _fake_conn(monkeypatch, _Resp(headers={"Content-Length": "500"}, body=b"x" * 100))
    with pytest.raises(PageToolError, match="斷了"):
        fetchimage._https_get("h", PUBLIC, 443, "/", fetchimage.time.monotonic() + 5)


def test_chunked_reply_ignores_a_wrong_length(monkeypatch):
    r = _Resp(headers={"Content-Length": "500"}, body=b"x" * 100)
    r.chunked = True
    _fake_conn(monkeypatch, r)
    assert fetchimage._https_get("h", PUBLIC, 443, "/", fetchimage.time.monotonic() + 5)[2] == b"x" * 100


def test_malformed_url_is_a_plain_error():
    with pytest.raises(PageToolError, match="看不懂"):
        fetchimage._split("https://[::1")
