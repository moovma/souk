"""Read the parts from the board and write the priced BOM (CSV for Excel, HTML to look at)."""

import base64
import csv
import html
import math
import os
import re
import time

from . import match

# the two fields Souk writes on each footprint, and reads back when the window opens
FIELD_VENDOR = "Vendor"
FIELD_LINK = "Vendor Link"
FIELD_QTY = "Vendor Qty"  # how many per board, only when the user changed it
REMOVED = "Removed from BOM"

MPN_FIELDS = ("MPN", "Part Number", "PartNumber", "Part_Number", "Manufacturer_Part_Number", "MFR.Part", "LCSC Part")


def dnp_count(board):
    """Parts marked Do Not Populate (or left out of the BOM): Souk does not buy them."""
    import pcbnew

    count = 0
    for footprint in board.GetFootprints():
        if match.is_bought(footprint.GetReference()) and (
                footprint.IsDNP() or footprint.GetAttributes() & pcbnew.FP_EXCLUDE_FROM_BOM):
            count += 1
    return count


def board_state(board):
    """{reference: {"link", "qty", "removed"}} from the fields Souk saved on the board."""
    found = {}
    for footprint in board.GetFootprints():
        try:
            if not footprint.HasField(FIELD_VENDOR):
                continue
            link = footprint.GetFieldText(FIELD_LINK).strip() if footprint.HasField(FIELD_LINK) else ""
            qty = footprint.GetFieldText(FIELD_QTY).strip() if footprint.HasField(FIELD_QTY) else ""
            found[footprint.GetReference()] = {
                "link": link if link.startswith(("https://", "http://")) else "",
                "qty": int(qty) if qty.isdigit() else 0,
                "removed": footprint.GetFieldText(FIELD_VENDOR).strip() == REMOVED,
            }
        except Exception:
            pass
    return found


def _set_field(footprint, name, text):
    """Add or change a hidden field on a footprint (KiCad 9 and 10 name this differently)."""
    import pcbnew

    try:
        footprint.SetField(name, text)
        field = footprint.GetField(name)
    except Exception:
        field = footprint.GetFieldByName(name) if hasattr(footprint, "GetFieldByName") else None
        if field is None:
            field = pcbnew.PCB_FIELD(footprint, footprint.GetNextFieldOrdinal())
            field.SetName(name)
            footprint.AddField(field)
        field.SetText(text)
    field.SetVisible(False)  # it is data, not something to print on the board


def save_fields(board, lines):
    """Write the chosen shop and link on each footprint. Returns how many footprints changed."""
    wanted = {}
    for line in lines:
        offer = line.choice.offer if line.choice else None
        if line.removed:
            values = (REMOVED, "")
        elif offer:
            values = (offer.shop, offer.url)
        else:
            continue
        for ref in line.part.refs:
            wanted[ref] = values + (str(line.per_board) if line.per_board else "",)
    count = 0
    for footprint in board.GetFootprints():
        values = wanted.get(footprint.GetReference())
        if values:
            _set_field(footprint, FIELD_VENDOR, values[0])
            _set_field(footprint, FIELD_LINK, values[1])
            if values[2] or footprint.HasField(FIELD_QTY):
                _set_field(footprint, FIELD_QTY, values[2])
            count += 1
    if count:
        try:
            import pcbnew

            board.SetModified()
            pcbnew.Refresh()
        except Exception:
            pass
    return count


def read_parts(board):
    """Group the components that have to be bought."""
    import pcbnew

    groups = {}
    for footprint in board.GetFootprints():
        ref = footprint.GetReference()
        if not match.is_bought(ref) or footprint.IsDNP():
            continue
        if footprint.GetAttributes() & pcbnew.FP_EXCLUDE_FROM_BOM:
            continue
        fields = footprint.GetFieldsText()
        mpn = next((fields[name] for name in MPN_FIELDS if fields.get(name)), "")
        name = str(footprint.GetFPID().GetLibItemName())
        value = footprint.GetValue()
        # connectors named after their signal (SERVO1, SERVO2...) are one thing to buy
        probe = match.Part([ref], value, name, mpn)
        key = ("" if probe.connector and not mpn else value, name, mpn)
        group = groups.setdefault(key, {"refs": [], "value": value, "description": fields.get("Description", "")})
        group["refs"].append(ref)
    parts = [match.Part(g["refs"], g["value"], name, mpn, g["description"]) for (_, name, mpn), g in groups.items()]
    return sorted(parts, key=lambda p: match._natural(p.refs[0]))


