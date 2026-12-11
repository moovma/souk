"""Where you are and where the shops are, to prefer the closest shop when prices are close."""

import math

# capital of each governorate (latitude, longitude)
GOVERNORATES = {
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

# showroom of each shop, as written on its own website
SHOPS = {
    "CoThings": ("Le Bardo, Tunis", (36.809, 10.134)),
    "Souilah Electronique": ("Tunis", (36.799, 10.180)),
    "Tuni Smart Innovation": ("Ariana", (36.862, 10.195)),
    "Didactico": ("Sfax", (34.740, 10.760)),
    "Electronic Shop": ("Sfax", (34.740, 10.760)),
}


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
