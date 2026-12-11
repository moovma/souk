"""Where you are and where the shops are, to prefer the closest shop when prices are close."""

import math
import unicodedata

# capital of each governorate (latitude, longitude), and Mateur first
MATEUR = "Mateur"
GOVERNORATES = {
    MATEUR: (37.040, 9.665),
    "Ariana": (36.862, 10.195),
    "Béja": (36.725, 9.182),
    "Ben Arous": (36.753, 10.219),
    "Bizerte": (37.274, 9.874),
    "Gabès": (33.881, 10.098),
    "Gafsa": (34.425, 8.784),
    "Jendouba": (36.501, 8.780),
    "Kairouan": (35.678, 10.096),
    "Kasserine": (35.168, 8.836),
    "Kébili": (33.705, 8.969),
    "Le Kef": (36.182, 8.714),
    "Mahdia": (35.504, 11.062),
    "Manouba": (36.808, 10.097),
    "Médenine": (33.354, 10.505),
    "Monastir": (35.778, 10.826),
    "Nabeul": (36.456, 10.737),
    "Sfax": (34.740, 10.760),
    "Sidi Bouzid": (35.038, 9.485),
    "Siliana": (36.085, 9.370),
    "Sousse": (35.826, 10.636),
    "Tataouine": (32.929, 10.451),
    "Tozeur": (33.920, 8.134),
    "Tunis": (36.806, 10.181),
    "Zaghouan": (36.402, 10.143),
}

# showroom and phone of each shop, as written on its own website (checked December 2026)
SHOPS = {
    "CoThings": ("Le Bardo, Tunis", (36.809, 10.134)),
    "Souilah Electronique": ("Tunis", (36.799, 10.180)),
    "Tuni Smart Innovation": ("Ariana", (36.862, 10.195)),
    "Didactico": ("Sfax", (34.740, 10.760)),
    "Electronic Shop": ("Sfax", (34.740, 10.760)),
    "2B Trading": ("Sahloul, Sousse", (35.831, 10.591)),
    "SELI": ("Boumhel, Ben Arous", (36.725, 10.300)),
}

# whatsapp: written as WhatsApp on the shop's site; mobile: the shop's order mobile (WhatsApp not stated);
# phone: a landline, calls only
CONTACTS = {
    "Tuni Smart Innovation": {"whatsapp": "21651954443"},
    "Electronic Shop": {"whatsapp": "21694175000"},
    "CoThings": {"mobile": "21629750003"},
    "Didactico": {"mobile": "21654776776"},
    "Souilah Electronique": {"phone": "21671259856"},
    "2B Trading": {"whatsapp": "21658384693"},
    "SELI": {"whatsapp": "21629002608"},
}


def places():
    """Mateur first, then the 24 governorates."""
    def plain(name):
        return unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()

    return [MATEUR] + sorted((name for name in GOVERNORATES if name != MATEUR), key=plain)


def chat_number(shop):
    """A number that can open a WhatsApp chat, or ''."""
    contact = CONTACTS.get(shop, {})
    return contact.get("whatsapp") or contact.get("mobile") or ""


def phone(shop):
    """'+216 51 954 443' for display."""
    contact = CONTACTS.get(shop, {})
    number = contact.get("whatsapp") or contact.get("mobile") or contact.get("phone") or ""
    if len(number) != 11:
        return ""
    return "+216 %s %s %s" % (number[3:5], number[5:8], number[8:])


def whatsapp_link(shop, message):
    import urllib.parse

    number = chat_number(shop)
    return "https://wa.me/%s?text=%s" % (number, urllib.parse.quote(message)) if number else ""


def city(shop):
    return SHOPS.get(shop, ("", None))[0]


def km(place, shop):
    """Straight-line distance from your governorate to the shop, or None if unknown."""
    if place not in GOVERNORATES or shop not in SHOPS:
        return None
    (a, b), (c, d) = GOVERNORATES[place], SHOPS[shop][1]
    a, b, c, d = map(math.radians, (a, b, c, d))
    h = math.sin((c - a) / 2) ** 2 + math.cos(a) * math.cos(c) * math.sin((d - b) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def where(place, shop):
    """'Sfax, 12 km' for the offers list."""
    name, distance = city(shop), km(place, shop)
    if distance is None:
        return name
    return "%s, %s" % (name, "nearby" if distance < 8 else "%d km" % round(distance, -1 if distance > 50 else 0))
