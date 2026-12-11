"""Turn a KiCad part into shop searches, and judge what the shops answer.

A shop title is free text, so every offer gets an honest verdict:
  GOOD   the value (or part number) and the package agree
  CHECK  probably right, but something must be verified (the note says what)
  None   not this part
"""

import math
import re
import unicodedata

GOOD, CHECK = "good", "check"

SMD_SIZES = ("0201", "0402", "0603", "0805", "1206", "1210", "1812", "2010", "2512")
PACKAGES = ("TSSOP", "SSOP", "MSOP", "SOIC", "SOP", "SOT-223", "SOT-23", "SOT-89", "TO-220", "TO-92", "TO-252",
            "TO-263", "TO-247", "DIP", "QFN", "QFP", "LQFP", "TQFP", "DO-41", "DO-35", "SMA", "SMB", "SMC")
NOT_BOUGHT = ("TP", "H", "MH", "LOGO", "REF", "G", "FID", "NT", "JP")


class Part:
    """Identical components of the board, bought as one BOM line."""

    def __init__(self, refs, value, footprint, mpn="", description=""):
        self.refs = sorted(refs, key=_natural)
        self.value = value.strip()
        self.footprint = footprint
        self.mpn = mpn.strip()
        self.description = description
        self.kind = _kind(self.refs[0], self.value, footprint)
        self.size = _smd_size(footprint)
        self.package = _package(footprint)
        self.pins = _pins(footprint)

    @property
    def quantity(self):
        return len(self.refs)

    @property
    def key(self):
        return "%s|%s|%s" % (self.value, self.footprint, self.mpn)

    @property
    def connector(self):
        """For connectors and switches the value is a signal name, not what to buy."""
        return self.kind in ("header", "jst", "terminal", "dipswitch", "switch")

    @property
    def title(self):
        extra = {
            "resistor": "resistor",
            "capacitor": "capacitor",
            "led": "LED",
        }.get(self.kind, "")
        names = {"header": "Pin header", "jst": "JST connector", "terminal": "Screw terminal",
                 "dipswitch": "DIP switch", "switch": "Push button"}
        if self.connector:
            return "%s, %d pins" % (names[self.kind], self.pins) if self.pins else names[self.kind]
        words = [self.value.replace("_", " ")]
        if extra and extra.lower() not in self.value.lower():
            words.append(extra)
        if self.size:
            words.append(self.size)
        return " ".join(words)


def _natural(text):
    return [int(piece) if piece.isdigit() else piece for piece in re.split(r"(\d+)", text)]


def prefix(ref):
    return re.match(r"[A-Za-z#]*", ref).group(0).upper()


def is_bought(ref):
    return prefix(ref) not in NOT_BOUGHT


def _kind(ref, value, footprint):
    head, low = prefix(ref), footprint.lower()
    if "encoder" in (value + " " + footprint).lower():
        return "encoder"
    if low.startswith("pinheader") or low.startswith("pinsocket"):
        return "header"
    if low.startswith("jst"):
        return "jst"
    if low.startswith("terminalblock"):
        return "terminal"
    if low.startswith("sw_dip"):
        return "dipswitch"
    if head == "SW":
        return "switch"
    if low.startswith("led") or value.upper() == "LED":
        return "led"
    if head == "R" and parse_ohms(value) is not None:
        return "resistor"
    if head == "C" and parse_farads(value) is not None:
        return "capacitor"
    if head == "L" and re.search(r"\d\s*[unm]?H", value, re.I):
        return "inductor"
    if head in ("Y", "X") and "hz" in value.lower():
        return "crystal"
    return "part"


def _smd_size(footprint):
    match = re.search(r"_(\d{4})_\d{4}Metric", footprint)
    return match.group(1) if match else ""


def _package(footprint):
    upper = footprint.upper()
    for name in PACKAGES:
        match = re.search(r"(?<![A-Z])%s(-\d+)?(?![A-Z])" % re.escape(name), upper)
        if match:
            return match.group(0)
    return ""


def _pins(footprint):
    match = re.search(r"_(\d+)x(\d+)(?!\.?\d*mm)", footprint)
    if match:
        return int(match.group(1)) * int(match.group(2))
    match = re.search(r"SPSTx(\d+)", footprint)
    return int(match.group(1)) if match else 0