CLOSE_PRICE = 0.15  # a nearer shop wins when it costs at most 15 % more (or 0.5 TND more)


class Line:
    """One BOM line: a part, what the shops offer for it, and the choice."""

    def __init__(self, part):
        self.part = part
        self.matches = []
        self.choice = None
        self.reason = ""
        self.searched = False
        self.custom = ""  # words the user typed to say what the part really is
        self.offers = []  # everything the shops returned, including what did not match
        self.donors = []  # modules that carry the part, found on request
        self.only = ""  # the one shop the user wants to buy from, "" for any
        self.per_board = 0  # how many to buy per board when the user changed it, 0: as many as the board has
        self.removed = False  # left out of the BOM by the user

    def others(self):
        """Products the shops returned that did not pass the matching: the user may still choose one."""
        known = {m.offer.url for m in self.matches}
        loose = [match.Match(o, match.CHECK, "not matched to your part: check it fits", 1)
                 for o in self.offers if o.url not in known and self.sold_by(o.shop)]
        return match.sort_search(self.part.title, loose)

    def sold_by(self, shop):
        return not self.only or shop == self.only

    def manual(self, url):
        """What the user chose by hand, even if the matching would not have shown it."""
        for found in self.donors:
            if found.offer.url == url and self.sold_by(found.offer.shop):
                return found
        for offer in self.offers:
            if offer.url == url and self.sold_by(offer.shop):
                return match.Match(offer, match.CHECK, "chosen by you: check it fits", 1)
        return None

    def set_matches(self, matches, preferred_url="", boards=1, km=None, offers=None):
        """Pick the best offer: in stock, the right part, then the cheapest, then the closest shop."""
        if offers is not None:
            self.offers = offers
        self.matches = matches = [m for m in matches if self.sold_by(m.offer.shop)]
        needed = self.needed(boards)
        # a module is never chosen on its own in place of a bare part: the user can still pick it
        fitting = [m for m in matches if "module, not" not in m.note]
        automatic, self.reason = None, ""
        if fitting:
            cheapest = fitting[0]
            limit = cheapest.cost(needed) + max(CLOSE_PRICE * cheapest.cost(needed), 0.5)
            close = [m for m in fitting if match.quality(m) == match.quality(cheapest) and m.cost(needed) <= limit]
            far = 1e9

            def distance(found):
                value = km(found.offer.shop) if km else None
                return far if value is None else value

            automatic = min(close, key=lambda m: (round(distance(m) / 25), m.cost(needed)))
            extra = automatic.cost(needed) - cheapest.cost(needed)
            if self.only:
                self.reason = "Best pick at %s: the right part at its lowest price" % self.only
            elif automatic is cheapest or extra < 0.0005:
                self.reason = "Best pick: the right part at the lowest price"
                if km and distance(automatic) < far and len({m.offer.shop for m in close}) > 1:
                    self.reason += ", from the closest shop"
            else:
                self.reason = "Best pick: the closest shop, only %.3f TND more than %s" % (extra, cheapest.offer.shop)
        chosen = next((m for m in matches if m.offer.url == preferred_url), None)
        if not chosen and preferred_url:
            chosen = self.manual(preferred_url)
        if chosen:
            self.reason = "Your choice"
        self.choice = chosen or automatic
        self.searched = True

    def needed(self, boards):
        return (self.per_board or self.part.quantity) * boards

    def total(self, boards):
        return self.choice.cost(self.needed(boards)) if self.choice else 0.0


def kept(lines):
    return [line for line in lines if not line.removed]


def totals(lines, boards):
    lines = kept(lines)
    found = [line for line in lines if line.choice]
    per_shop = {}
    for line in found:
        shop = line.choice.offer.shop
        per_shop[shop] = round(per_shop.get(shop, 0) + line.total(boards), 3)
    return {
        "total": round(sum(line.total(boards) for line in found), 3),
        "found": len(found),
        "lines": len(lines),
        "check": len([line for line in found if line.choice.verdict == match.CHECK]),
        "per_shop": per_shop,
    }


HEADER = ["References", "Qty", "Value", "Footprint", "Part number", "Shop", "Product", "Link",
          "Price (TND)", "To buy", "Line total (TND)", "To check"]


