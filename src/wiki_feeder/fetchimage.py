"""攝入時 claude 能用的 fetch-image:把網頁上的一張圖抓下來、轉成 jpg,放進頁面的 images/<頁名>/(使用者 2026-12-13)。

個人 WIKI 規則要網頁剪報「回原網頁比對所有 <img> 補抓」、外部網址的圖一律下載到本地;攝入沒有下載工具,
2026-12-10 一則剪報只能寫成未驗。claude 只給網址與目的地,下載、驗證、寫檔都由程式做(§6.2):
- 只收 https;連線前查網域解析到的位址,區網、本機、Tailscale(100.64/10)這類非公開位址一律擋——原件裡夾帶的
  網址不能拿來探家裡的網路。連線直接連查過的那個 IP(TLS 照網域驗憑證),查完到連線之間 DNS 換答案也沒用;
  轉址每一跳都重查
- 單張上限 IMAGE_FETCH_MAX_BYTES、整次下載有時限;只收 JPEG／PNG／GIF／WebP,用 Pillow 真的解開再重新存成 jpg:
  不是圖就拒收,EXIF(含 GPS)與夾帶的資料也一併去掉
- 目的地跟 add-image 一樣只准 `Wiki_Pages/…/images/<頁名>/<檔名>.jpg`,不覆蓋;或攝入的暫存資料夾裡的 `<檔名>.jpg`
  (先抓來看:兩庫規則要逐張看過才決定留不留、取描述性檔名,而 claude 不能刪檔、改名——抓進庫裡不要的圖留下來就 STOP、
  寫進副本的就被寫回個人庫。看過要用的再抓一次到正式位置;暫存資料夾裡的不能拿去 add-image,那裡的檔 claude 寫得到);個人 WIKI 副本裡的另查真的
  個人庫有沒有同名檔(副本只放 .md 與 .svg 的快照),寫回時程式再驗一次(ingest._backfill_problems)
攝入本來就能用 WebFetch 連任何網站,這個指令沒有多開往外送資料的路。
"""
from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
import threading
import time
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit

from .filetools import _IMAGE_DEST, WEB_IMAGE_FORMATS, to_jpeg
from .i18n import L, N_
from .pagetools import PageToolError, page_path

IMAGE_FETCH_MAX_BYTES = 10 * 1024 * 1024
IMAGE_FETCH_MAX_MB = IMAGE_FETCH_MAX_BYTES // 1024 // 1024
TOO_BIG = N_("檔案太大(超過 {mb} MB),不抓")
IMAGE_FETCH_TIMEOUT = 30          # 秒:整次下載(含轉址)的時限
IMAGE_FETCH_MAX_REDIRECTS = 5
USER_AGENT = "wiki-feeder"


# IPv6 只收全球單播 2000::/3:is_global 放過 NAT64 的 64:ff9b::/96(包著 192.168.x.x)、舊的 ::a.b.c.d 與 fec0::/10
# (2026-12-24 資安審查,Python 3.12);6to4 的 2002::/16 也包著 IPv4,一併不收
V6_UNICAST = ipaddress.ip_network("2000::/3")
V6_6TO4 = ipaddress.ip_network("2002::/16")