def plain(text):
    """Lower case, no accents, "µ" and "Ω" spelled out, decimal comma as a point."""
    text = text.replace("µ", "u").replace("μ", "u").replace("Ω", "ohm").replace("Ω", "ohm")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"(?<=\d),(?=\d)", ".", text)


def _scaled(number, unit, table):
    return float(number) * table[unit]


OHM = {"": 1.0, "r": 1.0, "k": 1e3, "m": 1e6}
FARAD = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3}


def parse_ohms(value):
    """KiCad values: 100, 4.7k, 4k7, 470R, 1M, 0R1."""
    text = value.split()[0] if value.split() else ""
    text = text.replace(",", ".").replace("Ω", "").replace("ohm", "").replace("Ohm", "")
    match = re.fullmatch(r"(\d+)([RrKkM])(\d+)", text)
    if match:
        return _scaled("%s.%s" % (match.group(1), match.group(3)), match.group(2).lower(), OHM)
    match = re.fullmatch(r"(\d+(?:\.\d+)?)([RrKkM]?)", text)
    return _scaled(match.group(1), match.group(2).lower(), OHM) if match else None


def parse_farads(value):
    text = plain(value)
    match = re.match(r"\s*(\d+)([pnu])(\d+)f?\b", text)
    if match:
        return _scaled("%s.%s" % (match.group(1), match.group(3)), match.group(2), FARAD)
    match = re.match(r"\s*(\d+(?:\.\d+)?)\s*([pnum])f?\b", text)
    return _scaled(match.group(1), match.group(2), FARAD) if match else None


