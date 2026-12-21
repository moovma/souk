"""The Tunisian shops: how to ask each one, and how to read its answer.

Only public search pages that answer without any login are used. Shops that block automated
visitors are not queried: the window just opens their search in the browser (BROWSE_ONLY).
"""

import gzip
import html
import http.client
import json
import re
import socket
import threading
import time
import urllib.parse
import urllib.request

USER_AGENT = "Mozilla/5.0 (compatible; kicad-parts-search/1.0)"
TIMEOUT = 8  # seconds; a shop slower than that is skipped for this word


class Busy(IOError):
    """The shop asks us to slow down."""

    def __init__(self, host, wait):
        super().__init__("%s asks to slow down" % host)
        self.wait = wait


class Offer:
    """One product in one shop. Prices are in Tunisian dinars."""

    FIELDS = ("shop", "name", "price", "url", "image", "stock", "ref")

    def __init__(self, shop, name, price, url, image="", stock=None, ref=""):
        self.shop = shop
        self.name = " ".join(html.unescape(name).split())
        self.price = round(float(price), 3)
        self.url = url
        self.image = image
        self.stock = stock  # True, False, or None when the shop does not say
        self.ref = ref or ""

    def to_dict(self):
        return {field: getattr(self, field) for field in self.FIELDS}


_connections = threading.local()
_addresses = {}
_address_locks = {}
_locks_lock = threading.Lock()


def _address(host):
    """Look a name up once per session: on some connections each lookup of a .tn name takes seconds."""
    with _locks_lock:
        lock = _address_locks.setdefault(host, threading.Lock())
    with lock:  # one lookup per shop at a time; shops never wait for each other
        if host not in _addresses:
            for attempt in range(3):
                try:
                    _addresses[host] = socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)[0][4][0]
                    break
                except OSError:
                    if attempt == 2:
                        raise
                    time.sleep(0.3)
        return _addresses[host]


class _Https(http.client.HTTPSConnection):
    """HTTPS to a known address, still checking the certificate of the real name."""

    def connect(self):
        self.sock = socket.create_connection((_address(self.host), self.port), self.timeout)
        self.sock = self._context.wrap_socket(self.sock, server_hostname=self.host)


def _open(scheme, host):
    """One kept-open connection per thread and shop: the name lookup and TLS handshake happen once."""
    pool = _connections.__dict__.setdefault("pool", {})
    connection = pool.get((scheme, host))
    if connection is None:
        kind = _Https if scheme == "https" else http.client.HTTPConnection
        connection = pool[(scheme, host)] = kind(host, timeout=TIMEOUT)
    return connection


def _drop(scheme, host):
    connection = _connections.__dict__.get("pool", {}).pop((scheme, host), None)
    if connection:
        connection.close()


def fetch(url, headers=None, attempts=3, deadline=12):
    """GET with a short retry: some Tunisian domain names answer only on the second try."""
    all_headers = {"User-Agent": USER_AGENT, "Accept-Language": "fr,en;q=0.8", "Accept-Encoding": "gzip"}
    all_headers.update(headers or {})
    url = urllib.parse.quote(url, safe=":/?&=%#[]@!$'()*+,;-._~")
    if urllib.request.getproxies():  # behind a proxy: let urllib deal with it
        request = urllib.request.Request(url, headers=all_headers)
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return _unzip(response.read(), response.headers.get("Content-Encoding"))
    redirects, failures = 0, 0
    start = time.time()
    while True:
        parts = urllib.parse.urlsplit(url)
        try:
            connection = _open(parts.scheme, parts.netloc)
            connection.request("GET", parts.path + ("?" + parts.query if parts.query else ""), headers=all_headers)
            response = connection.getresponse()
            body = response.read()
        except (OSError, http.client.HTTPException):
            _drop(parts.scheme, parts.netloc)
            failures += 1
            if failures >= attempts or time.time() - start > deadline:
                raise
            time.sleep(0.5 * failures)
            continue
        if response.status in (301, 302, 307, 308) and redirects < 4:
            url = urllib.parse.urljoin(url, response.headers.get("Location", ""))
            redirects += 1
            continue
        if response.status == 429:
            retry = response.headers.get("Retry-After", "")
            raise Busy(parts.netloc, int(retry) if retry.isdigit() else 2)
        if response.status != 200:
            raise IOError("%s answered %d" % (parts.netloc, response.status))
        return _unzip(body, response.headers.get("Content-Encoding"))