def rows(lines, boards):
    for line in lines:
        part, choice = line.part, line.choice
        offer = choice.offer if choice else None
        yield [
            ", ".join(part.refs),
            line.needed(boards),
            part.value,
            part.footprint,
            part.mpn or (offer.ref if offer else ""),
            offer.shop if offer else "",
            offer.name if offer else "not found",
            offer.url if offer else "",
            "%.3f" % offer.price if offer else "",
            choice.items(line.needed(boards)) if choice else "",
            "%.3f" % line.total(boards) if offer else "",
            choice.note if choice else "",
        ]


def _safe(cell):
    """A shop title starting with "=" must not become a formula in Excel."""
    if isinstance(cell, str) and cell[:1] in ("=", "+", "-", "@"):
        return "'" + cell
    return cell


def write_csv(path, lines, boards):
    summary = totals(lines, boards)
    # ";" and a BOM: opens correctly in a French Excel
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(HEADER)
        for row in rows(lines, boards):
            writer.writerow([_safe(cell) for cell in row])
        writer.writerow([])
        writer.writerow(["TOTAL without delivery", "", "", "", "", "", "", "", "", "", "%.3f" % summary["total"]])
    return path


HERE = os.path.dirname(os.path.abspath(__file__))
STYLE = """
body{font:15px/1.5 Manrope,'Segoe UI',Arial,sans-serif;margin:0;color:#000;background:#fff}
.band{background:#000;color:#fff;padding:28px 40px;display:flex;align-items:center;gap:24px}
.band img{height:56px}.band .grow{flex:1}
h1,h2{font-family:'DM Serif Display',Georgia,serif;font-weight:400;letter-spacing:-.04em;line-height:1.05;margin:0}
h1{font-size:40px}h1 em{color:#ccff00}h2{font-size:28px;margin:8px 0 4px}
.label{font:11px 'DM Mono',Consolas,monospace;text-transform:uppercase;letter-spacing:.07em;color:#6b6b6b}
.band .label{color:#9a9a9a}
main{max-width:1100px;margin:0 auto;padding:32px 40px}
table{border-collapse:collapse;width:100%;margin-top:16px}
td,th{border-bottom:1px solid #dedede;padding:10px 8px;text-align:left;vertical-align:top}
th{font:10px 'DM Mono',Consolas,monospace;text-transform:uppercase;letter-spacing:.07em;color:#6b6b6b;font-weight:400}
td.n,th.n{text-align:right;white-space:nowrap}
img.p{width:56px;height:56px;object-fit:contain}small{display:block;color:#6b6b6b}em.c{display:block;color:#a35c00;font-style:normal}
a{color:#000}.missing td{color:#c2251a}
.total{font-family:'DM Serif Display',Georgia,serif;font-size:44px;letter-spacing:-.03em;margin:4px 0 0}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));border-top:1px solid #dedede;border-left:1px solid #dedede;margin:12px 0 28px}
.cards a{display:block;border-right:1px solid #dedede;border-bottom:1px solid #dedede;padding:16px;text-decoration:none}
.cards b{display:block;font-family:'DM Serif Display',Georgia,serif;font-size:22px;font-weight:400}
.pill{display:inline-block;border:1px solid #000;border-radius:9999px;padding:10px 20px;font:11px 'DM Mono',Consolas,monospace;
text-transform:uppercase;letter-spacing:.05em;background:#fff;cursor:pointer;text-decoration:none;color:#000;margin-right:8px}
.pill.acid{background:#ccff00}.fill{border-bottom:1px solid #000;display:inline-block;min-width:240px}
footer{border-top:1px solid #dedede;margin-top:32px;padding-top:16px}
@page{size:A4;margin:12mm}
@media print{.noprint{display:none}.band{-webkit-print-color-adjust:exact;print-color-adjust:exact;padding:18px 24px}main{padding:16px 0;max-width:none}tr{break-inside:avoid}img.p{width:44px;height:44px}}
.pill.wa{background:#1da851;border-color:#1da851;color:#fff}
"""


def _logo():
    """The Moovma logo, inside the page so it travels with the file."""
    with open(os.path.join(HERE, "logo.png"), "rb") as f:
        return "data:image/png;base64," + base64.b64encode(f.read()).decode("ascii")


def _band(title, subtitle):
    return ('<div class="band"><img src="%s" alt="Moovma"><div class="grow"><div class="label">%s</div>'
            '<h1>%s</h1></div><div class="label">Made with Souk by Moovma<br>www.moovma.tn</div></div>'
            % (_logo(), subtitle, title))


