"""Ask every shop at the same time, and remember the answers for a few hours."""

import json
import os
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import shops

MAX_AGE = 12 * 3600  # older prices are asked again
KEEP = 7 * 24 * 3600  # but shown at once while the new ones arrive
GIVE_UP = 5  # failures in a row before a shop is left out until the next search


def data_folder():
    root = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".cache")
    folder = os.path.join(root, "moovma-souk")
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError:
        folder = tempfile.gettempdir()
    return folder


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    temporary = path + ".part"
    with open(temporary, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(temporary, path)


class Searcher:
    def __init__(self, shop_list=None, cache_path=None):
        self.shops = shop_list if shop_list is not None else shops.SHOPS
        self.cache_path = cache_path or os.path.join(data_folder(), "prices.json")
        self.cache = load_json(self.cache_path, {})
        self.lock = threading.Lock()
        self.failures = {shop.name: 0 for shop in self.shops}
        # one queue per shop: a slow shop never holds back the others
        self.pools = {shop.name: ThreadPoolExecutor(max_workers=getattr(shop, "parallel", 4)) for shop in self.shops}

    def forget(self):
        with self.lock:
            self.cache = {}

    def retry_all(self):
        self.failures = dict.fromkeys(self.failures, 0)

    def unreachable(self):
        return [name for name, count in self.failures.items() if count >= GIVE_UP]

    def _one(self, shop, query):
        key = "%s|%s" % (shop.name, query.lower())
        with self.lock:
            saved = self.cache.get(key)
        if saved and time.time() - saved["time"] < MAX_AGE:
            return [shops.Offer(**offer) for offer in saved["offers"]]
        if self.failures[shop.name] >= GIVE_UP:  # down today: do not make everyone wait for it
            return []
        for attempt in range(3):
            try:
                if hasattr(shop, "wait_turn"):
                    shop.wait_turn()
                offers = [offer for offer in shop.search(query) if offer.price > 0 and offer.url]
                break
            except shops.Busy as busy:
                if attempt == 2:
                    self.failures[shop.name] += 1
                    return []
                time.sleep(min(busy.wait, 6))
            except Exception:
                self.failures[shop.name] += 1
                return []
        self.failures[shop.name] = 0
        with self.lock:
            self.cache[key] = {"time": time.time(), "offers": [offer.to_dict() for offer in offers]}
        return offers

    def remembered(self, query):
        """Offers saved for these words, however old: shown first, replaced when fresh ones arrive."""
        offers = []
        with self.lock:
            for shop in self.shops:
                saved = self.cache.get("%s|%s" % (shop.name, query.lower()))
                if saved:
                    offers += [shops.Offer(**offer) for offer in saved["offers"]]
        return offers

    def search(self, query, on_shop=None):
        """All offers for one text, from every shop."""
        futures = [self.pools[shop.name].submit(self._one, shop, query) for shop in self.shops]
        found = []
        for future in as_completed(futures):
            offers = future.result()
            found.extend(offers)
            if on_shop:
                on_shop(offers)
        return found

    def search_many(self, jobs, on_update=None, cancelled=lambda: False):
        """jobs: {key: [query, ...]}.

        on_update(key, offers, finished) is called each time a shop answers, so the first
        prices show up at once.
        """
        if on_update:
            for key, queries in jobs.items():
                old = [offer for query in queries for offer in self.remembered(query)]
                if old:
                    on_update(key, old, False)
        asked = {}  # parts that need the same words share one request
        owners = {}
        rounds = max((len(queries) for queries in jobs.values()), default=0)
        # every part's main words go first, the extra words after: all parts get a price early
        for number in range(rounds):
            for key, queries in jobs.items():
                if number >= len(queries):
                    continue
                query = queries[number]
                for shop in self.shops:
                    future = asked.get((shop.name, query.lower()))
                    if future is None:
                        future = asked[(shop.name, query.lower())] = self.pools[shop.name].submit(self._one, shop, query)
                        owners[future] = []
                    owners[future].append(key)
        left = {key: 0 for key in jobs}
        for keys in owners.values():
            for key in keys:
                left[key] += 1
        found = {key: {} for key in jobs}
        for future in as_completed(owners):
            if cancelled():
                for other in owners:
                    other.cancel()
                break
            for key in owners[future]:
                offers = future.result()
                for offer in offers:
                    found[key][offer.url] = offer
                left[key] -= 1
                if on_update and (offers or not left[key]):
                    on_update(key, list(found[key].values()), not left[key])
        self.save()
        return {key: list(offers.values()) for key, offers in found.items()}

    def save(self):
        now = time.time()
        with self.lock:
            self.cache = {k: v for k, v in self.cache.items() if now - v["time"] < KEEP}
            try:
                save_json(self.cache_path, self.cache)
            except OSError:
                pass