def title_ohms(title):
    """Every resistance written in a shop title."""
    found = []
    for a, unit, b in re.findall(r"(?<![\w.])(\d+)([rk])(\d+)(?![\w.])", title):
        found.append(_scaled("%s.%s" % (a, b), unit, OHM))
    for number, unit in re.findall(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(k|m(?=\s*ohm)|r(?![a-z]))(?:\s*ohms?)?(?![\w.])", title):
        found.append(_scaled(number, unit, OHM))
    for number in re.findall(r"(?<![\w.])(\d+(?:\.\d+)?)\s*ohms?\b", title):
        found.append(float(number))
    return found


def title_farads(title):
    found = []
    for a, unit, b in re.findall(r"(?<![\w.])(\d+)([pnu])(\d+)f?(?![\w.])", title):
        found.append(_scaled("%s.%s" % (a, b), unit, FARAD))
    for number, unit in re.findall(r"(?<![\w.])(\d+(?:\.\d+)?)\s*([pnum])f(?![a-z])", title):
        found.append(_scaled(number, unit, FARAD))
    return found


def volts(text):
    return [float(v) for v in re.findall(r"(?<![\w.])(\d+(?:\.\d+)?)\s*v(?:dc)?(?![a-z\d])", plain(text))]


def spell_ohms(ohms):
    for factor, unit in ((1e6, "M"), (1e3, "K")):
        if ohms >= factor:
            return "%g%s" % (ohms / factor, unit)
    return "%g" % ohms


def spell_farads(farads):
    for factor, unit in ((1e-6, "uF"), (1e-9, "nF"), (1e-12, "pF")):
        if farads >= factor * 0.999:
            return "%guF" % (farads / 1e-6) if unit == "uF" else "%g%s" % (round(farads / factor, 3), unit)
    return "%gpF" % (farads / 1e-12)


def part_numbers(value, mpn=""):
    """Likely part numbers in a value: "Pololu_Breakout_A4988" -> A4988, "PCA9685PW" -> PCA9685PW, PCA9685."""
    source = mpn or value
    tokens = [t for t in re.split(r"[\s_/,()]+", source) if re.search(r"\d", t) and re.search(r"[A-Za-z]", t)]
    tokens = [t for t in tokens if not re.fullmatch(r"\d+(\.\d+)?[VvAaWw]", t)]
    if not tokens:
        return []
    best = max(tokens, key=len)
    best = re.sub(r"-[MF]$", "", best)  # XT60-M
    numbers = [best]
    match = re.fullmatch(r"([A-Za-z0-9]*?[A-Za-z]+\d{2,}|\d[A-Za-z]\d{3,})[A-Za-z]{1,3}", best)
    if match:
        numbers.append(match.group(1))
    return numbers


def queries(part):
    """What to type in the shops' search boxes, most precise first."""
    if part.kind == "resistor":
        value = spell_ohms(parse_ohms(part.value))
        # the last two find shops that sell one SMD product for all values
        return ["resistance %s" % value] + (["resistance %s %s" % (value, part.size), "resistance cms"] if part.size else [])
    if part.kind == "capacitor":
        value = spell_farads(parse_farads(part.value))
        return ["condensateur %s" % value] + (["condensateur %s %s" % (value, part.size), "condensateur cms"] if part.size else [])
    if part.kind == "led":
        return ["led smd %s" % part.size] if part.size else ["led 5mm"]
    if part.kind == "header":
        return ["barrette male 2.54", "header male 40 pin"]
    if part.kind == "jst":
        series = re.search(r"JST_([A-Z]+)", part.footprint)
        name = series.group(1) if series else ""
        return ["jst %s" % name, "%s %d pin" % (name, part.pins)]
    if part.kind == "terminal":
        return ["bornier %d" % part.pins, "bornier"]
    if part.kind == "dipswitch":
        return ["dip switch %d" % part.pins, "dip switch"]
    if part.kind == "switch":
        return ["bouton poussoir"]
    if part.kind == "encoder":
        return ["encodeur rotatif", "rotary encoder"]
    if part.kind == "inductor":
        return ["inductance %s" % part.value]
    if part.kind == "crystal":
        return ["quartz %s" % part.value.replace(" ", "")]
    numbers = part_numbers(part.value, part.mpn)
    return numbers or [re.sub(r"[_]+", " ", part.value)]


def pack_size(title):
    """"Lot de 10 NE555" or "10pcs" -> 10."""
    text = plain(title)
    match = re.search(r"\b(?:lot|pack|paquet|jeu|sachet|set)\s+(?:de\s+|of\s+)?(\d+)\b", text)
    if not match:
        match = re.search(r"(?<![\w.])(\d+)\s*(?:pcs|pc\b|pieces|piece|unites|x\s+(?=[a-z]{3}))", text)
    count = int(match.group(1)) if match else 1
    return count if 1 <= count <= 5000 else 1


def _pin_count_ok(title, pins):
    return bool(
        re.search(r"(?<![\w.x])%d\s*(?:p\b|pin|pins|broches?|poles?|positions?|bornes?|voies|points?|ways?)" % pins, title)
        or re.search(r"\b(?:1x|x)\s?%d(?![\w.])" % pins, title)
        or re.search(r"(?<![\w.])%dx\b" % pins, title)
    )


def judge(part, name):
    """Return (verdict, note, parts per purchased item) for a shop title."""
    title = plain(name)
    pack = pack_size(name)
    notes = []

    def reject():
        return None, "", 1

    def has(*words):
        return any(word in title for word in words)

    ranged = bool(re.search(r"\b(?:0201|0402|0603)\s*(?:a|-|to|jusqu.a)\s*(?:1206|1210|2010|2512)\b", title))
    if part.kind in ("resistor", "capacitor") and part.size and has("cms", "smd") and not has("kit", "assortiment"):
        word = "resist" if part.kind == "resistor" else "condensateur"
        values = title_ohms(title) if part.kind == "resistor" else title_farads(title)
        if word in title and not values and (ranged or part.size in title):
            return CHECK, "choose %s and size %s on the shop page" % (part.value, part.size), pack

    if part.kind in ("resistor", "capacitor", "led"):
        if has("kit", "assortiment", "module", "shield", "carte ", "valeurs"):
            return reject()
        if part.size and has("carbone", "film", "bande", "polyester", "mylar", "traversant", "disque", "axial",
                             "radial", "chimique", "electroly", "tantale", "3mm", "5mm", "10mm"):
            return reject()  # leaded parts do not fit a chip footprint
        if part.size and re.search(r"\b1/\d+\s*w|\b[1235]\s*w\b", title) and not has("smd", "cms", part.size):
            return reject()
        if part.size:
            other = [size for size in SMD_SIZES if size != part.size and re.search(r"\b%s\b" % size, title)]
            if other:
                return reject()
            if not re.search(r"\b%s\b" % part.size, title) and not ranged:
                if not has("smd", "cms"):
                    return reject()  # shops write "SMD" or "CMS" when it is one
                notes.append("size %s not written: check it" % part.size)
        elif has("smd", "cms") or any(re.search(r"\b%s\b" % size, title) for size in SMD_SIZES):
            return reject()

    if part.kind == "resistor":
        if not has("resist") or has("variable", "ajustable", "trimmer", "potentio", "thermist", "photo", "reseau",
                                    "shunt", "chauff"):
            return reject()
        if len(set(title_ohms(title))) > 2:  # one product with a list of values
            return reject()
        wanted = parse_ohms(part.value)
        if not any(math.isclose(found, wanted, rel_tol=0.005) for found in title_ohms(title)):
            return reject()

    elif part.kind == "capacitor":
        if not has("condensateur", "capacit", "cap ") or has("variable", "demarrage", "moteur"):
            return reject()
        wanted = parse_farads(part.value)
        if not any(math.isclose(found, wanted, rel_tol=0.01) for found in title_farads(title)):
            return reject()
        needed, offered = volts(part.value), volts(title)
        if needed and offered and max(offered) < needed[0]:
            return reject()
        if needed and not offered:
            notes.append("voltage not written: needs %gV" % needed[0])

    elif part.kind == "led":
        if not re.search(r"\bleds?\b", title) or has("ruban", "strip", "bande", "lampe", "ampoule", "driver", "afficheur",
                                                     "matrice", "ring", "anneau", "projecteur", "bargraph", "support"):
            return reject()
        if not part.size:
            notes.append("check the colour and size")

    elif part.kind == "header":
        if not has("barrette", "header", "pin male", "broche") or has("femelle", "female", "m/f", "stackable", "coude",
                                                                     "90", "module", "cable", "support"):
            return reject()
        if re.search(r"1\s?x\s?40|40\s*(?:pin|broche|p\b)", title) and part.pins <= 40:
            pack = pack * (40 // part.pins)  # a 40-pin strip is cut into several headers
            notes.append("cut from a 40-pin strip")
        elif not _pin_count_ok(title, part.pins):
            return reject()

    elif part.kind in ("jst", "terminal", "dipswitch"):
        word = {"jst": ("jst", "xh2", "xh "), "terminal": ("bornier", "terminal block", "domino"),
                "dipswitch": ("dip",)}[part.kind]
        if not has(*word) or has("module", "shield", "kit"):
            return reject()
        if part.kind == "dipswitch" and not has("switch", "interrupteur"):
            return reject()
        series = re.search(r"JST_([A-Z]+)", part.footprint)
        if series and not re.search(r"\b%s" % series.group(1).lower(), title):
            notes.append("check the series: JST %s" % series.group(1))
        if not _pin_count_ok(title, part.pins):
            return reject()
        if part.kind == "jst" and has("cable", "fil "):
            notes.append("comes with a cable")

    elif part.kind in ("switch", "inductor", "crystal", "encoder"):
        word = {"switch": ("bouton", "switch", "poussoir"), "inductor": ("inductance", "self", "inductor"),
                "crystal": ("quartz", "crystal", "oscillat"),
                "encoder": ("encodeur", "encoder", "rotatif", "rotary")}[part.kind]
        if not has(*word):
            return reject()
        if part.kind == "switch" and has("encodeur", "encoder", "rotatif", "rotary"):
            return reject()
        if part.kind in ("inductor", "crystal") and plain(part.value).replace(" ", "") not in title.replace(" ", ""):
            return reject()
        notes.append("check size and type")

    else:
        # accessories name the part they are for: "heatsink for A4988"
        if re.match(r"\s*(?:dissipateur|radiateur|heatsink|support|adaptateur|cable|boitier pour|ruban|kit)", title):
            return reject()
        if has("dissipateur", "heatsink", "cnc shield", "shield cnc", "d'extension", "d extension", "expansion"):
            return reject()
        for number in part_numbers(part.value, part.mpn):
            if re.search(r"\b(?:pour|for)\s+(?:[\w']+\s+){0,2}?%s" % re.escape(plain(number)), title):
                return reject()
        squeezed = re.sub(r"[^a-z0-9]", "", title)
        numbers = [re.sub(r"[^a-z0-9]", "", plain(n)) for n in part_numbers(part.value, part.mpn)]
        words = [w for w in re.split(r"[\s_]+", plain(part.value)) if len(w) > 2]
        if numbers:
            if not any(n in squeezed for n in numbers):
                return reject()
            if numbers[0] not in squeezed:
                notes.append("check the exact version: %s" % part.value)
        elif not words or not all(w in title for w in words):
            return reject()
        else:
            notes.append("matched by name only")
        module_words = ("module", "carte", "board", "shield", "breakout", "kit")
        chip_words = ("driver", "pilote", "ventilateur", "ecran", "pour arduino", "pour raspberry", "canaux")
        chip_footprint = part.package.split("-")[0] in ("TSSOP", "SSOP", "MSOP", "SOIC", "SOP", "QFN", "QFP", "LQFP", "TQFP")
        module_wanted = re.search(r"module|breakout|mini360|pololu", plain(part.value + " " + part.footprint))
        is_module = has(*module_words) or (chip_footprint and has(*chip_words))
        if not module_wanted and is_module:
            notes.append("this is a module, not the bare part")
        listed = _package(name.upper())
        if part.package and not is_module and listed and listed.split("-")[0] != part.package.split("-")[0]:
            notes.append("shop says %s, your footprint is %s" % (listed, part.package))

    return (CHECK if notes else GOOD), "; ".join(notes), pack


def donors(part):
    """Where else a part you cannot buy may be found: [(shop search words, what to tell, regex the title must match)].

    These are suggestions, never automatic picks: using a module as a donor means taking the part
    off it with a soldering iron or hot air, so the user must decide.
    """
    value = plain(part.value).replace(" ", "").replace("_", "")
    head = prefix(part.refs[0])
    found = []

    def add(words, text, must):
        if not any(words == known[0] for known in found):
            found.append((words, text, must))

    buck = ("LM2596 step-down modules usually carry a 33 uH power inductor, a 3 A Schottky diode and electrolytic "
            "capacitors on the board.")
    if part.kind == "inductor" and re.match(r"33(\.0)?u", value):
        add("module lm2596", buck, "lm2596")
    if re.match(r"(ss34|ss54|sk34|1n5822|1n5824|b340)", value):
        add("module lm2596", buck, "lm2596")
    if re.match(r"(dw01|fs8205|8205)", value):
        add("module tp4056", "TP4056 charger modules carry a DW01 battery protection chip and an 8205 dual MOSFET.", "tp4056")
    if part.kind in ("resistor", "capacitor") and part.size:
        word = "resistances" if part.kind == "resistor" else "condensateurs"
        add("kit assortiment %s cms %s" % (word, part.size),
            "An assortment kit of %s parts holds many values; check that yours is in it." % part.size,
            r"(kit|assortiment).*%s|%s.*(kit|assortiment)" % (part.size, part.size))
    numbers = part_numbers(part.value, part.mpn)
    if part.kind == "part" and numbers and head in ("U", "IC") and not re.search(r"module|breakout|pololu", value):
        add("module %s" % numbers[-1],
            "A module with this chip already soldered on: use the module, or take the chip off it.",
            re.escape(re.sub(r"[^a-z0-9]", "", plain(numbers[-1]))))
    return found


ACCESSORY = ("extension", "support", "boitier", "cable", "adaptateur", "dissipateur", "kit", "shield", "pour ", "for ")


def sort_search(words, offers):
    """Free search: what you asked for first, in stock before the rest, accessories after, then the cheapest."""
    asked = plain(words)
    wanted = asked.split()

    def key(found):
        title = plain(found.offer.name)
        return (not all(word in title for word in wanted),
                STOCK_ORDER[found.offer.stock],
                any(word in title and word not in asked for word in ACCESSORY),
                found.offer.price)

    return sorted(offers, key=key)


class Match:
    def __init__(self, offer, verdict, note, per_item):
        self.offer = offer
        self.verdict = verdict
        self.note = note
        self.per_item = per_item  # how many board parts one purchase covers

    def items(self, needed):
        return int(math.ceil(needed / float(self.per_item)))

    def cost(self, needed):
        return round(self.items(needed) * self.offer.price, 3)


STOCK_ORDER = {True: 0, None: 1, False: 2}  # in stock, not said, out of stock


def quality(found):
    """How well an offer fits, before its price: smaller is better. Availability comes first."""
    note = found.note
    return (STOCK_ORDER[found.offer.stock], found.verdict != GOOD, "module" in note, "not written" in note,
            "on the shop page" in note)


def rank(part, offers, boards=1):
    """The offers that fit, best first: sure before doubtful, in stock before not, then cheapest."""
    matches = []
    for offer in offers:
        verdict, note, per_item = judge(part, offer.name)
        if verdict:
            matches.append(Match(offer, verdict, note, per_item))
    needed = part.quantity * boards
    return sorted(
        matches,
        key=lambda m: quality(m) + (m.cost(needed), m.offer.shop),
    )