def _unzip(body, encoding):
    return gzip.decompress(body) if encoding == "gzip" else body


def fetch_json(url, headers=None):
    all_headers = {"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"}
    all_headers.update(headers or {})
    return json.loads(fetch(url, all_headers).decode("utf-8", "replace"))


def quote(query):
    return urllib.parse.quote_plus(query)


class Shop:
    def __init__(self, name, base, parallel=4, per_10s=0):
        self.name = name
        self.base = base
        self.parallel = parallel  # requests at once
        self.per_10s = per_10s  # most requests the shop accepts in 10 seconds (0: no limit)
        self.sent = []
        self.gate = threading.Lock()

    def wait_turn(self):
        """Space the requests so a shop with a limit never has to refuse one."""
        if not self.per_10s:
            return
        with self.gate:
            now = time.time()
            self.sent = [moment for moment in self.sent if now - moment < 10]
            if len(self.sent) >= self.per_10s:
                time.sleep(10 - (now - self.sent[0]) + 0.05)
                self.sent.pop(0)
            self.sent.append(time.time())

    def search(self, query):
        raise NotImplementedError


class WooCommerce(Shop):
    def search(self, query):
        data = fetch_json("%s/wp-json/wc/store/v1/products?search=%s&per_page=20" % (self.base, quote(query)))
        return self.parse(data)

    def parse(self, data):
        offers = []
        for product in data:
            prices = product.get("prices") or {}
            if prices.get("currency_code") != "TND":  # only Tunisian prices belong in the BOM
                continue
            price = int(prices.get("price") or 0) / 10.0 ** int(prices.get("currency_minor_unit", 3))
            images = product.get("images") or []
            offers.append(
                Offer(
                    self.name,
                    product.get("name", ""),
                    price,
                    product.get("permalink", ""),
                    images[0].get("thumbnail", "") if images else "",
                    bool(product.get("is_in_stock")),
                    product.get("sku", ""),
                )
            )
        return offers


def _plain(text):
    import unicodedata

    text = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9.]+", " ", text).strip()


class WooCatalog(WooCommerce):
    """A shop that limits searches: download its catalogue once a day and search it here.

    About 30 requests a day instead of one per part, and every search after that is instant.
    """

    DAY = 24 * 3600
    KEEP = 7 * DAY

    def __init__(self, name, base, folder=None):
        super().__init__(name, base, parallel=1)
        self.folder = folder
        self.lock = threading.Lock()
        self.products = None  # [(plain title, Offer)]
        self.loaded = 0

    def _path(self):
        import os

        if not self.folder:
            from . import search

            self.folder = search.data_folder()
        return os.path.join(self.folder, "catalogue-%s.json" % _plain(self.name).replace(" ", "-"))

    def _download(self):
        offers, page, pages = [], 1, 1
        while page <= pages:
            url = "%s/wp-json/wc/store/v1/products?per_page=100&page=%d" % (self.base, page)
            try:
                data = fetch_json(url)
            except Busy:
                time.sleep(20)  # the shop counts requests per minute
                continue
            offers += self.parse(data)
            pages = 1 if len(data) < 100 else page + 1
            time.sleep(1)  # one page a second: shops block bursts
            page += 1
        return offers

    def _load(self):
        path = self._path()
        try:
            with open(path, encoding="utf-8") as f:
                saved = json.load(f)
        except (OSError, ValueError):
            saved = None
        fresh = saved and time.time() - saved["time"] < self.DAY
        if not fresh:
            try:
                offers = self._download()
                saved = {"time": time.time(), "offers": [offer.to_dict() for offer in offers]}
                with open(path + ".part", "w", encoding="utf-8") as f:
                    json.dump(saved, f)
                import os

                os.replace(path + ".part", path)
            except Exception:
                if not saved or time.time() - saved["time"] > self.KEEP:
                    raise  # an old catalogue is better than none, a very old one is not
        self.products = [(_plain(offer["name"]), Offer(**offer)) for offer in saved["offers"]]
        self.loaded = saved["time"]

    def search(self, query):
        with self.lock:
            if self.products is None or time.time() - self.loaded > self.DAY:
                self._load()
        words = _plain(query).split()
        found = [offer for title, offer in self.products if all(word in title for word in words)]
        return found[:20]


