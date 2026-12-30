"""Open a link a reader supplied and return its text. Only public web pages of a limited size are read."""

from html.parser import HTMLParser
from http.client import HTTPException, HTTPConnection
from ipaddress import ip_address
import re
import socket
import ssl
from threading import Timer
from time import monotonic
from urllib.parse import quote, urljoin, urlsplit
import zlib

MAX_BYTES = 1_500_000
MAX_SECONDS = 12
MAX_REDIRECTS = 4
MAX_TEXT = 7000
# Less than this is a menu, a consent notice or a page that needs JavaScript, not an article.
MIN_TEXT = 100

LINK = re.compile(r"(?:https?://|\bwww\.)[^\s<>\"'“”]+", re.I)

NOT_PUBLIC = "That link doesn’t open a public web page."
BLOCKED = "I couldn’t open that page. The site may not allow it."
UNREADABLE = "I couldn’t find any text to check on that page."


class LinkProblem(Exception):
    """A reason the reader can be shown. It never says what a private address answered."""


def first_link(text):
    found = LINK.search(text)
    if not found:
        return None
    link = found.group().rstrip(".,;:!?…")
    # Keep a closing bracket that belongs to the address, as in Wikipedia links.
    while link.endswith((")", "]")) and link.count(")") + link.count("]") > link.count("(") + link.count("["):
        link = link[:-1]
    return link if link.lower().startswith("http") else "https://" + link


def _public_address(host, port):
    """The address to connect to. Every address of the host must be public, so none can reach our own network."""
    try:
        found = {row[4][0] for row in socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)}
    except (OSError, UnicodeError):
        raise LinkProblem(NOT_PUBLIC) from None
    if not found or any(not ip_address(a).is_global or ip_address(a).is_multicast for a in found):
        raise LinkProblem(NOT_PUBLIC)
    return min(found)


def _tls_context():
    return ssl.create_default_context()


def _request(url, seconds):
    """One request, without following redirects. Returns status, headers and at most MAX_BYTES of body."""
    try:
        parts = urlsplit(url)
        secure = parts.scheme == "https"
        port = parts.port or (443 if secure else 80)
        host = (parts.hostname or "").encode("idna").decode()
    except ValueError:
        raise LinkProblem(NOT_PUBLIC) from None
    if parts.scheme not in ("http", "https") or port not in (80, 443) or parts.username is not None or not host:
        raise LinkProblem(NOT_PUBLIC)
    path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=~-._") + ("?" + quote(parts.query, safe="/%:@!$&'()*+,;=~-._?") if parts.query else "")
    # Connect to the address that was checked. Looking the name up again could give a different one.
    address = _public_address(host, port)
    connection = HTTPConnection(host, port, timeout=seconds)
    sock = None
    timer = None
    try:
        sock = socket.create_connection((address, port), timeout=seconds)
        if secure:
            sock = _tls_context().wrap_socket(sock, server_hostname=host, do_handshake_on_connect=False)
        # A site that sends a byte at a time would never reach the socket timeout.
        timer = Timer(seconds, _hang_up, [sock])
        timer.daemon = True
        timer.start()
        if secure:
            sock.do_handshake()
        connection.sock = sock
        connection.request("GET", path, headers={
            "User-Agent": "Mozilla/5.0 (compatible; LinkReader/1.0)", "Accept": "text/html,text/plain;q=0.8",
            "Accept-Language": "en-IN,en;q=0.8", "Accept-Encoding": "gzip", "Connection": "close"})
        reply = connection.getresponse()
        headers = {name.lower(): value for name, value in reply.getheaders()}
        body = reply.read(MAX_BYTES) if reply.status == 200 and _is_text(headers) else b""
        if headers.get("content-encoding", "").lower() == "gzip" and body:
            # A small compressed file can unpack to an enormous one, so stop at the same limit.
            body = zlib.decompressobj(31).decompress(body, MAX_BYTES)
        return reply.status, headers, body
    except (OSError, HTTPException, zlib.error, ValueError):
        raise LinkProblem(BLOCKED) from None
    finally:
        if timer:
            timer.cancel()
        connection.close()
        if sock:
            sock.close()


