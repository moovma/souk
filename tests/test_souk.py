"""Offline tests. Run with KiCad's Python:  python tests/test_souk.py  (add --online to ask the real shops)."""

import csv
import importlib.util
import os
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "plugins")
spec = importlib.util.spec_from_file_location("souk", os.path.join(ROOT, "__init__.py"), submodule_search_locations=[ROOT])
sys.modules["souk"] = importlib.util.module_from_spec(spec)  # without running __init__: it registers with the editor

from souk import bom, match, places, search, shops  # noqa: E402

R1206 = "R_1206_3216Metric_Pad1.30x1.75mm_HandSolder"
C1206 = "C_1206_3216Metric"


def verdict(part, title):
    return match.judge(part, title)[0]


def test_values():
    assert match.parse_ohms("4k7") == 4700 and match.parse_ohms("100") == 100 and match.parse_ohms("1M") == 1e6
    assert abs(match.parse_farads("100n") - 1e-7) < 1e-12 and abs(match.parse_farads("22u 50V") - 22e-6) < 1e-9
    assert match.spell_farads(match.parse_farads("100n")) == "100nF"
    assert match.part_numbers("Pololu_Breakout_A4988") == ["A4988"]
    assert match.part_numbers("PCA9685PW") == ["PCA9685PW", "PCA9685"]


def test_matching():
    resistor = match.Part(["R1"], "10k", R1206)
    assert verdict(resistor, "Résistance CMS 10K 1206") == match.GOOD
    assert verdict(resistor, "Résistance 10K 1/4W 1% (10 pièces)") is None  # leaded
    assert verdict(resistor, "Résistance CMS 100K 1206") is None
    assert verdict(resistor, "Résistance ajustable 100 ohm, 500 ohm, 1k, 10k") is None
    assert verdict(resistor, "Résistance CMS (SMD), boîtier 0402 à 2512") == match.CHECK

    capacitor = match.Part(["C8"], "470u 50V", "CP_Radial_D10.0mm_P5.00mm")
    assert verdict(capacitor, "CONDENSATEUR RADIAL CHIMIQUE 470uf 50V") == match.GOOD
    assert verdict(capacitor, "Condensateur chimique 470µF 16V") is None
    assert verdict(capacitor, "Condensateur 47uF 50V") is None

    driver = match.Part(["A1"], "Pololu_Breakout_A4988", "Pololu_Breakout-16_15.2x20.3mm")
    assert verdict(driver, "Module driver moteur A4988") == match.GOOD
    assert verdict(driver, "Dissipateur thermique pour A4988 DRV8825") is None
    assert verdict(driver, "Shield d'extension CNC V4 pour A4988 (3 axes)") is None

    chip = match.Part(["U1"], "PCA9685PW", "TSSOP-28_4.4x9.7mm_P0.65mm")
    assert "module" in match.judge(chip, "Pilote de servomoteurs 16 canaux PCA9685")[1]

    header = match.Part(["J%d" % i for i in range(1, 9)], "SERVO", "PinHeader_1x03_P2.54mm_Vertical")
    offer = shops.Offer("Shop", "Barrette mâle 1 x 40 broches 2,54 mm", 0.5, "https://x")
    found = match.rank(header, [offer])[0]
    assert found.cost(header.quantity) == 0.5  # 8 x 3 pins come out of one strip

    pack = match.rank(match.Part(["D1", "D2"], "SS14", "D_SMA"), [shops.Offer("S", "Lot de 10 diodes SS14", 2, "https://y")])[0]
    assert pack.per_item == 10 and pack.cost(12) == 4.0