FOOTER = ('<footer class="label">Made with Souk by Moovma &middot; <a href="https://www.moovma.tn">www.moovma.tn</a> '
          '&middot; prices copied from the shop websites, without delivery</footer>')


def orders(lines, boards):
    """What to buy in each shop. The same product used by several lines is bought once."""
    by_shop = {}
    for line in lines:
        if not line.choice:
            continue
        offer = line.choice.offer
        items = by_shop.setdefault(offer.shop, {})
        item = items.setdefault(offer.url, {"offer": offer, "share": 0.0, "refs": [], "part": line.part.mpn})
        # parts cut from the same strip or taken from the same pack share it
        item["share"] += line.needed(boards) / float(line.choice.per_item)
        item["refs"] += line.part.refs
    for items in by_shop.values():
        for item in items.values():
            item["count"] = max(1, int(math.ceil(item["share"] - 1e-6)))
    return by_shop


def order_name(project, shop):
    return "%s-order-%s.html" % (project, re.sub(r"[^A-Za-z0-9]+", "-", shop).strip("-").lower())


def write_order(path, project, shop, items):
    e = html.escape
    rows_html, text = [], ["Bonjour, je voudrais commander :"]
    total = 0.0
    for number, item in enumerate(items.values(), 1):
        offer, count = item["offer"], item["count"]
        cost = round(count * offer.price, 3)
        total += cost
        number_text = offer.ref or item["part"]
        image = '<img class="p" src="%s" alt="">' % e(offer.image) if offer.image.startswith("https://") else ""
        rows_html.append(
            '<tr><td>%d</td><td>%s</td><td><a href="%s">%s</a><small>%s</small></td><td class="n">%d</td>'
            '<td class="n">%.3f</td><td class="n"><b>%.3f</b></td></tr>'
            % (number, image, e(offer.url), e(offer.name), e("Ref. " + number_text) if number_text else "",
               count, offer.price, cost))
        text.append("- %d x %s%s (%.3f TND) %s" % (count, offer.name, " [%s]" % number_text if number_text else "",
                                                    offer.price, offer.url))
    text.append("Total : %.3f TND (sans livraison). Merci !" % total)
    from . import places

    where = places.city(shop)
    contact = places.phone(shop)
    chat = places.whatsapp_link(shop, "\n".join(text))
    page = """<!doctype html><html lang="fr"><meta charset="utf-8"><title>Commande %(shop)s</title><style>%(style)s</style>
%(band)s<main>
<div class="label">01 &nbsp; Bon de commande / Order list</div>
<h2>%(shop)s%(where)s</h2>
<p class="label">%(date)s &middot; projet %(project)s%(contact)s</p>
<p class="noprint">%(chat)s<button class="pill" id="copy">Copy as a message</button>
<button class="pill" onclick="print()">Print</button> <span id="done" class="label"></span></p>
<p>Nom : <span class="fill"></span> &nbsp; T&eacute;l&eacute;phone : <span class="fill"></span></p>
<table><tr><th>#</th><th></th><th>Produit</th><th class="n">Qt&eacute;</th><th class="n">Prix TND</th><th class="n">Total TND</th></tr>
%(rows)s</table>
<p class="total">%(total).3f TND</p><p class="label">Total sans livraison &middot; prix du site au %(date)s, &agrave; confirmer</p>
<textarea id="text" hidden>%(text)s</textarea>
%(footer)s</main>
<script>
document.getElementById("copy").onclick = function () {
  navigator.clipboard.writeText(document.getElementById("text").value).then(function () {
    document.getElementById("done").textContent = "Copied: paste it in Messenger, WhatsApp or an e-mail";
  });
};
</script>""" % {
        "style": STYLE, "band": _band("Commande <em>%s</em>" % e(shop), "Souk &middot; order list"),
        "shop": e(shop), "where": e(" (%s)" % where) if where else "", "date": time.strftime("%d/%m/%Y"),
        "project": e(project), "rows": "".join(rows_html),
        "contact": " &middot; t&eacute;l. %s" % e(contact) if contact else "",
        "chat": '<a class="pill wa" href="%s">Send on WhatsApp</a>' % e(chat) if chat else "", "total": total, "text": e("\n".join(text)), "footer": FOOTER,
    }
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)
    return path