def _public_ip(host: str, port: int, resolve=socket.getaddrinfo) -> str:
    """網域解析到的位址全部都要是公開網路上的;回傳要連的那一個。"""
    try:
        infos = resolve(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as e:
        raise PageToolError(L("查不到 {host} 的位址:{e}", host=host, e=e)) from e
    addrs = []
    for info in infos:
        ip = ipaddress.ip_address(str(info[4][0]).split("%")[0])
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if (not ip.is_global or ip.is_multicast
                or (isinstance(ip, ipaddress.IPv6Address) and (ip not in V6_UNICAST or ip in V6_6TO4))):
            raise PageToolError(L("{host} 解析到 {ip},不是公開網路上的位址,不抓", host=host, ip=ip))
        addrs.append(str(ip))
    if not addrs:
        raise PageToolError(L("查不到 {host} 的位址", host=host))
    return addrs[0]


class _PinnedHTTPS(http.client.HTTPSConnection):
    """連到查過的 IP,TLS 的 SNI 與憑證照網域驗。"""

    def __init__(self, host: str, ip: str, port: int, timeout: float):
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
        self._ip = ip

    def connect(self) -> None:
        sock = socket.create_connection((self._ip, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)  # type: ignore[attr-defined]


def _https_get(host: str, ip: str, port: int, target: str, deadline: float,
               accept: str = "image/*") -> tuple[int, str | None, bytes]:
    """一次 GET:回傳 (狀態碼, 轉址的 Location, 內容)。"""
    conn = _PinnedHTTPS(host, ip, port, max(1.0, deadline - time.monotonic()))
    timer = None
    try:
        conn.request("GET", target, headers={"User-Agent": USER_AGENT, "Accept": accept})
        # 逾時是每次接收各算:標頭一個位元組一個位元組慢慢送,getresponse 可以拖很久。時間到就切斷連線。
        # Windows 上對方完全不送時切不醒,要等那一次接收自己逾時:最壞約兩倍時限(2026-12-28 Windows 實測),不會無限等
        timer = threading.Timer(max(0.0, deadline - time.monotonic()), _cut, (getattr(conn, "sock", None),))
        timer.daemon = True
        timer.start()
        resp = conn.getresponse()
        _check_time(deadline)
        if 300 <= resp.status < 400:
            return resp.status, resp.getheader("Location"), b""
        if resp.status != 200:
            raise PageToolError(L("網站回 HTTP {status}", status=resp.status))
        length = resp.getheader("Content-Length")
        if length and length.isdigit() and int(length) > IMAGE_FETCH_MAX_BYTES:
            raise _too_big()
        body = bytearray()
        # read1:有多少給多少。read(n) 會等到湊滿 n 個位元組,一點一點送的伺服器就拖過時限
        while chunk := resp.read1(65536):
            body += chunk
            if len(body) > IMAGE_FETCH_MAX_BYTES:
                raise _too_big()
            _check_time(deadline)
        _check_time(deadline)       # 被切斷的看起來像讀完了
        if length and length.isdigit() and len(body) < int(length) and not getattr(resp, "chunked", False):
            raise PageToolError(L("下載到一半斷了({got}/{want} 位元組)", got=len(body), want=length))
        return resp.status, None, bytes(body)
    except (OSError, ValueError, http.client.HTTPException) as e:
        _check_time(deadline)
        raise PageToolError(L("連不上 {host}:{e}", host=host, e=e)) from e
    finally:
        if timer is not None:
            timer.cancel()
        conn.close()


def _check_time(deadline: float) -> None:
    if time.monotonic() >= deadline:
        raise PageToolError(L("下載超過 {s} 秒,放棄", s=IMAGE_FETCH_TIMEOUT))


def _cut(sock: socket.socket | None) -> None:
    if sock is not None:
        try:
            socket.socket.shutdown(sock, socket.SHUT_RDWR)      # 直接切底層:另一條執行緒正在讀,不碰 TLS 的狀態
        except OSError:
            pass


def _split(url: str) -> tuple[str, int, str]:
    """網址 → (網域, 埠, 要送的路徑)。只收 https、不收帳號密碼。"""
    try:
        parts = urlsplit(url.strip())
    except ValueError as e:
        raise PageToolError(L("網址看不懂:{url}", url=url)) from e
    if parts.scheme.lower() != "https" or not parts.hostname:
        raise PageToolError(L("只收 https:// 開頭的網址:{url}", url=url))
    if parts.username or parts.password:
        raise PageToolError(L("網址裡不可以有帳號密碼"))
    try:
        host = parts.hostname.encode("idna").decode("ascii")
        port = parts.port or 443
    except (UnicodeError, ValueError) as e:
        raise PageToolError(L("網址看不懂:{url}", url=url)) from e
    safe = "/%:@!$&'()*+,;=-._~"
    target = quote(parts.path or "/", safe=safe) + ("?" + quote(parts.query, safe=safe + "?") if parts.query else "")
    return host, port, target


def _too_big() -> PageToolError:
    return PageToolError(L(TOO_BIG, mb=IMAGE_FETCH_MAX_MB))


def download(url: str, get=_https_get, resolve=socket.getaddrinfo) -> bytes:
    deadline = time.monotonic() + IMAGE_FETCH_TIMEOUT
    for _ in range(IMAGE_FETCH_MAX_REDIRECTS + 1):
        host, port, target = _split(url)
        status, location, body = get(host, _public_ip(host, port, resolve), port, target, deadline)
        if location is None:
            if status != 200:
                raise PageToolError(L("網站回 HTTP {status}", status=status))
            return body
        url = urljoin(url, location)   # 轉址:下一圈照樣查 https 與位址
    raise PageToolError(L("轉址超過 {n} 次,放棄", n=IMAGE_FETCH_MAX_REDIRECTS))


def _destination(target: Path, stage: Path | None, wiki: Path | None, dest: str) -> tuple[Path, str, Path | None]:
    """回傳 (寫到哪個庫, 庫裡的相對路徑, 寫回時要查重複的真庫)。副本的要給完整路徑,其他一律算公事庫的。"""
    if stage is not None and Path(dest).is_absolute() and Path(dest).resolve().is_relative_to(stage.resolve()):
        from .ingest import backfill_path_ok
        rel = page_path(stage, dest)
        if not backfill_path_ok(rel):
            raise PageToolError(L("{path} 不是個人 WIKI 副本准寫圖的地方", path=dest))
        return stage, rel, wiki
    return target, page_path(target, dest), None


def fetch_image(target: Path, stage: Path | None, wiki: Path | None, url: str, dest: str,
                get=_https_get, resolve=socket.getaddrinfo, scratch: Path | None = None) -> str:
    d = Path(dest)
    if scratch is not None and d.is_absolute() and d.parent.resolve() == scratch.resolve():
        # 先抓來看(只放暫存資料夾第一層、.jpg;每筆攝入前後清空,不屬於任何庫)
        if not d.name.endswith(".jpg") or d.name.startswith("."):
            raise PageToolError(L("暫存資料夾裡的圖要叫 <檔名>.jpg:{path}", path=dest))
        root, rel, real = scratch, d.name, None
    else:
        root, rel, real = _destination(target, stage, wiki, dest)
    if root != scratch and not _IMAGE_DEST.fullmatch(rel):
        raise PageToolError(L("{path} 不是 Wiki_Pages/<群組>/images/<頁名>/<檔名>.jpg(頁名不得有空格)", path=dest))
    if (root / rel).exists() or (real is not None and (real / rel).exists()):
        raise PageToolError(L("{path} 已經有檔,不覆蓋(換一個檔名)", path=rel))
    data = to_jpeg(download(url, get, resolve), rel.rsplit("/", 1)[-1], WEB_IMAGE_FORMATS)
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    with open(root / rel, "xb") as f:   # x:目的地在這中間冒出來也不覆蓋
        f.write(data)
    return L("已放進 {path}({kb} KB)", path=rel if root == target else str(root / rel), kb=len(data) // 1024)
