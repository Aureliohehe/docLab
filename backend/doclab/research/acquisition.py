"""Fetch indexed open-access locations over a pinned, verified TLS connection."""

import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import time
from queue import Empty, Queue
from threading import BoundedSemaphore, Thread, Timer
from urllib.parse import quote, urljoin, urlsplit

from .providers import ARXIV, https_url

PDF_HOSTS = frozenset({
    "arxiv.org", "export.arxiv.org", "aclanthology.org", "proceedings.mlr.press",
    "openaccess.thecvf.com", "www.usenix.org", "jmlr.org", "www.jmlr.org",
    "proceedings.neurips.cc", "papers.neurips.cc", "openreview.net", "europepmc.org",
    "pmc.ncbi.nlm.nih.gov", "www.nature.com", "journals.plos.org", "www.frontiersin.org",
})
MIB = 1024 * 1024
MAX_FILE = 16 * MIB
DNS_SLOT = BoundedSemaphore(1)
TLS = ssl.create_default_context()


class DownloadError(Exception):
    pass


def safe_location(url):
    if not https_url(url):
        return False
    target = urlsplit(url)
    if target.hostname not in PDF_HOSTS or target.username is not None:
        return False
    if target.hostname in {"arxiv.org", "export.arxiv.org"}:
        return bool(re.fullmatch(ARXIV, target.path.removeprefix("/pdf/").removesuffix(".pdf"))
                    and target.path.startswith("/pdf/") and not target.query)
    return bool(target.path) and not target.fragment


def public_addresses(host, timeout):
    if not DNS_SLOT.acquire(timeout=timeout):
        raise DownloadError("地址解析超时")
    result = Queue(maxsize=1)

    def resolve():
        try:
            result.put(socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM))
        except OSError:
            result.put([])
        finally:
            DNS_SLOT.release()

    Thread(target=resolve, daemon=True).start()
    try:
        values = result.get(timeout=timeout)
    except Empty:
        raise DownloadError("地址解析超时") from None
    addresses = list(dict.fromkeys(entry[4][0] for entry in values))
    return validated_addresses(addresses)


def validated_addresses(addresses):
    if not addresses:
        raise DownloadError("无法解析下载地址")
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if (not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local
                or (ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo))):
            raise DownloadError("下载地址未通过网络安全检查")
    return addresses


class PinnedConnection(http.client.HTTPSConnection):
    def __init__(self, host, address, timeout):
        super().__init__(host, timeout=timeout, context=TLS)
        self.address = address

    def connect(self):
        raw = socket.create_connection((self.address, 443), self.timeout)
        try:
            self.sock = TLS.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


def public_https_dns(host, timeout):
    # The deployment may explicitly opt into public DNS for download hosts.
    connection = http.client.HTTPSConnection("1.1.1.1", timeout=timeout, context=TLS)
    try:
        connection.request("GET", "/dns-query?type=A&name=" + quote(host, safe=""),
                           headers={"Accept": "application/dns-json"})
        with connection.getresponse() as response:
            if response.status != 200:
                raise DownloadError("公网 DNS 查询失败")
            data = json.loads(response.read(8192))
        if data.get("Status") != 0:
            raise DownloadError("公网 DNS 未返回有效地址")
        return validated_addresses([record["data"] for record in data.get("Answer", [])
                                    if record.get("type") == 1])
    except (OSError, http.client.HTTPException, ValueError, AttributeError, KeyError, TypeError):
        raise DownloadError("公网 DNS 查询失败") from None
    finally:
        connection.close()


def connect(target, guard):
    host = target.hostname
    resolver = public_https_dns if os.environ.get("DOCLAB_RESEARCH_PUBLIC_DNS") == "1" else public_addresses
    addresses = resolver(host, min(3, guard()))
    for address in addresses[:3]:
        connection = PinnedConnection(host, address, min(4, guard()))
        try:
            connection.connect()
            return connection
        except (OSError, ssl.SSLError):
            connection.close()
    raise DownloadError("无法连接到公开下载地址")


def fetch_pdf(url, output, guard, remaining, consume):
    until = time.monotonic() + 18

    def time_left():
        left = min(guard(), until - time.monotonic())
        if left <= 0:
            raise DownloadError("PDF 下载超时")
        return left

    limit = min(MAX_FILE, remaining)
    for _ in range(4):
        if not safe_location(url):
            raise DownloadError("开放获取位置未通过下载安全策略")
        target = urlsplit(url)
        connection = connect(target, time_left)
        sock = connection.sock

        def interrupt():
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        watchdog = Timer(min(18, time_left()), interrupt)
        watchdog.daemon = True
        watchdog.start()
        try:
            sock.settimeout(min(4, time_left()))
            path = target.path + ("?" + target.query if target.query else "")
            connection.request("GET", path, headers={"Accept": "application/pdf",
                               "Accept-Encoding": "identity", "User-Agent": "NoemaResearch/0.1"})
            with connection.getresponse() as response:
                if response.status in {301, 302, 303, 307, 308} and response.getheader("Location"):
                    url = urljoin(url, response.getheader("Location"))
                    continue
                if response.status != 200:
                    raise DownloadError(f"全文站点返回 HTTP {response.status}")
                mime = response.getheader("Content-Type", "").split(";")[0].strip().lower()
                if mime not in {"application/pdf", "application/octet-stream"}:
                    raise DownloadError("站点返回的文件类型不是 PDF")
                if response.getheader("Content-Encoding", "identity").lower() != "identity":
                    raise DownloadError("下载响应编码不受支持")
                declared = response.getheader("Content-Length", "")
                if declared and (not declared.isdecimal() or int(declared) > limit):
                    raise DownloadError("PDF 超出下载预算")
                size = 0
                prefix = bytearray()
                while size < limit:
                    time_left()
                    # read1 returns as soon as the socket yields data, so the overall deadline is rechecked.
                    block = response.read1(min(64 * 1024, limit - size))
                    if not block:
                        break
                    consume(len(block))
                    size += len(block)
                    if len(prefix) < 5:
                        prefix.extend(block[:5 - len(prefix)])
                        if len(prefix) == 5 and prefix != b"%PDF-":
                            raise DownloadError("下载内容未通过 PDF 文件头检查")
                    output.write(block)
                if size == limit and (not declared or int(declared) != size):
                    raise DownloadError("PDF 超出下载预算")
                if prefix != b"%PDF-" or (declared and int(declared) != size):
                    raise DownloadError("PDF 下载不完整")
                return url
        except (OSError, http.client.HTTPException):
            raise DownloadError("下载连接中断或超时") from None
        finally:
            watchdog.cancel()
            connection.close()
    raise DownloadError("下载地址重定向过多")