def test_one_shop():
    part = match.Part(["R1"], "10k", R1206)
    offers = [shops.Offer("A", "R\u00e9sistance CMS 10K 1206", 0.1, "https://a"),
              shops.Offer("B", "R\u00e9sistance CMS 10K 1206", 0.9, "https://b")]
    line = bom.Line(part)
    line.only = "B"
    line.set_matches(match.rank(part, offers), "https://a", offers=offers)  # a choice made in another shop
    assert line.choice.offer.shop == "B" and [m.offer.shop for m in line.matches] == ["B"] and not line.others()
    line.only = "C"
    line.set_matches(match.rank(part, offers), "https://a")
    assert line.choice is None
    line.only = ""
    line.set_matches(match.rank(part, offers), "https://a")
    assert line.choice.offer.shop == "A"


def test_edit_and_board_fields():
    r = match.Part(["R1", "R2"], "10k", R1206)
    d = match.Part(["D1"], "SS14", "D_SMA")
    offers_r = [shops.Offer("A", "R\u00e9sistance CMS 10K 1206", 0.1, "https://a/r")]
    offers_d = [shops.Offer("B", "Diode SS14 SMA", 0.3, "https://b/d")]
    one, two = bom.Line(r), bom.Line(d)
    one.set_matches(match.rank(r, offers_r), offers=offers_r)
    two.set_matches(match.rank(d, offers_d), offers=offers_d)
    assert bom.totals([one, two], 1)["total"] == 0.5  # 2 x 0.1 + 0.3
    one.per_board = 5  # the user wants 5 per board
    assert one.needed(2) == 10 and bom.totals([one, two], 2)["total"] == 1.6
    two.removed = True  # and no diode at all
    summary = bom.totals([one, two], 1)
    assert summary["total"] == 0.5 and summary["lines"] == 1
    folder = tempfile.mkdtemp()
    csv_path, page, sheets = bom.export(os.path.join(folder, "p.kicad_pcb"), [one, two], 1)
    with open(csv_path, encoding="utf-8-sig") as f:
        rows = list(csv.reader(f, delimiter=";"))
    assert len(rows) == 4 and rows[1][1] == "5" and "SS14" not in str(rows) and len(sheets) == 1

    try:
        import pcbnew
    except ImportError:
        return  # only KiCad's own Python has the board API
    board = pcbnew.BOARD()
    for ref, value, name, dnp in (("R1", "4.7k", R1206, False), ("R3", "10k", R1206, False), ("C9", "22u 50V", "CP_Radial_D5.0mm_P2.00mm", True)):
        footprint = pcbnew.FOOTPRINT(board)
        footprint.SetReference(ref)
        footprint.SetValue(value)
        footprint.SetFPID(pcbnew.LIB_ID("", name))
        footprint.SetDNP(dnp)
        board.Add(footprint)
    parts = bom.read_parts(board)
    assert bom.dnp_count(board) == 1 and len(parts) == 2 and not any("C9" in p.refs for p in parts)  # the DNP part is not bought
    lines = [bom.Line(p) for p in parts]
    for line, url in zip(lines, ("https://a/1", "https://b/2")):
        offer = shops.Offer("Shop " + url[-1], "x", 1.0, url)
        line.choice = match.Match(offer, match.GOOD, "", 1)
    lines[1].per_board, lines[0].removed = 7, False
    third = bom.Line(match.Part(["C9"], "22u 50V", "CP_Radial_D5.0mm_P2.00mm"))  # a part the user removed
    third.removed = True
    lines.append(third)
    assert bom.save_fields(board, lines) == sum(len(l.part.refs) for l in lines)
    saved = os.path.join(tempfile.mkdtemp(), "again.kicad_pcb")
    pcbnew.SaveBoard(saved, board)
    state = bom.board_state(pcbnew.LoadBoard(saved))
    one, two = state[lines[0].part.refs[0]], state[lines[1].part.refs[0]]
    assert one["link"] == "https://a/1" and not one["removed"] and one["qty"] == 0
    assert two["link"] == "https://b/2" and two["qty"] == 7
    assert state["C9"]["removed"] and state["C9"]["link"] == ""
    first = next(f for f in pcbnew.LoadBoard(saved).GetFootprints() if f.GetReference() == lines[0].part.refs[0])
    assert first.GetFieldText(bom.FIELD_VENDOR) == "Shop 1" and not first.GetField(bom.FIELD_VENDOR).IsVisible()


