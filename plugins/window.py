"""The Souk window: your board's parts on the left, what the shops sell on the right."""

import os
import threading
import webbrowser

import wx

from . import bom, match, places, search, shops, ui

TITLE = "Souk by Moovma"
HERE = os.path.dirname(os.path.abspath(__file__))
SITE_URL = "https://www.moovma.tn"
THUMB = 40
MAX_BOARDS = 10000

_window = None


def money(value):
    return "%.3f" % value


class Table(wx.ListCtrl):
    """A list with a small picture in front of every row."""

    def __init__(self, parent, columns, pictures):
        super().__init__(parent, style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.BORDER_NONE)
        self.pictures = pictures
        self.SetFont(ui.font("sans", 10))
        self.size = self.FromDIP(THUMB)
        self.images = wx.ImageList(self.size, self.size)
        self.AssignImageList(self.images, wx.IMAGE_LIST_SMALL)
        self.blank = self.images.Add(self._blank())
        self.indexes = {}
        for number, (title, width, align) in enumerate(columns):
            self.InsertColumn(number, title, align, self.FromDIP(width))
        self.others = sum(self.FromDIP(width) for _, width, _ in columns[1:])
        self.Bind(wx.EVT_SIZE, self.stretch)

    def stretch(self, event):
        """The first column takes the room the others leave."""
        event.Skip()
        room = self.GetClientSize().width - self.others - self.FromDIP(4)
        self.SetColumnWidth(0, max(self.FromDIP(160), room))

    def _blank(self):
        bitmap = wx.Bitmap(self.size, self.size)
        dc = wx.MemoryDC(bitmap)
        dc.SetBackground(wx.Brush(ui.PAGE))
        dc.Clear()
        mark = ui.icon(self, "chip", 22, ui.MUTED)
        dc.DrawBitmap(mark, (self.size - mark.GetWidth()) // 2, (self.size - mark.GetHeight()) // 2, True)
        dc.SelectObject(wx.NullBitmap)
        return bitmap

    def picture(self, row, url, again):
        """Put the photo of url on a row; again() repaints once it is downloaded."""
        index = self.indexes.get(url)
        if index is None:
            image = self.pictures.get(url, again)
            if image is None:
                index = self.blank
            else:
                index = self.indexes[url] = self.images.Add(ui.square(image, self.size))
        self.SetItemImage(row, index)


class SoukWindow(wx.Dialog):
    def __init__(self, board, parent=None):
        style = wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER | wx.MAXIMIZE_BOX
        super().__init__(parent, title=TITLE, style=style)
        self.board = None
        self.lines = []
        self.selected = None  # the Line shown on the right, None during a free search
        self.offers = []  # matches shown on the right
        self.free = []
        self.clicked = ""  # the offer the user clicked, kept selected while results arrive
        self.painting = False
        self.generation = 0
        self.free_generation = 0
        self.searching = False
        self.searcher = search.Searcher()
        self.pictures = ui.Pictures()
        self.choices_path = os.path.join(search.data_folder(), "choices.json")
        self.choices = search.load_json(self.choices_path, {})
        self.settings_path = os.path.join(search.data_folder(), "settings.json")
        self.settings = search.load_json(self.settings_path, {})
        self.SetBackgroundColour(ui.WHITE)
        self.SetFont(ui.font("sans", 10))
        self.SetIcon(wx.Icon(os.path.join(HERE, "icon.png"), wx.BITMAP_TYPE_PNG))

        root = wx.BoxSizer(wx.VERTICAL)
        root.Add(self._header(), 0, wx.EXPAND)
        root.Add(self._toolbar(), 0, wx.EXPAND)
        root.Add(self._line(), 0, wx.EXPAND)
        middle = wx.BoxSizer(wx.HORIZONTAL)
        middle.Add(self._parts_side(), 5, wx.EXPAND | wx.ALL, self.FromDIP(14))
        middle.Add(self._line(vertical=True), 0, wx.EXPAND)
        middle.Add(self._offers_side(), 6, wx.EXPAND | wx.ALL, self.FromDIP(14))
        root.Add(middle, 1, wx.EXPAND)
        root.Add(self._footer(), 0, wx.EXPAND)
        self.SetSizer(root)

        screen = wx.Display().GetClientArea()
        self.SetSize((min(self.FromDIP(1180), screen.width - 40), min(self.FromDIP(760), screen.height - 60)))
        self.SetMinSize((self.FromDIP(940), self.FromDIP(540)))
        self.Bind(wx.EVT_CLOSE, self.on_close)

    # layout, in the style of www.moovma.tn: black and white bands, acid green for the main action

    def _line(self, vertical=False):
        line = ui.panel(self, ui.LINE)
        line.SetMinSize((1, -1) if vertical else (-1, 1))
        return line

    def _header(self):
        header = ui.panel(self, ui.BLACK)
        row = wx.BoxSizer(wx.HORIZONTAL)
        words = wx.BoxSizer(wx.VERTICAL)
        title = wx.BoxSizer(wx.HORIZONTAL)
        title.Add(ui.text(header, "Souk", 26, colour=ui.WHITE, kind="serif"))
        title.Add(ui.text(header, ".", 26, colour=ui.ACID, kind="serif"))
        words.Add(title)
        words.Add(ui.label(header, "Tunisian parts  /  right part, best price, closest shop", colour=ui.SOFT))
        row.Add(words, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT | wx.TOP | wx.BOTTOM, self.FromDIP(16))
        row.AddStretchSpacer()
        kicad = ui.kicad_logo(self.FromDIP(34))
        if kicad:
            row.Add(ui.label(header, "for", colour=ui.SOFT), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, self.FromDIP(10))
            picture = wx.StaticBitmap(header, bitmap=kicad)
            picture.SetToolTip("A plugin for KiCad")
            row.Add(picture, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, self.FromDIP(24))
        row.Add(ui.label(header, "made by", colour=ui.SOFT), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, self.FromDIP(10))
        image = wx.Image(os.path.join(HERE, "logo.png"), wx.BITMAP_TYPE_PNG)
        height = self.FromDIP(50)
        image.Rescale(int(image.GetWidth() * height / float(image.GetHeight())), height, wx.IMAGE_QUALITY_HIGH)
        logo = wx.StaticBitmap(header, bitmap=wx.Bitmap(image))
        logo.SetCursor(wx.Cursor(wx.CURSOR_HAND))
        logo.SetToolTip("Visit www.moovma.tn")
        logo.Bind(wx.EVT_LEFT_UP, lambda event: webbrowser.open(SITE_URL))
        row.Add(logo, 0, wx.ALIGN_CENTER_VERTICAL | wx.ALL, self.FromDIP(12))
        header.SetSizer(row)
        return header

    def _toolbar(self):
        bar = ui.panel(self)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.query = wx.SearchCtrl(bar, style=wx.TE_PROCESS_ENTER, size=(-1, self.FromDIP(34)))
        self.query.SetFont(ui.font("sans", 11))
        self.query.SetDescriptiveText("Search any part in Tunisia: ESP32, LM7805, relais...  then Enter")
        self.query.ShowCancelButton(True)
        row.Add(self.query, 1, wx.ALIGN_CENTER_VERTICAL)

        row.Add(ui.label(bar, "You are in"), 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT | wx.RIGHT, self.FromDIP(14))
        self.place = wx.Choice(bar, choices=["Choose your city"] + sorted(places.GOVERNORATES))
        self.place.SetFont(ui.font("sans", 10))
        self.place.SetToolTip("Souk prefers the shop closest to you when prices are close")
        self.place.SetStringSelection(self.settings.get("place", "")) or self.place.SetSelection(0)
        row.Add(self.place, 0, wx.ALIGN_CENTER_VERTICAL)

        row.Add(ui.label(bar, "Boards"), 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT | wx.RIGHT, self.FromDIP(14))
        self.minus = ui.button(bar, "", "minus", "One board less")
        self.plus = ui.button(bar, "", "plus", "One board more")
        self.boards = wx.TextCtrl(bar, value="1", style=wx.TE_CENTRE, size=(self.FromDIP(56), -1))
        self.boards.SetFont(ui.font("sans", 11, bold=True))
        self.boards.SetMaxLength(len(str(MAX_BOARDS)))
        row.Add(self.minus, 0, wx.ALIGN_CENTER_VERTICAL)
        row.Add(self.boards, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT | wx.RIGHT, self.FromDIP(4))
        row.Add(self.plus, 0, wx.ALIGN_CENTER_VERTICAL)
        self.refresh_button = ui.button(bar, "Refresh", "refresh", "Ask the shops for today's prices")
        row.Add(self.refresh_button, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, self.FromDIP(14))
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(row, 0, wx.EXPAND | wx.ALL, self.FromDIP(14))
        bar.SetSizer(outer)

        self.query.Bind(wx.EVT_TEXT_ENTER, self.on_search)
        self.query.Bind(wx.EVT_SEARCHCTRL_SEARCH_BTN, self.on_search)
        self.query.Bind(wx.EVT_SEARCHCTRL_CANCEL_BTN, lambda event: self.back_to_board())
        self.place.Bind(wx.EVT_CHOICE, self.on_place)
        self.minus.Bind(wx.EVT_BUTTON, lambda event: self.set_boards(self.get_boards() - 1))
        self.plus.Bind(wx.EVT_BUTTON, lambda event: self.set_boards(self.get_boards() + 1))
        self.boards.Bind(wx.EVT_TEXT, self.on_boards_typed)
        self.refresh_button.Bind(wx.EVT_BUTTON, lambda event: self.start_search(fresh=True))
        return bar

    def _parts_side(self):
        box = wx.BoxSizer(wx.VERTICAL)
        box.Add(ui.label(self, "Your board", "01"), 0, wx.BOTTOM, self.FromDIP(8))
        self.parts = Table(
            self,
            [("Part", 220, wx.LIST_FORMAT_LEFT), ("Qty", 42, wx.LIST_FORMAT_RIGHT),
             ("Best pick", 112, wx.LIST_FORMAT_LEFT), ("TND", 70, wx.LIST_FORMAT_RIGHT)],
            self.pictures,
        )
        self.parts.Bind(wx.EVT_LIST_ITEM_SELECTED, self.on_part)
        self.parts.Bind(wx.EVT_LIST_ITEM_ACTIVATED, lambda event: self.open_page(self.lines[event.GetIndex()].choice))
        box.Add(self.parts, 1, wx.EXPAND)
        box.Add(ui.label(self, "Click: all offers and where it is on the board.  Double-click: open the product page"),
                0, wx.TOP, self.FromDIP(8))
        return box

    def _offers_side(self):
        box = wx.BoxSizer(wx.VERTICAL)
        box.Add(ui.label(self, "Where to buy it", "02"), 0, wx.BOTTOM, self.FromDIP(8))
        top = wx.BoxSizer(wx.HORIZONTAL)
        self.preview = wx.StaticBitmap(self, size=(self.FromDIP(130), self.FromDIP(130)))
        self.preview.SetCursor(wx.Cursor(wx.CURSOR_HAND))
        self.preview.SetToolTip("Open the product page")
        self.preview.Bind(wx.EVT_LEFT_UP, lambda event: self.open_page())
        top.Add(self.preview, 0, wx.RIGHT, self.FromDIP(14))
        words = wx.BoxSizer(wx.VERTICAL)
        self.title = ui.text(self, "Choose a part", 19, kind="serif")
        self.refs = ui.text(self, "", 8, colour=ui.MUTED, kind="mono")
        self.product = ui.text(self, "", 10)
        self.reason = ui.text(self, "", 10, bold=True, colour=ui.GREEN)
        self.note = ui.text(self, "", 10, colour=ui.AMBER)
        for widget in (self.title, self.refs, self.product, self.reason, self.note):
            words.Add(widget, 0, wx.BOTTOM, self.FromDIP(4))
        top.Add(words, 1, wx.EXPAND)
        box.Add(top, 0, wx.EXPAND | wx.BOTTOM, self.FromDIP(10))
        self.table = Table(
            self,
            [("Product", 260, wx.LIST_FORMAT_LEFT), ("Shop", 112, wx.LIST_FORMAT_LEFT),
             ("Where", 120, wx.LIST_FORMAT_LEFT), ("TND", 64, wx.LIST_FORMAT_RIGHT), ("Stock", 48, wx.LIST_FORMAT_LEFT)],
            self.pictures,
        )
        self.table.Bind(wx.EVT_LIST_ITEM_SELECTED, self.on_offer)
        self.table.Bind(wx.EVT_LIST_ITEM_ACTIVATED, lambda event: self.open_page())
        box.Add(self.table, 1, wx.EXPAND)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.use_button = ui.button(self, "Use this one", "use", "Put this product in your BOM")
        self.open_button = ui.button(self, "Product page", "open", "Open the product on the shop's website")
        row.Add(self.use_button, 0, wx.RIGHT, self.FromDIP(6))
        row.Add(self.open_button, 0)
        row.AddStretchSpacer()
        row.Add(ui.label(self, "Also on"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, self.FromDIP(4))
        for name, url in shops.BROWSE_ONLY:
            other = ui.button(self, name, "open", "Opens %s's search in your browser" % name)
            other.Bind(wx.EVT_BUTTON, lambda event, u=url: self.browse(u))
            row.Add(other, 0, wx.LEFT, self.FromDIP(4))
        box.Add(row, 0, wx.EXPAND | wx.TOP, self.FromDIP(10))
        self.use_button.Bind(wx.EVT_BUTTON, lambda event: self.use_offer())
        self.open_button.Bind(wx.EVT_BUTTON, lambda event: self.open_page())
        return box

    def _footer(self):
        footer = ui.panel(self, ui.BLACK)
        row = wx.BoxSizer(wx.HORIZONTAL)
        left = wx.BoxSizer(wx.VERTICAL)
        self.status = ui.text(footer, "", 11, bold=True, colour=ui.WHITE)
        self.detail = ui.text(footer, "", 9, colour=ui.SOFT)
        self.progress = wx.Gauge(footer, range=100, size=(self.FromDIP(280), self.FromDIP(5)))
        left.Add(self.status)
        left.Add(self.detail, 0, wx.TOP, self.FromDIP(3))
        left.Add(self.progress, 0, wx.TOP, self.FromDIP(6))
        row.Add(left, 1, wx.ALIGN_CENTER_VERTICAL | wx.ALL, self.FromDIP(16))
        total = wx.BoxSizer(wx.VERTICAL)
        total.Add(ui.label(footer, "Total, without delivery", colour=ui.SOFT), 0, wx.ALIGN_RIGHT)
        self.total = ui.text(footer, "0.000 TND", 24, colour=ui.WHITE, kind="serif")
        total.Add(self.total, 0, wx.ALIGN_RIGHT)
        row.Add(total, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, self.FromDIP(20))
        self.export_button = ui.button(footer, "Export BOM + order lists", "export",
                                       "The BOM for Excel, a page to share and one order list per shop", primary=True)
        row.Add(self.export_button, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, self.FromDIP(16))
        footer.SetSizer(row)
        self.export_button.Bind(wx.EVT_BUTTON, lambda event: self.on_export())
        return footer

    # where you are

    def on_place(self, event):
        chosen = self.place.GetStringSelection()
        self.settings["place"] = chosen if chosen in places.GOVERNORATES else ""
        try:
            search.save_json(self.settings_path, self.settings)
        except OSError:
            pass
        self.rerank()

    def km(self, shop):
        return places.km(self.settings.get("place", ""), shop)

    # quantity

    def get_boards(self):
        typed = self.boards.GetValue()
        return min(max(int(typed), 1), MAX_BOARDS) if typed.isdigit() else 1

    def set_boards(self, number):
        self.boards.ChangeValue(str(min(max(number, 1), MAX_BOARDS)))
        self.rerank()

    def on_boards_typed(self, event):
        typed = self.boards.GetValue()
        digits = "".join(c for c in typed if c in "0123456789")
        if digits != typed:
            self.boards.ChangeValue(digits)
            self.boards.SetInsertionPointEnd()
        self.rerank()

    def rerank(self):
        """The cheapest offer can change with the quantity (packs, strips)."""
        boards = self.get_boards()
        saved = self.saved_choices()
        for line in self.lines:
            if line.matches:
                matches = match.rank(line.part, [m.offer for m in line.matches], boards)
                line.set_matches(matches, saved.get(line.part.key, ""), boards, self.km)
                line.searched = not self.searching or line.searched
        self.paint_parts()
        self.paint_offers()

    # board and search

    def project(self):
        return self.board.GetFileName() if self.board else ""

    def saved_choices(self):
        return self.choices.get(self.project(), {})

    def load(self, board):
        """Called each time the toolbar button is clicked: read the board as it is now."""
        self.board = board
        self.lines = [bom.Line(part) for part in bom.read_parts(board)]
        self.selected = None
        self.paint_parts()
        if self.lines:
            self.parts.Select(0)
        else:
            self.status.SetLabel("No parts on this board yet.")
        self.start_search()

    def start_search(self, fresh=False):
        if not self.lines:
            return
        if fresh:
            self.searcher.forget()
        self.searcher.retry_all()
        self.generation += 1
        generation = self.generation
        self.searching = True
        self.done = set()
        for line in self.lines:
            line.searched = False
        jobs = {line.part.key: match.queries(line.part) for line in self.lines}
        self.progress.SetRange(len(jobs))
        self.progress.SetValue(0)
        self.progress.Show()
        self.paint_summary()

        def work():
            self.searcher.search_many(
                jobs,
                lambda key, offers, finished: wx.CallAfter(self._arrived, generation, key, offers, finished),
                lambda: generation != self.generation,
            )
            wx.CallAfter(self._finished, generation)

        threading.Thread(target=work, daemon=True).start()

    def _arrived(self, generation, key, offers, finished):
        if not self or generation != self.generation:
            return
        boards = self.get_boards()
        for number, line in enumerate(self.lines):
            if line.part.key != key:
                continue
            matches = match.rank(line.part, offers, boards)
            line.set_matches(matches, self.saved_choices().get(key, ""), boards, self.km)
            line.searched = finished
            if finished:
                self.done.add(key)
            self.paint_part(number)
            if line is self.selected:
                self.paint_offers()
        self.progress.SetValue(len(self.done))
        self.paint_summary()

    def _finished(self, generation):
        if not self or generation != self.generation:
            return
        self.searching = False
        for line in self.lines:
            line.searched = True
        self.progress.Hide()
        self.paint_parts()
        self.paint_offers()

    def on_search(self, event):
        words = self.query.GetValue().strip()
        if not words:
            return self.back_to_board()
        self.free_generation += 1
        generation = self.free_generation
        self.clicked = ""
        self.selected = None
        self.free = []
        item = self.parts.GetFirstSelected()
        if item >= 0:
            self.parts.Select(item, False)
        self.title.SetLabel(words)
        self.refs.SetLabel("Searching the shops...")
        self.paint_offers()

        def on_shop(offers):
            wx.CallAfter(self._free_arrived, generation, words, offers)

        def work():
            self.searcher.search(words, on_shop)
            self.searcher.save()
            wx.CallAfter(self._free_arrived, generation, words, None)

        threading.Thread(target=work, daemon=True).start()

    def _free_arrived(self, generation, words, offers):
        if not self or generation != self.free_generation or self.selected:
            return
        if offers is None:
            self.refs.SetLabel("%d products found" % len(self.free))
            return
        found = self.free + [match.Match(offer, match.GOOD, "", 1) for offer in offers]
        self.free = match.sort_search(words, found)
        self.paint_offers()

    def back_to_board(self):
        self.query.ChangeValue("")
        if self.lines:
            self.parts.Select(0)

    # painting

    def paint_parts(self):
        if self.parts.GetItemCount() != len(self.lines):
            self.parts.DeleteAllItems()
            for number, line in enumerate(self.lines):
                self.parts.InsertItem(number, "")
        for number in range(len(self.lines)):
            self.paint_part(number)
        self.paint_summary()

    def paint_part(self, number):
        if number >= self.parts.GetItemCount():
            return
        line, boards = self.lines[number], self.get_boards()
        choice = line.choice
        refs = line.part.refs[0] + ("..." if line.part.quantity > 1 else "")
        self.parts.SetItem(number, 0, "%s  (%s)" % (line.part.title, refs))
        self.parts.SetItem(number, 1, str(line.needed(boards)))
        if choice:
            shop, price = choice.offer.shop, money(line.total(boards))
            colour = ui.AMBER if choice.verdict == match.CHECK else ui.BLACK
        elif not line.searched:
            shop, price, colour = "searching...", "", ui.MUTED
        else:
            shop = "your choice" if line.matches else "not found"
            price, colour = "", ui.RED
        self.parts.SetItem(number, 2, shop)
        self.parts.SetItem(number, 3, price)
        self.parts.SetItemTextColour(number, colour)
        url = choice.offer.image if choice else ""
        self.parts.picture(number, url, lambda: self.paint_part(number))

    def paint_summary(self):
        boards = self.get_boards()
        summary = bom.totals(self.lines, boards)
        self.total.SetLabel("%s TND" % money(summary["total"]))
        if self.searching:
            head = "Searching %d shops...  %d of %d parts found" % (
                len(self.searcher.shops), summary["found"], summary["lines"])
        else:
            head = "%d of %d parts found" % (summary["found"], summary["lines"])
        if summary["check"]:
            head += "  -  %d to check (in orange)" % summary["check"]
        self.status.SetLabel(head)
        by_shop = "   ".join("%s %s" % (name, money(value))
                             for name, value in sorted(summary["per_shop"].items(), key=lambda item: -item[1]))
        down = self.searcher.unreachable()
        if down:
            by_shop = "Not answering: %s.   %s" % (", ".join(down), by_shop)
        self.detail.SetLabel(by_shop)
        self.Layout()

    def paint_offers(self):
        line = self.selected
        self.painting = True
        self.offers = list(line.matches) if line else list(self.free)
        self.table.DeleteAllItems()
        for row, found in enumerate(self.offers):
            offer = found.offer
            self.table.InsertItem(row, offer.name)
            self.table.SetItem(row, 1, offer.shop)
            self.table.SetItem(row, 2, places.where(self.settings.get("place", ""), offer.shop))
            self.table.SetItem(row, 3, money(offer.price))
            self.table.SetItem(row, 4, {True: "yes", False: "NO", None: "?"}[offer.stock])
            if line and found is line.choice:
                self.table.SetItemBackgroundColour(row, ui.ACID_SOFT)
            if offer.stock is False:
                self.table.SetItemTextColour(row, ui.RED)
            elif found.verdict == match.CHECK:
                self.table.SetItemTextColour(row, ui.AMBER)
            self.paint_picture(row, offer.image)
        wanted = self.clicked or (line.choice.offer.url if line and line.choice else "")
        for row, found in enumerate(self.offers):
            if found.offer.url == wanted:
                self.table.Select(row)
                self.table.EnsureVisible(row)
                break
        else:
            if self.offers:
                self.table.Select(0)
        self.painting = False
        if line:
            self.title.SetLabel(line.part.title)
            self.refs.SetLabel(self._refs_text(line))
        self.show_preview()

    def on_offer(self, event):
        if not self.painting:
            found = self.current()
            self.clicked = found.offer.url if found else ""
        self.show_preview()

    def paint_picture(self, row, url):
        def again():
            if row < len(self.offers) and self.offers[row].offer.url and self.offers[row].offer.image == url:
                self.table.picture(row, url, again)
                if row == self.table.GetFirstSelected():
                    self.show_preview()

        self.table.picture(row, url, again)

    def _refs_text(self, line):
        refs = ", ".join(line.part.refs)
        if len(refs) > 70:
            refs = refs[:70].rsplit(",", 1)[0] + "..."
        return "%d needed:  %s" % (line.needed(self.get_boards()), refs)

    def current(self):
        row = self.table.GetFirstSelected()
        return self.offers[row] if 0 <= row < len(self.offers) else None

    def show_preview(self):
        found = self.current()
        size = self.FromDIP(130)
        image = self.pictures.get(found.offer.image, self.show_preview) if found else None
        if image is None:
            bitmap = wx.Bitmap(size, size)
            dc = wx.MemoryDC(bitmap)
            dc.SetBackground(wx.Brush(ui.PAGE))
            dc.Clear()
            mark = ui.icon(self, "chip", 56, ui.MUTED)
            dc.DrawBitmap(mark, (size - mark.GetWidth()) // 2, (size - mark.GetHeight()) // 2, True)
            dc.SelectObject(wx.NullBitmap)
        else:
            bitmap = ui.square(image, size)
        self.preview.SetBitmap(bitmap)
        line = self.selected
        if found:
            number = (line.part.mpn if line else "") or found.offer.ref
            city = places.city(found.offer.shop)
            words = "%s%s   %s TND%s" % (found.offer.shop, " (%s)" % city if city else "", money(found.offer.price),
                                       "   part no. %s" % number if number else "")
            self.product.SetLabel(words)
            self.reason.SetLabel(line.reason if line and found is line.choice else "")
            self.note.SetLabel(found.note and "Check: " + found.note)
        else:
            nothing = ""
            if line:
                nothing = "Searching..." if not line.searched else "No shop sells this. Try the search box or the links below."
            self.product.SetLabel(nothing)
            self.reason.SetLabel("")
            self.note.SetLabel("")
        if line and found and not line.choice and line.searched:
            self.note.SetLabel("Only modules found. Press \"Use this one\" if that is what you want.")
        self.use_button.Enable(bool(line and found))
        self.open_button.Enable(bool(found))
        self.Layout()

    # actions

    def on_part(self, event):
        row = event.GetIndex()
        if not 0 <= row < len(self.lines):
            return
        self.selected = self.lines[row]
        self.clicked = ""
        self.paint_offers()
        self.show_on_board(self.selected.part.refs)

    def show_on_board(self, refs):
        """Select and centre the components in the PCB editor."""
        try:
            import pcbnew

            wanted = set(refs)
            first = None
            for footprint in self.board.GetFootprints():
                if footprint.GetReference() in wanted:
                    footprint.SetSelected()
                    first = first or footprint
                else:
                    footprint.ClearSelected()
            if first:
                pcbnew.FocusOnItem(first)
            pcbnew.Refresh()
        except Exception:
            pass  # highlighting is a comfort, never an error

    def use_offer(self):
        found, line = self.current(), self.selected
        if not found or not line:
            return
        line.choice = found
        line.reason = "Your choice"
        self.choices.setdefault(self.project(), {})[line.part.key] = found.offer.url
        try:
            search.save_json(self.choices_path, self.choices)
        except OSError:
            pass
        self.paint_part(self.lines.index(line))
        self.paint_summary()
        self.show_preview()

    def open_page(self, found=None):
        found = found or self.current()
        if found and found.offer.url.startswith(("https://", "http://")):
            webbrowser.open(found.offer.url)

    def browse(self, url):
        if self.selected:
            words = match.queries(self.selected.part)[0]
        else:
            words = self.query.GetValue().strip()
        webbrowser.open(url % shops.quote(words))

    def on_export(self):
        if self.searching:
            if wx.MessageBox("The search is not finished. Export what is found so far?", TITLE,
                             wx.YES_NO | wx.ICON_QUESTION, self) != wx.YES:
                return
        try:
            csv_path, page, sheets = bom.export(self.project(), self.lines, self.get_boards())
        except PermissionError:
            wx.MessageBox("Close the BOM file in Excel, then export again.", TITLE, wx.ICON_WARNING, self)
            return
        except Exception as error:
            wx.MessageBox(str(error), TITLE, wx.ICON_WARNING, self)
            return
        self.detail.SetLabel("Saved in the %s folder: the BOM and %d order list%s, one per shop." % (
            os.path.basename(os.path.dirname(csv_path)), len(sheets), "" if len(sheets) == 1 else "s"))
        webbrowser.open("file:///" + page.replace("\\", "/"))

    def on_close(self, event):
        global _window
        self.generation += 1  # stops a running search
        self.free_generation += 1
        _window = None
        self.Destroy()


def show(board):
    """Open the window, or read the board again if it is already open."""
    global _window
    if not _window:
        parent = wx.FindWindowByName("PcbFrame")
        _window = SoukWindow(board, parent)
        _window.CentreOnParent() if parent else _window.CentreOnScreen()
    _window.Show()
    _window.Raise()
    try:
        _window.load(board)
    except Exception as error:
        wx.MessageBox("Souk could not read this board:\n%s" % error, TITLE, wx.ICON_WARNING, _window)