def _hang_up(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def _is_text(headers):
    return headers.get("content-type", "text/html").split(";")[0].strip().lower() in ("text/html", "application/xhtml+xml", "text/plain")


class _Page(HTMLParser):
    SKIP = {"script", "style", "noscript", "template", "svg", "nav", "footer", "aside", "form", "button", "select"}
    BLOCKS = {"p", "div", "h1", "h2", "h3", "h4", "li", "blockquote", "td", "section", "article", "br", "title", "main", "header"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta, self.title = {}, ""
        self.blocks, self.article_blocks = [], []
        self.words, self.skipping, self.in_article, self.tag = [], 0, 0, ""

    def end_block(self):
        text = " ".join("".join(self.words).split())
        self.words = []
        if self.tag == "title":
            self.title = self.title or text
        # Menus and buttons are short. Sentences are not.
        elif len(text) >= 40 or (self.tag == "h1" and text):
            (self.article_blocks if self.in_article else self.blocks).append(text)

    def handle_starttag(self, tag, attrs):
        if tag == "meta":
            values = {k: v or "" for k, v in attrs}
            name = (values.get("property") or values.get("name") or "").lower()
            self.meta.setdefault(name, " ".join(values.get("content", "").split()))
        if tag in self.SKIP:
            self.skipping += 1
        if tag in self.BLOCKS:
            self.end_block()
            self.tag = tag
            self.in_article += tag == "article"

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skipping = max(0, self.skipping - 1)
        if tag in self.BLOCKS:
            self.end_block()
            self.tag = ""
            self.in_article = max(0, self.in_article - (tag == "article"))

    def handle_data(self, data):
        if not self.skipping:
            self.words.append(data)


def _page_text(headers, body):
    charset = re.search(r"charset=[\"']?([\w-]+)", headers.get("content-type", "")) or \
        re.search(r"charset=[\"']?([\w-]+)", body[:2048].decode("ascii", "ignore"))
    try:
        text = body.decode(charset.group(1) if charset else "utf-8", "replace")
    except LookupError:
        text = body.decode("utf-8", "replace")
    if headers.get("content-type", "").lower().startswith("text/plain"):
        return {"title": "", "description": "", "published": "", "text": text[:MAX_TEXT]}
    page = _Page()
    page.feed(text)
    page.close()
    page.end_block()
    blocks = page.article_blocks if sum(map(len, page.article_blocks)) >= 400 else page.blocks + page.article_blocks
    return {
        "title": (page.meta.get("og:title") or page.title)[:300],
        "description": (page.meta.get("og:description") or page.meta.get("description", ""))[:600],
        "published": page.meta.get("article:published_time", "")[:40],
        "text": "\n".join(dict.fromkeys(blocks))[:MAX_TEXT],
    }


def read_link(url):
    """Title, description, date and text of a public page, or a LinkProblem to show the reader."""
    deadline = monotonic() + MAX_SECONDS
    for _ in range(MAX_REDIRECTS + 1):
        seconds = deadline - monotonic()
        if seconds <= 0:
            raise LinkProblem(BLOCKED)
        status, headers, body = _request(url, seconds)
        if status in (301, 302, 303, 307, 308) and headers.get("location"):
            try:
                url = urljoin(url, headers["location"])
            except ValueError:
                raise LinkProblem(BLOCKED) from None
            continue
        if status != 200:
            raise LinkProblem(BLOCKED)
        if not _is_text(headers):
            raise LinkProblem(UNREADABLE)
        page = _page_text(headers, body)
        if len(page["description"]) + len(page["text"]) < MIN_TEXT:
            raise LinkProblem(UNREADABLE)
        return page | {"site": urlsplit(url).hostname.removeprefix("www.")}
    raise LinkProblem(BLOCKED)