class Shopify(Shop):
    def search(self, query):
        data = fetch_json(
            "%s/search/suggest.json?q=%s&resources[type]=product&resources[limit]=10"
            "&resources[options][unavailable_products]=last" % (self.base, quote(query))
        )
        return self.parse(data)

    def parse(self, data):
        offers = []
        for product in data["resources"]["results"]["products"]:
            image = product.get("image") or ""
            if image:
                image += ("&" if "?" in image else "?") + "width=160&format=jpg"
            offers.append(
                Offer(
                    self.name,
                    product.get("title", ""),
                    product.get("price") or 0,
                    self.base + product.get("url", "").split("?")[0],
                    image,
                    bool(product.get("available")),
                )
            )
        return offers


class PrestaShop(Shop):
    def search(self, query):
        data = fetch_json("%s/recherche?controller=search&s=%s&resultsPerPage=20" % (self.base, quote(query)))
        return self.parse(data)

    def parse(self, data):
        offers = []
        for product in data.get("products") or []:
            cover = product.get("cover") or {}
            image = ((cover.get("bySize") or {}).get("small_default") or {}).get("url", "")
            quantity = product.get("quantity")
            offers.append(
                Offer(
                    self.name,
                    product.get("name", ""),
                    product.get("price_amount") or 0,
                    product.get("url", ""),
                    image,
                    None if quantity is None else int(quantity) > 0,
                    product.get("reference", ""),
                )
            )
        return offers


class ElectronicShop(Shop):
    """es-online.tn answers its own suggestion box with a small piece of HTML."""

    ITEM = re.compile(r'<a href="([^"]+)" class="recommendation-item.*?</a>', re.S)
    IMAGE = re.compile(r'<img src="([^"]+)"')
    NAME = re.compile(r'class="product-name[^"]*">(.*?)</div>', re.S)
    PRICE = re.compile(r"(\d[\d ]*[.,]\d{3})\s*DT")

    def search(self, query):
        data = fetch_json("%s/search/recommendations?search=%s" % (self.base, quote(query)))
        return self.parse(data)

    def parse(self, data):
        offers = []
        for match in self.ITEM.finditer(data.get("data") or ""):
            block = match.group(0)
            name = self.NAME.search(block)
            price = self.PRICE.search(block)
            if not name or not price:
                continue
            image = self.IMAGE.search(block)
            offers.append(
                Offer(
                    self.name,
                    re.sub(r"<[^>]+>", " ", name.group(1)),
                    price.group(1).replace(" ", "").replace(",", "."),
                    html.unescape(match.group(1)),
                    html.unescape(image.group(1)) if image else "",
                )
            )
        return offers


SHOPS = [
    WooCatalog("Didactico", "https://didactico.tn"),  # refuses more than about 20 searches a minute
    Shopify("CoThings", "https://cothings.net"),
    Shopify("Tuni Smart Innovation", "https://tuni-smart-innovation.com"),
    PrestaShop("Souilah Electronique", "https://souilah-electronique.tn"),
    ElectronicShop("Electronic Shop", "https://es-online.tn", parallel=2, per_10s=15),  # refuses quick bursts
    PrestaShop("2B Trading", "https://2btrading.tn"),  # does not say what is in stock
    WooCatalog("SELI", "https://seli.tn"),  # its firewall blocks bursts of searches
]

# shops that cannot be searched by the plugin get a button that opens their search in your browser
BROWSE_ONLY = []
