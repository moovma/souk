# Souk — Tunisian parts for your KiCad board

A **KiCad plugin** by [Moovma](https://www.moovma.tn). One button in the PCB Editor: it reads your
board, searches Tunisian electronics shops, and tells you **who sells each part, at what price**,
with photos and links. Then it writes the priced BOM.

## [⬇ Download the installer (Windows)](https://github.com/moovma/souk/releases/latest/download/Install-Souk.cmd)

1. Click the link above.
2. Double-click the downloaded `Install-Souk.cmd`.
   If Windows shows "Windows protected your PC", click **More info > Run anyway**.
3. Close the KiCad **PCB Editor** and open it again. Click the **Souk** button in the top toolbar
   (or **Tools > External Plugins > Souk by Moovma**).

Needs KiCad 9 or 10 (tested on 10.0.1) and an internet connection. Run the installer again to update.

**macOS or Linux:** download [souk.zip](https://github.com/moovma/souk/releases/latest/download/souk.zip),
then in KiCad: **Plugin and Content Manager > Install from File...** (not tested on these systems).

![Souk open inside the KiCad PCB Editor](docs/souk-in-kicad.png)

## How to use it

1. **Open your board and click Souk.** The search starts by itself. The first prices show up in a
   few seconds; a board with 25 different parts takes about a minute the first time. Prices are
   then remembered for 12 hours (**Refresh** asks again).
2. **Say where you are** ("You are in", at the top). Souk remembers it.
3. **Read the list.** For each part Souk makes a **best pick**:
   - first **the right part** (value, package, voltage... read from the product title),
   - then **the lowest price**,
   - and when a closer shop costs only a little more (up to 15 %, or 0.5 TND), **the closest shop**.

   The green line on the right says why it was picked.

   | Colour | Meaning |
   |---|---|
   | Black | The product title matches your part. |
   | Orange | Check something: the reason is written under the price. |
   | Red | Nothing picked: not found, or only modules (you decide). |

4. **Click a part** to see every offer with photos, the shop's city and distance. The parts light
   up on your board. **Double-click** (or click the photo, or **Product page**) to open the product
   on the shop's website. **Use this one** changes the pick; Souk remembers it for that project.
5. **Set "Boards"** (type it, or use − and +). Quantities, packs and totals follow.
6. **Export BOM + order lists.** A `<project>-souk` folder appears next to your project:
   - `<project>-bom.csv` for Excel: references, quantity, part number, shop, price, total, link.
   - `<project>-bom.html`: the BOM with photos, the total, and a card for each shop.
   - `<project>-order-<shop>.html`: **one order list per shop**, with the Moovma logo, to send or
     print. **Copy as a message** puts it in your clipboard for Messenger, WhatsApp or an e-mail;
     **Print or save as PDF** makes a sheet to hand over at the counter.

![Souk window](docs/souk-window.png)

![One order list per shop](docs/order-list.png)

![The exported BOM](docs/bom-report.png)

The **search box** at the top looks up any part, even one that is not on your board.

![Searching any part](docs/search.png)

## Shops

| Shop | Showroom | In the plugin |
|---|---|---|
| [CoThings](https://cothings.net) | Le Bardo, Tunis | prices, photos, stock |
| [Souilah Electronique](https://souilah-electronique.tn) | Tunis | prices, photos, stock |
| [Tuni Smart Innovation](https://tuni-smart-innovation.com) | Ariana | prices, photos, stock |
| [Didactico](https://didactico.tn) | Sfax | prices, photos, stock |
| [Electronic Shop](https://es-online.tn) | Sfax | prices, photos (stock not shown) |
| 2B Trading, SELI | a button opens their search in your browser |

All prices are in Tunisian dinars, **without delivery**. Distances are straight lines from the
centre of your governorate to the showroom written on the shop's website.

## Before you order

- Matching is automatic and reads product **titles**. Open the page and check the value, package
  and voltage, above all for orange lines.
- Some shops sell one product for all SMD resistor or capacitor values: you choose the value on
  their page.
- A shop that does not answer is named at the bottom of the window.

## Tips for better results

- Write the real part name in the **Value** field (`AMS1117-3.3`, not `U_REG`).
- Add a field named `MPN` to a symbol to search by manufacturer part number.
- Parts marked **DNP** or **Exclude from BOM** are left out.

## What leaves your computer

Only search words (part names and values) are sent to the shops listed above, and their product
photos are downloaded. Your design files are never uploaded.

## Add a shop or report a wrong match

Open an [issue](https://github.com/moovma/souk/issues) with the shop's link, or the part's value,
footprint and the product that should have been found. The shops are in
[plugins/shops.py](plugins/shops.py); the matching rules are in [plugins/match.py](plugins/match.py).

Tests, with KiCad's Python: `python tests/test_souk.py` (add `--online` to ask the real shops).

---

Made by [Moovma](https://www.moovma.tn), proudly Tunisian. Souk is not affiliated with KiCad or
with the shops; names, prices and product photos belong to them.
