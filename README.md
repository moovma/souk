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

1. **Open your board and click Souk.** The search starts by itself and prices appear part by part,
   most of them within a few seconds. Prices are remembered for 12 hours (**Refresh** asks again).
2. **Read the list.** For each part Souk makes a **best pick**:
   - first **in stock** (then "ask the shop", then out of stock),
   - then **the right part** (value, package, voltage... read from the product title),
   - then **the lowest price**.
3. **Nearest shop (optional).** Switch **Nearest shop** on and choose where you are: Mateur, or one
   of the 24 governorates. A closer shop then wins when it costs only a little more (up to 15 %, or
   0.5 TND). Switched off, distance is ignored.
4. **Click a part.** Every offer is shown as a card: photo, shop, city, distance, a coloured stock
   label, price and what you would pay. On each card:
   - **Page** (or a click on the photo or the name) opens the product on the shop's website,
   - **WhatsApp** opens a chat with the shop, with the product already written in the message
     (Souilah Electronique has a landline only: the button copies its number),
   - **Use** puts that product in your BOM; Souk remembers it for that project.

   The chips above the cards show **All shops** or one shop at a time. The parts also light up
   on your board.
5. **Set "Boards"** (type it, or use − and +). Quantities, packs and totals follow.
6. **Export BOM + PDF.** A `<project>-souk` folder opens next to your project:
   - `<project>-bom.csv` for Excel: references, quantity, part number, shop, price, total, link.
   - `<project>-bom.html`: the BOM with photos, the total, and a link to each shop's order list.
   - `<project>-order-<shop>.pdf`: **one PDF per shop** with the Moovma logo, the parts bought
     there, quantities and prices, to send or print. Made with Edge or Chrome, already on most
     computers; without them you get the same list as a web page.
   - `<project>-order-<shop>.html`: the same list with **Send on WhatsApp** and **Copy as a message**.

![Souk window](docs/souk-window.png)

![One order list per shop](docs/order-list.png)

![The exported BOM](docs/bom-report.png)

The **search box** at the top looks up any part, even one that is not on your board. Results show
up shop by shop as they arrive.

![Searching any part](docs/search.png)

## Shops

| Shop | Showroom | Contact in the plugin | Prices |
|---|---|---|---|
| [CoThings](https://cothings.net) | Le Bardo, Tunis | WhatsApp to their mobile, 29 750 003 | prices, photos, stock |
| [Souilah Electronique](https://souilah-electronique.tn) | Tunis | landline 71 259 856 | prices, photos, stock |
| [Tuni Smart Innovation](https://tuni-smart-innovation.com) | Ariana | WhatsApp 51 954 443 | prices, photos, stock |
| [Didactico](https://didactico.tn) | Sfax | WhatsApp to their order mobile, 54 776 776 | prices, photos, stock |
| [Electronic Shop](https://es-online.tn) | Sfax | WhatsApp 94 175 000 | prices, photos (stock not shown) |
| 2B Trading, SELI | | | a button opens their search in your browser |

Numbers are the ones written on each shop's website. Tuni Smart Innovation and Electronic Shop give
them as WhatsApp numbers; for CoThings and Didactico it is their shop mobile.

All prices are in Tunisian dinars, **without delivery**. Distances are straight lines from the
centre of your city to the showroom written on the shop's website.

### Speed

Searches to all shops run at the same time, with connections kept open. Didactico refuses many
quick searches, so Souk downloads its catalogue once a day (about a minute the first time) and
then searches it instantly. Electronic Shop is asked at a steady pace for the same reason, so its
prices can arrive last.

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

## Fonts

The window uses DM Serif Display, Manrope and DM Mono, the fonts of www.moovma.tn, shipped in
[plugins/fonts](plugins/fonts) under the SIL Open Font License ([OFL.txt](plugins/fonts/OFL.txt)).

