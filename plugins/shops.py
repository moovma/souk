"""The Tunisian shops: how to ask each one, and how to read its answer.

Only public search pages that answer without any login are used. Shops that block automated
visitors are not queried: the window just opens their search in the browser (BROWSE_ONLY).
"""

import gzip
import html
import http.client
import json
import re
import threading
import time
import urllib.parse
import urllib.request

USER_AGENT = "Mozilla/5.0 (compatible; kicad-parts-search/1.0)"
TIMEOUT = 12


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


def _open(scheme, host):
    """One kept-open connection per thread and shop: the name lookup and TLS handshake happen once."""
    pool = _connections.__dict__.setdefault("pool", {})
    connection = pool.get((scheme, host))
    if connection is None:
        kind = http.client.HTTPSConnection if scheme == "https" else http.client.HTTPConnection
        connection = pool[(scheme, host)] = kind(host, timeout=TIMEOUT)
    return connection


def _drop(scheme, host):
    connection = _connections.__dict__.get("pool", {}).pop((scheme, host), None)
    if connection:
        connection.close()


def fetch(url, headers=None, attempts=5):
    """GET with a short retry: some Tunisian domain names answer only on the second try."""
    all_headers = {"User-Agent": USER_AGENT, "Accept-Language": "fr,en;q=0.8", "Accept-Encoding": "gzip"}
    all_headers.update(headers or {})
    url = urllib.parse.quote(url, safe=":/?&=%#[]@!$'()*+,;-._~")
    if urllib.request.getproxies():  # behind a proxy: let urllib deal with it
        request = urllib.request.Request(url, headers=all_headers)
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return _unzip(response.read(), response.headers.get("Content-Encoding"))
    redirects, failures = 0, 0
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
            if failures >= attempts:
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
    def __init__(self, name, base, parallel=4, pause=0.0):
        self.name = name
        self.base = base
        self.parallel = parallel  # requests at once
        self.pause = pause  # seconds between two requests on the same line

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
    WooCommerce("Didactico", "https://didactico.tn", parallel=1, pause=0.5),  # limits quick visitors
    Shopify("CoThings", "https://cothings.net"),
    Shopify("Tuni Smart Innovation", "https://tuni-smart-innovation.com"),
    PrestaShop("Souilah Electronique", "https://souilah-electronique.tn"),
    ElectronicShop("Electronic Shop", "https://es-online.tn"),
]

# these shops ask robots to stay out, so the plugin only opens their search in your browser
BROWSE_ONLY = [
    ("2B Trading", "https://2btrading.tn/recherche?controller=search&s=%s"),
    ("SELI", "https://seli.tn/?s=%s&post_type=product"),
]