def write_html(path, project, lines, boards, sheets=None):
    e = html.escape
    summary = totals(lines, boards)
    body = []
    for line in lines:
        part, choice = line.part, line.choice
        refs = e(", ".join(part.refs))
        if not choice:
            body.append(
                '<tr class="missing"><td></td><td><b>%s</b><small>%s</small></td><td class="n">%d</td>'
                '<td colspan="4">Not found in the shops searched</td></tr>' % (e(part.title), refs, line.needed(boards))
            )
            continue
        offer = choice.offer
        web = offer.url.startswith(("https://", "http://"))
        image = '<img class="p" src="%s" alt="">' % e(offer.image) if offer.image.startswith("https://") else ""
        note = '<em class="c">Check: %s</em>' % e(choice.note) if choice.note else ""
        link = '<a href="%s">%s</a>' % (e(offer.url), e(offer.name)) if web else e(offer.name)
        number = part.mpn or offer.ref
        body.append(
            '<tr><td>%s</td><td><b>%s</b><small>%s</small></td><td class="n">%d</td><td>%s<small>%s%s</small>%s</td>'
            '<td>%s</td><td class="n">%.3f<small>x %d</small></td><td class="n"><b>%.3f</b></td></tr>'
            % (image, e(part.title), refs, line.needed(boards), link,
               e("Part no. %s" % number) if number else "",
               "" if offer.stock is not False else " &middot; OUT OF STOCK", note,
               e(offer.shop), offer.price, choice.items(line.needed(boards)), line.total(boards))
        )
    from . import places

    cards = "".join(
        '<a href="%s"><span class="label">%s</span><b>%s</b>%.3f TND<small>open the order list &rarr;</small></a>'
        % (e((sheets or {}).get(name, "#")), e(places.city(name) or "shop"), e(name), value)
        for name, value in sorted(summary["per_shop"].items(), key=lambda item: -item[1]))
    page = """<!doctype html><meta charset="utf-8"><title>BOM %(project)s</title><style>%(style)s</style>
%(band)s<main>
<div class="label">01 &nbsp; Total</div>
<p class="total">%(total).3f TND</p>
<p class="label" style="margin-bottom:32px">%(date)s &middot; %(boards)d board(s) &middot; %(found)d of %(lines)d parts found &middot; without delivery,
prices change: check on the shop before ordering</p>
<div class="label">02 &nbsp; One order list per shop</div>
<div class="cards">%(cards)s</div>
<div class="label">03 &nbsp; All parts</div>
<table><tr><th></th><th>Part</th><th class="n">Qty</th><th>Product</th><th>Shop</th><th class="n">Price</th><th class="n">Total</th></tr>
%(body)s</table>
%(footer)s</main>
""" % {
        "style": STYLE, "band": _band("BOM <em>%s</em>" % e(project), "Souk &middot; bill of materials"),
        "project": e(project), "date": time.strftime("%d/%m/%Y %H:%M"), "boards": boards,
        "found": summary["found"], "lines": summary["lines"], "total": summary["total"],
        "cards": cards, "body": "".join(body), "footer": FOOTER,
    }
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)
    return path


def export(project_file, lines, boards, pdf_links=False):
    """Write the BOM (CSV + page) and one order list per shop in <project>-souk next to the project.

    Returns (csv, page, {order list page: its PDF path}). pdf_links: the BOM page links to the PDFs.
    """
    if not project_file:
        raise RuntimeError("Save your board first (Ctrl+S).")
    lines = kept(lines)
    project = os.path.splitext(os.path.basename(project_file))[0]
    folder = os.path.join(os.path.dirname(os.path.abspath(project_file)), project + "-souk")
    os.makedirs(folder, exist_ok=True)
    for old in os.listdir(folder):  # order lists of shops no longer used
        if old.startswith(project + "-order-") and old.endswith((".html", ".pdf")):
            os.remove(os.path.join(folder, old))
    sheets, links = {}, {}
    for shop, items in orders(lines, boards).items():
        name = order_name(project, shop)
        page = write_order(os.path.join(folder, name), project, shop, items)
        sheets[page] = page[:-5] + ".pdf"
        links[shop] = name[:-5] + ".pdf" if pdf_links else name
    base = os.path.join(folder, project + "-bom")
    return write_csv(base + ".csv", lines, boards), write_html(base + ".html", project, lines, boards, links), sheets