def test_shop_answers():
    woo = shops.WooCommerce("W", "https://w").parse(
        [{"name": "NE555 &#8211; DIP", "permalink": "https://w/p", "is_in_stock": True, "sku": "A1",
          "prices": {"price": "1500", "currency_minor_unit": 3, "currency_code": "TND"}, "images": []},
         {"name": "foreign", "prices": {"price": "15000", "currency_minor_unit": 2, "currency_code": "DZD"}}])
    assert len(woo) == 1 and woo[0].price == 1.5 and woo[0].ref == "A1"
    shopify = shops.Shopify("S", "https://s").parse({"resources": {"results": {"products": [
        {"title": "NE555", "price": "0.500", "url": "/products/ne555?_pos=1", "available": True, "image": "https://c/i.webp?v=1"}]}}})
    assert shopify[0].url == "https://s/products/ne555" and shopify[0].image.endswith("&width=160&format=jpg")
    es = shops.ElectronicShop("E", "https://e").parse({"data": '<a href="https://e/produit/x" class="recommendation-item d-flex">'
          '<img src="https://e/i.jpg"><div class="product-name font-weight-bold">LED 1206</div>'
          '<div class="product-price">\xc3 0.050 DT</div></a>'})
    assert es[0].price == 0.05 and es[0].name == "LED 1206" and es[0].stock is None


def test_search_and_export():
    class Fake(shops.Shop):
        asked = 0

        def search(self, query):
            Fake.asked += 1
            return [shops.Offer(self.name, "=Module driver A4988", 6.4, "https://f/a4988", stock=True)]

    folder = tempfile.mkdtemp()
    searcher = search.Searcher([Fake("Fake", "https://f")], os.path.join(folder, "cache.json"))
    seen = []
    searcher.search_many({"a": ["A4988"], "b": ["a4988"]}, lambda key, offers, finished: seen.append((key, finished)))
    assert Fake.asked == 1 and sorted(seen) == [("a", True), ("b", True)]  # one request for both
    searcher.search("A4988")
    assert Fake.asked == 1  # remembered

    line = bom.Line(match.Part(["A1", "A3"], "A4988", "Pololu"))
    line.set_matches(match.rank(line.part, searcher.search("A4988")))
    missing = bom.Line(match.Part(["U9"], "XYZ123", "SOIC-8"))
    csv_path, page, sheets = bom.export(os.path.join(folder, "demo.kicad_pcb"), [line, missing], 3)
    assert os.path.basename(os.path.dirname(csv_path)) == "demo-souk" and len(sheets) == 1
    with open(list(sheets)[0], encoding="utf-8") as f:
        sheet = f.read()
    assert "6 x =Module driver A4988" in sheet and "data:image/png;base64," in sheet  # message text and logo
    with open(csv_path, encoding="utf-8-sig") as f:
        rows = list(csv.reader(f, delimiter=";"))
    assert rows[1][1] == "6" and rows[1][10] == "38.400" and rows[1][6].startswith("'=")
    assert rows[2][6] == "not found" and rows[-1][10] == "38.400"
    with open(page, encoding="utf-8") as f:
        assert "38.400" in f.read()


def test_best_pick():
    part = match.Part(["R1"], "IRF9540", "TO-220-3_Vertical")
    offers = [shops.Offer("Didactico", "IRF9540 Mosfet", 1.0, "https://a"),
              shops.Offer("CoThings", "IRF9540 Mosfet", 1.2, "https://b"),
              shops.Offer("Electronic Shop", "IRF9540 Mosfet", 3.0, "https://c")]
    line = bom.Line(part)
    line.set_matches(match.rank(part, offers))
    assert line.choice.offer.shop == "Didactico"  # no city chosen: cheapest
    line.set_matches(match.rank(part, offers), km=lambda shop: places.km("Tunis", shop))
    assert line.choice.offer.shop == "CoThings" and "closest" in line.reason  # 0.2 TND more, much closer
    line.set_matches(match.rank(part, offers), km=lambda shop: places.km("Sfax", shop))
    assert line.choice.offer.shop == "Didactico" and "lowest price" in line.reason
    far = [shops.Offer("Didactico", "IRF9540 Mosfet", 1.0, "https://a"), shops.Offer("CoThings", "IRF9540", 5.0, "https://b")]
    line.set_matches(match.rank(part, far), km=lambda shop: places.km("Tunis", shop))
    assert line.choice.offer.shop == "Didactico"  # far cheaper wins over close
    assert places.where("Tunis", "CoThings") == "Le Bardo, Tunis, nearby"
    # in stock wins over cheaper and closer
    stock = [shops.Offer("Didactico", "IRF9540 Mosfet", 1.0, "https://a", stock=False),
             shops.Offer("CoThings", "IRF9540 Mosfet", 1.2, "https://b", stock=None),
             shops.Offer("Electronic Shop", "IRF9540 Mosfet", 3.0, "https://c", stock=True)]
    line.set_matches(match.rank(part, stock), km=lambda shop: places.km("Tunis", shop))
    assert line.choice.offer.shop == "Electronic Shop"
    assert places.places()[0] == places.MATEUR and len(places.places()) == 25
    assert places.km("", "CoThings") is None  # location switched off
    found = match.sort_search("esp32 c6", [match.Match(o, match.GOOD, "", 1) for o in (
        shops.Offer("A", "ESP8266 NodeMcu", 15.0, "https://x", stock=True),
        shops.Offer("B", "Carte ESP32-C6 DevKit", 49.0, "https://y", stock=None))])
    assert found[0].offer.shop == "B"  # what you asked for comes before stock
    # a product the matching rejected can still be chosen by hand, and the choice is remembered
    other = shops.Offer("CoThings", "Self 22uH CMS", 0.4, "https://z", stock=True)
    inductor = match.Part(["L1"], "33uH", "L_Taiyo-Yuden_NR-60xx")
    line = bom.Line(inductor)
    line.set_matches(match.rank(inductor, [other]), "", 1, None, [other])
    assert line.choice is None and line.others()[0].offer.url == "https://z"
    line.set_matches(match.rank(inductor, [other]), "https://z", 1, None, [other])
    assert line.choice.offer.url == "https://z" and line.reason == "Your choice"
    # smart suggestions: a 33 uH inductor comes on LM2596 modules; a bare IC may come on a module
    assert match.donors(inductor)[0][0] == "module lm2596"
    chip = match.Part(["U1"], "TP4056", "SOIC-8_3.9x4.9mm")
    assert match.donors(chip)[0][0] == "module TP4056"
    assert not match.donors(match.Part(["J1"], "Conn", "Connector_PinHeader_2.54mm_1x04"))
    encoder = match.Part(["SW2"], "Rotary_Encoder_Switch", "RotaryEncoder_Alps_EC11E")
    assert encoder.kind == "encoder" and match.judge(encoder, "Encodeur rotatif EC11 20 pas")[0] is not None
    assert match.judge(match.Part(["SW1"], "SW_Push", "Button_Switch_THT"), "Encodeur rotatif EC11")[0] is None
    assert places.chat_number("2B Trading") and places.chat_number("SELI")


def test_online():
    searcher = search.Searcher(cache_path=os.path.join(tempfile.mkdtemp(), "cache.json"))
    for shop in searcher.shops:
        offers = []
        for words in ("arduino", "ESP32"):
            offers += searcher._one(shop, words)
        print("%-24s %d offers" % (shop.name, len(offers)))


if __name__ == "__main__":
    test_values()
    test_matching()
    test_one_shop()
    test_edit_and_board_fields()
    test_shop_answers()
    test_search_and_export()
    test_best_pick()
    if "--online" in sys.argv:
        test_online()
    print("OK")
