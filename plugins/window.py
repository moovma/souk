"""The Souk window: your board's parts on the left, where to buy each one on the right."""

import os
import re
import sys
import threading
import webbrowser

import wx
from wx.lib.wordwrap import wordwrap

from . import bom, match, pdf, places, search, shops, ui

TITLE = "Souk by Moovma"
HERE = os.path.dirname(os.path.abspath(__file__))
SITE_URL = "https://www.moovma.tn"
ELYSSA_URL = "https://www.moovma.tn/elyssa"
THUMB = 40
PHOTO = 76
MAX_BOARDS = 10000
MAX_CARDS = 40

_window = None


def money(value):
    return "%.3f" % value


def open_folder(path):
    if sys.platform == "win32":
        os.startfile(path)
    else:
        webbrowser.open("file://" + path)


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


class OfferCard(wx.Panel):
    """One product in one shop: photo, name, shop, stock, price, and what you can do with it."""

    def __init__(self, parent, view, found, line, width):
        super().__init__(parent)
        self.SetBackgroundColour(ui.WHITE)
        self.view, self.found, self.line = view, found, line
        offer = found.offer
        chosen = bool(line and line.choice and found.offer.url == line.choice.offer.url)
        row = wx.BoxSizer(wx.HORIZONTAL)

        bar = ui.panel(self, ui.ACID if chosen else ui.WHITE)
        bar.SetMinSize((self.FromDIP(4), -1))
        row.Add(bar, 0, wx.EXPAND)

        size = self.FromDIP(PHOTO)
        self.photo = wx.StaticBitmap(self, size=(size, size))
        self.photo.SetBitmap(self._photo(size))
        self.photo.SetCursor(wx.Cursor(wx.CURSOR_HAND))
        self.photo.SetToolTip("Open the product page")
        self.photo.Bind(wx.EVT_LEFT_UP, lambda event: view.open_page(found))
        row.Add(self.photo, 0, wx.ALL, self.FromDIP(10))

        right = wx.BoxSizer(wx.VERTICAL)
        right.Add(ui.text(self, "%s TND" % money(offer.price), 15, kind="serif"), 0, wx.ALIGN_RIGHT)
        if line:
            needed = line.needed(view.get_boards())
            right.Add(ui.text(self, "%d to buy  =  %s" % (found.items(needed), money(found.cost(needed))), 8,
                              colour=ui.MUTED, kind="mono"), 0, wx.ALIGN_RIGHT | wx.TOP, self.FromDIP(2))
        actions = wx.BoxSizer(wx.HORIZONTAL)
        page = ui.button(self, "Page", "open", "Open this product on %s's website" % offer.shop, style="dark", small=True)
        page.Bind(wx.EVT_BUTTON, lambda event: view.open_page(found))
        actions.Add(page)
        if places.chat_number(offer.shop):
            chat = ui.button(self, "WhatsApp", "chat", "Ask %s about this product (%s)" % (
                offer.shop, places.phone(offer.shop)), style="whatsapp", small=True)
            chat.Bind(wx.EVT_BUTTON, lambda event: view.whatsapp(found))
            actions.Add(chat, 0, wx.LEFT, self.FromDIP(6))
        elif places.phone(offer.shop):
            call = ui.button(self, places.phone(offer.shop)[5:], "copy", "Copy the shop's phone number", small=True)
            call.Bind(wx.EVT_BUTTON, lambda event: view.copy(places.phone(offer.shop)))
            actions.Add(call, 0, wx.LEFT, self.FromDIP(6))
        if line and not chosen:
            use = ui.button(self, "Use", "use", "Put this product in your BOM", small=True)
            use.Bind(wx.EVT_BUTTON, lambda event: view.use_offer(found))
            actions.Add(use, 0, wx.LEFT, self.FromDIP(6))
        right.AddStretchSpacer()
        right.Add(actions, 0, wx.ALIGN_RIGHT | wx.TOP, self.FromDIP(8))
        middle = wx.BoxSizer(wx.VERTICAL)
        if chosen:
            middle.Add(ui.text(self, "YOUR CHOICE" if line.reason == "Your choice" else "BEST PICK", 7, True,
                               ui.GREEN, "mono"), 0, wx.BOTTOM, self.FromDIP(2))
        # the name wraps in the room the photo and the price column leave
        used = self.FromDIP(4 + PHOTO + 20 + 10 + 20 + 12) + right.CalcMin().width
        room = max(self.FromDIP(140), width - used)
        name = ui.text(self, "", 10, bold=True)
        title = offer.name if len(offer.name) < 140 else offer.name[:137] + "..."
        name.SetLabel(wordwrap(title, room, wx.ClientDC(name)).rstrip())
        name.SetCursor(wx.Cursor(wx.CURSOR_HAND))
        name.Bind(wx.EVT_LEFT_UP, lambda event: view.open_page(found))
        middle.Add(name)
        where = places.where(view.place_in_use(), offer.shop) or places.city(offer.shop)
        meta = offer.shop + ("  /  " + where if where else "")
        middle.Add(ui.text(self, meta, 9, colour=ui.MUTED), 0, wx.TOP, self.FromDIP(3))
        badges = wx.BoxSizer(wx.HORIZONTAL)
        badges.Add(ui.stock_badge(self, offer.stock), 0, wx.ALIGN_CENTER_VERTICAL)
        middle.Add(badges, 0, wx.TOP, self.FromDIP(6))
        if found.note:
            words = found.note[0].upper() + found.note[1:]
            note = ui.text(self, "", 9, colour=ui.AMBER)
            note.SetLabel(wordwrap(words, room, wx.ClientDC(note)))
            middle.Add(note, 0, wx.TOP, self.FromDIP(4))
        row.Add(middle, 1, wx.TOP | wx.BOTTOM | wx.RIGHT, self.FromDIP(10))

        row.Add(right, 0, wx.EXPAND | wx.ALL, self.FromDIP(10))

        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(row, 0, wx.EXPAND)
        rule = ui.panel(self, ui.LINE)
        rule.SetMinSize((-1, 1))
        outer.Add(rule, 0, wx.EXPAND)
        self.SetSizer(outer)

    def _photo(self, size):
        image = self.view.pictures.get(self.found.offer.image, self.photo_arrived)
        if image is not None:
            return ui.square(image, size)
        bitmap = wx.Bitmap(size, size)
        dc = wx.MemoryDC(bitmap)
        dc.SetBackground(wx.Brush(ui.PAGE))
        dc.Clear()
        mark = ui.icon(self, "chip", 30, ui.MUTED)
        dc.DrawBitmap(mark, (size - mark.GetWidth()) // 2, (size - mark.GetHeight()) // 2, True)
        dc.SelectObject(wx.NullBitmap)
        return bitmap

    def photo_arrived(self):
        if self:  # the card may have been replaced in the meantime
            self.photo.SetBitmap(self._photo(self.FromDIP(PHOTO)))


class SoukWindow(wx.Dialog):
    def __init__(self, board, parent=None):
        style = wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER | wx.MAXIMIZE_BOX
        super().__init__(parent, title=TITLE, style=style)
        self.board = None
        self.lines = []
        self.selected = None  # the Line shown on the right, None during a free search
        self.free = []
        self.free_words = ""
        self.free_waiting = 0
        self.shop_filter = ""
        self.dnp = 0  # parts marked Do Not Populate on the board
        self.show_others = False  # also list products that did not match the part
        self.shown = None  # what the cards show now, to rebuild them only when it changes
        self.rebuild_timer = None
        self.generation = 0
        self.free_generation = 0
        self.searching = False
        self.exporting = False
        self.done = set()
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
        root.Add(self._panes(), 1, wx.EXPAND)
        root.Add(self._footer(), 0, wx.EXPAND)
        self.SetSizer(root)

        screen = wx.Display().GetClientArea()
        self.SetSize((min(self.FromDIP(1240), screen.width - 40), min(self.FromDIP(800), screen.height - 60)))
        self.SetMinSize((self.FromDIP(980), self.FromDIP(560)))
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.cards.Bind(wx.EVT_SIZE, self.on_cards_resized)
        wx.CallAfter(self.place_edges)

    # layout, in the style of www.moovma.tn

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
        words.Add(ui.label(header, "Electronic parts from Tunisian shops", colour=ui.SOFT))
        row.Add(words, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT | wx.TOP | wx.BOTTOM, self.FromDIP(16))
        row.AddStretchSpacer()
        kicad = ui.kicad_logo(self.FromDIP(34))
        if kicad:
            row.Add(ui.label(header, "for", colour=ui.SOFT), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, self.FromDIP(10))
            picture = wx.StaticBitmap(header, bitmap=kicad)
            picture.SetToolTip("A KiCad plugin")
            row.Add(picture, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, self.FromDIP(24))
        row.Add(ui.label(header, "made by", colour=ui.SOFT), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, self.FromDIP(10))
        image = wx.Image(os.path.join(HERE, "logo.png"), wx.BITMAP_TYPE_PNG)
        height = self.FromDIP(50)
        image.Rescale(int(image.GetWidth() * height / float(image.GetHeight())), height, wx.IMAGE_QUALITY_HIGH)
        logo = wx.StaticBitmap(header, bitmap=wx.Bitmap(image))
        logo.SetCursor(wx.Cursor(wx.CURSOR_HAND))
        logo.SetToolTip("www.moovma.tn")
        logo.Bind(wx.EVT_LEFT_UP, lambda event: webbrowser.open(SITE_URL))
        row.Add(logo, 0, wx.ALIGN_CENTER_VERTICAL | wx.ALL, self.FromDIP(12))
        row.Add(ui.Fade(header), 0, wx.EXPAND)
        row.Add(self._elyssa(header), 0, wx.EXPAND)
        header.SetSizer(row)
        return header

    def _elyssa(self, parent):
        """A block about Elyssa, Moovma's own dev board, at the end of the header."""
        block = ui.panel(parent, ui.ACID)
        row = wx.BoxSizer(wx.HORIZONTAL)
        image = wx.Image(os.path.join(HERE, "elyssa.png"), wx.BITMAP_TYPE_PNG)
        height = self.FromDIP(84)
        image.Rescale(int(image.GetWidth() * height / float(image.GetHeight())), height, wx.IMAGE_QUALITY_HIGH)
        board = wx.StaticBitmap(block, bitmap=wx.Bitmap(image))
        row.Add(board, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT | wx.TOP | wx.BOTTOM, self.FromDIP(14))
        words = wx.BoxSizer(wx.VERTICAL)
        words.Add(ui.text(block, "Meet Elyssa", 17, colour=ui.BLACK, kind="serif"))
        words.Add(ui.text(block, "The first Tunisian dev board.\nESP32-S3, designed in Tunisia.", 9, colour=ui.BLACK),
                  0, wx.TOP, self.FromDIP(2))
        link = ui.button(block, "Pre-order", "open", "Elyssa on www.moovma.tn", style="dark", small=True)
        words.Add(link, 0, wx.TOP, self.FromDIP(8))
        row.Add(words, 0, wx.ALIGN_CENTER_VERTICAL | wx.ALL, self.FromDIP(16))
        block.SetSizer(row)
        link.Bind(wx.EVT_BUTTON, lambda event: webbrowser.open(ELYSSA_URL))
        for widget in [block, board] + [item.GetWindow() for item in words.GetChildren() if item.GetWindow() and item.GetWindow() is not link]:
            widget.SetCursor(wx.Cursor(wx.CURSOR_HAND))
            widget.Bind(wx.EVT_LEFT_UP, lambda event: webbrowser.open(ELYSSA_URL))
        return block

    def _toolbar(self):
        bar = ui.panel(self)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.query = wx.SearchCtrl(bar, style=wx.TE_PROCESS_ENTER, size=(-1, self.FromDIP(34)))
        self.query.SetFont(ui.font("sans", 11))
        self.query.SetDescriptiveText("Search any part: ESP32, LM7805, relais...")
        self.query.ShowCancelButton(True)
        row.Add(self.query, 1, wx.ALIGN_CENTER_VERTICAL)

        names = [shop.name for shop in self.searcher.shops]
        self.shop = wx.Choice(bar, choices=["All shops"] + names)
        self.shop.SetFont(ui.font("sans", 10))
        self.shop.SetToolTip("Buy everything from one shop")
        self.shop.SetSelection(names.index(self.settings["only"]) + 1 if self.settings.get("only") in names else 0)
        row.Add(ui.label(bar, "Shop"), 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT | wx.RIGHT, self.FromDIP(16))
        row.Add(self.shop, 0, wx.ALIGN_CENTER_VERTICAL)

        self.near = ui.button(bar, "Nearest shop: off", "use",
                              "When on, a shop close to you wins if it costs only a little more", small=True)
        row.Add(self.near, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, self.FromDIP(16))
        self.place = wx.Choice(bar, choices=places.places())
        self.place.SetFont(ui.font("sans", 10))
        self.place.SetToolTip("Where you are")
        self.place.SetStringSelection(self.settings.get("place") or places.MATEUR)
        row.Add(self.place, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, self.FromDIP(6))

        row.Add(ui.label(bar, "Boards"), 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT | wx.RIGHT, self.FromDIP(16))
        stepper = ui.Stepper(bar, "1", len(str(MAX_BOARDS)))
        self.minus, self.plus, self.boards = stepper.minus, stepper.plus, stepper.field
        row.Add(stepper, 0, wx.ALIGN_CENTER_VERTICAL)
        self.refresh_button = ui.button(bar, "Refresh", "refresh", "Ask the shops for today's prices", style="dark")
        row.Add(self.refresh_button, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, self.FromDIP(16))
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(row, 0, wx.EXPAND | wx.ALL, self.FromDIP(14))
        bar.SetSizer(outer)
        self.paint_near()

        self.query.Bind(wx.EVT_TEXT_ENTER, self.on_search)
        self.query.Bind(wx.EVT_SEARCHCTRL_SEARCH_BTN, self.on_search)
        self.query.Bind(wx.EVT_SEARCHCTRL_CANCEL_BTN, lambda event: self.back_to_board())
        self.shop.Bind(wx.EVT_CHOICE, self.on_shop)
        self.near.Bind(wx.EVT_BUTTON, self.on_near)
        self.place.Bind(wx.EVT_CHOICE, self.on_place)
        self.minus.Bind(wx.EVT_BUTTON, lambda event: self.set_boards(self.get_boards() - 1))
        self.plus.Bind(wx.EVT_BUTTON, lambda event: self.set_boards(self.get_boards() + 1))
        self.boards.Bind(wx.EVT_TEXT, self.on_boards_typed)
        self.refresh_button.Bind(wx.EVT_BUTTON, lambda event: self.start_search(fresh=True))
        return bar

    # blocks you can resize: drag an edge, double-click it to go back to the first sizes

    def _line_in(self, parent):
        line = ui.panel(parent, ui.LINE)
        line.SetMinSize((-1, 1))
        return line

    def _panes(self):
        pad = self.FromDIP(16)
        self.split = wx.SplitterWindow(self, style=wx.SP_LIVE_UPDATE | wx.SP_NOBORDER)
        left = wx.Panel(self.split)
        right = wx.Panel(self.split)
        for panel in (left, right):
            panel.SetBackgroundColour(ui.WHITE)
        box = wx.BoxSizer(wx.VERTICAL)
        box.Add(self._parts_side(left), 1, wx.EXPAND | wx.ALL, pad)
        left.SetSizer(box)

        self.side = wx.SplitterWindow(right, style=wx.SP_LIVE_UPDATE | wx.SP_NOBORDER)
        self.top = wx.ScrolledWindow(self.side, style=wx.VSCROLL)
        self.top.SetBackgroundColour(ui.WHITE)
        self.top.SetScrollRate(0, self.FromDIP(12))
        self.top.SetSizer(self._offers_top(self.top))
        bottom = wx.Panel(self.side)
        bottom.SetBackgroundColour(ui.WHITE)
        bottom.SetSizer(self._offers_cards(bottom))
        self.side.SplitHorizontally(self.top, bottom, self.FromDIP(330))
        box = wx.BoxSizer(wx.VERTICAL)
        box.Add(self.side, 1, wx.EXPAND | wx.TOP | wx.LEFT | wx.RIGHT, pad)
        right.SetSizer(box)
        self.split.SplitVertically(left, right, self.FromDIP(480))

        for splitter, gravity in ((self.split, 0.4), (self.side, 0.0)):
            splitter.SetMinimumPaneSize(self.FromDIP(200 if splitter is self.split else 70))
            splitter.SetSashGravity(gravity)
            splitter.SetBackgroundColour(ui.LINE)
            splitter.Bind(wx.EVT_SPLITTER_DCLICK, self.reset_edges)
            splitter.Bind(wx.EVT_SPLITTER_SASH_POS_CHANGED, self.on_edge_moved)
        return self.split

    def place_edges(self):
        """Put the edges where the user left them (as a share of the window, so any window size works)."""
        if not self:
            return
        self.edges_ready = False
        width, height = self.split.GetSize().width, self.side.GetSize().height
        if width < 200 or height < 200:
            return wx.CallLater(100, self.place_edges)
        self.split.SetSashPosition(int(width * self.settings.get("edge_main", 0.38)))
        self.side.SetSashPosition(int(height * self.settings.get("edge_side", min(0.7, self.FromDIP(340) / float(height)))))
        self.edges_ready = True

    def on_edge_moved(self, event):
        event.Skip()
        if not getattr(self, "edges_ready", False):
            return
        width, height = self.split.GetSize().width, self.side.GetSize().height
        if width > 0 and height > 0:
            self.settings["edge_main"] = round(self.split.GetSashPosition() / float(width), 3)
            self.settings["edge_side"] = round(self.side.GetSashPosition() / float(height), 3)
            self.save_settings()

    def reset_edges(self, event):
        event.Veto()  # a double click would hide one block: bring back the first sizes instead
        self.settings.pop("edge_main", None)
        self.settings.pop("edge_side", None)
        self.save_settings()
        self.place_edges()

    def Layout(self):
        result = super().Layout()
        top = getattr(self, "top", None)
        if top:
            top.Layout()
            top.FitInside()
        return result

    def _parts_side(self, parent):
        box = wx.BoxSizer(wx.VERTICAL)
        box.Add(ui.label(parent, "Your board", "01"), 0, wx.BOTTOM, self.FromDIP(10))
        self.parts = Table(
            parent,
            [("Part", 200, wx.LIST_FORMAT_LEFT), ("Qty", 40, wx.LIST_FORMAT_RIGHT),
             ("Shop", 104, wx.LIST_FORMAT_LEFT), ("Stock", 62, wx.LIST_FORMAT_LEFT), ("TND", 64, wx.LIST_FORMAT_RIGHT)],
            self.pictures,
        )
        self.parts.Bind(wx.EVT_LIST_ITEM_SELECTED, self.on_part)
        self.parts.Bind(wx.EVT_LIST_ITEM_ACTIVATED, lambda event: self.open_page(self.lines[event.GetIndex()].choice))
        box.Add(self.parts, 1, wx.EXPAND)
        return box

    def _offers_top(self, top):
        box = wx.BoxSizer(wx.VERTICAL)
        box.Add(ui.label(top, "Where to buy it", "02"), 0, wx.BOTTOM, self.FromDIP(8))
        self.title = ui.text(top, "Choose a part", 20, kind="serif")
        self.refs = ui.text(top, "", 8, colour=ui.MUTED, kind="mono")
        self.reason = ui.text(top, "", 10, bold=True, colour=ui.GREEN)
        box.Add(self.title)
        box.Add(self.refs, 0, wx.TOP, self.FromDIP(4))
        box.Add(self.reason, 0, wx.TOP, self.FromDIP(4))
        self.hint = ui.text(top, "", 9, colour=ui.AMBER)
        box.Add(self.hint, 0, wx.TOP, self.FromDIP(4))
        edit = wx.BoxSizer(wx.HORIZONTAL)
        edit.Add(ui.label(top, "Buy per board"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, self.FromDIP(10))
        stepper = ui.Stepper(top, "1", 4, "One less per board", "One more per board")
        self.qty_minus, self.qty_plus, self.qty = stepper.minus, stepper.plus, stepper.field
        edit.Add(stepper, 0, wx.ALIGN_CENTER_VERTICAL)
        self.remove_button = ui.button(top, "Remove from BOM", "minus",
                                       "Leave this part out of the BOM and the order lists", small=True)
        edit.Add(self.remove_button, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, self.FromDIP(12))
        box.Add(edit, 0, wx.TOP, self.FromDIP(8))
        self.edit_row = edit
        edit.ShowItems(False)
        self.qty.Bind(wx.EVT_TEXT, self.on_qty_typed)
        self.qty_minus.Bind(wx.EVT_BUTTON, lambda event: self.step_qty(-1))
        self.qty_plus.Bind(wx.EVT_BUTTON, lambda event: self.step_qty(1))
        self.remove_button.Bind(wx.EVT_BUTTON, lambda event: self.toggle_removed())
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.retarget = wx.TextCtrl(top, style=wx.TE_PROCESS_ENTER, size=(-1, self.FromDIP(30)))
        self.retarget.SetFont(ui.font("sans", 10))
        self.retarget.SetHint("Not what you meant? Say what this part is: rotary encoder EC11, LM2596 module...")
        self.retarget_button = ui.button(top, "Search", "search", "Search the shops for these words, for this part only", small=True)
        row.Add(self.retarget, 1, wx.ALIGN_CENTER_VERTICAL)
        row.Add(self.retarget_button, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, self.FromDIP(6))
        box.Add(row, 0, wx.EXPAND | wx.TOP, self.FromDIP(8))
        self.retarget.Bind(wx.EVT_TEXT_ENTER, self.on_retarget)
        self.retarget_button.Bind(wx.EVT_BUTTON, self.on_retarget)
        self.retarget_row = row
        self.tools = wx.WrapSizer(wx.HORIZONTAL, 0)
        self.best_button = ui.button(top, "Best pick", "refresh", "Forget your choice and let Souk pick again", small=True)
        self.others_button = ui.button(top, "Show other products", "search", "Also list products that Souk did not match to this part", small=True)
        self.donor_button = ui.button(top, "Find a module with it", "chip", "Search for modules that already carry this part", small=True)
        for tool in (self.best_button, self.others_button, self.donor_button):
            self.tools.Add(tool, 0, wx.RIGHT | wx.BOTTOM, self.FromDIP(6))
        self.best_button.Bind(wx.EVT_BUTTON, lambda event: self.best_pick())
        self.others_button.Bind(wx.EVT_BUTTON, lambda event: self.toggle_others())
        self.donor_button.Bind(wx.EVT_BUTTON, lambda event: self.find_donors())
        box.Add(self.tools, 0, wx.EXPAND | wx.TOP, self.FromDIP(8))
        self.chips = wx.WrapSizer(wx.HORIZONTAL, 0)  # 0: chips keep their size
        box.Add(self.chips, 0, wx.EXPAND | wx.TOP | wx.BOTTOM, self.FromDIP(8))
        return box
    def _offers_cards(self, bottom):
        box = wx.BoxSizer(wx.VERTICAL)
        box.Add(self._line_in(bottom), 0, wx.EXPAND)
        self.cards = wx.ScrolledWindow(bottom, style=wx.VSCROLL)
        self.cards.SetBackgroundColour(ui.WHITE)
        self.cards.SetScrollRate(0, self.FromDIP(24))
        self.cards.SetSizer(wx.BoxSizer(wx.VERTICAL))
        self.cards.Bind(wx.EVT_CHILD_FOCUS, lambda event: None)  # clicking a card must not scroll the list
        box.Add(self.cards, 1, wx.EXPAND)
        if shops.BROWSE_ONLY:
            others = wx.BoxSizer(wx.HORIZONTAL)
            others.Add(ui.label(bottom, "Not listed here? Look on"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, self.FromDIP(6))
            for name, url in shops.BROWSE_ONLY:
                other = ui.button(bottom, name, "open", "Opens %s's search in your browser" % name, small=True)
                other.Bind(wx.EVT_BUTTON, lambda event, u=url: self.browse(u))
                others.Add(other, 0, wx.LEFT, self.FromDIP(4))
            box.Add(others, 0, wx.TOP | wx.BOTTOM, self.FromDIP(10))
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
        self.save_button = ui.button(footer, "Save to board", "use",
                                     "Write the chosen shop and link in two hidden fields of each part (Vendor, Vendor Link)")
        row.Add(self.save_button, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, self.FromDIP(10))
        self.export_button = ui.button(footer, "Export BOM + PDF", "export",
                                       "The BOM for Excel and one PDF order list per shop", primary=True)
        row.Add(self.export_button, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, self.FromDIP(16))
        footer.SetSizer(row)
        self.export_button.Bind(wx.EVT_BUTTON, lambda event: self.on_export())
        self.save_button.Bind(wx.EVT_BUTTON, lambda event: self.on_save_board())
        return footer

    # one shop only

    def only_shop(self):
        return self.shop.GetStringSelection() if self.shop.GetSelection() > 0 else ""

    def on_shop(self, event):
        self.settings["only"] = self.only_shop()
        self.save_settings()
        self.shop_filter = ""
        for line in self.lines:
            line.only = self.only_shop()
        self.rerank()

    # where you are

    def place_in_use(self):
        return self.settings.get("place", "") if self.settings.get("near") else ""

    def km(self, shop):
        return places.km(self.place_in_use(), shop)

    def paint_near(self):
        on = bool(self.settings.get("near"))
        self.near.SetLabel("Nearest shop: on" if on else "Nearest shop: off")
        self.near.set_style("chip_on" if on else "chip")
        self.place.Enable(on)
        if self.near.GetContainingSizer():
            self.near.GetContainingSizer().Layout()

    def save_settings(self):
        try:
            search.save_json(self.settings_path, self.settings)
        except OSError:
            pass

    def on_near(self, event):
        self.settings["near"] = not self.settings.get("near")
        self.settings["place"] = self.place.GetStringSelection()
        self.save_settings()
        self.paint_near()
        self.rerank()

    def on_place(self, event):
        self.settings["place"] = self.place.GetStringSelection()
        self.save_settings()
        self.rerank()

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
        """Quantity and place can change the best pick."""
        boards = self.get_boards()
        saved = self.saved_choices()
        for line in self.lines:
            if line.matches or line.offers:
                searched = line.searched
                matches = self.rank_line(line, line.offers, boards)
                line.set_matches(matches, saved.get(line.part.key, ""), boards, self.km)
                line.searched = searched
        self.paint_parts()
        self.shown = None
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
        for line in self.lines:
            line.custom = self.saved_choices().get("words|" + line.part.key, "")
            line.only = self.only_shop()
        self.restore()
        self.selected = None
        self.paint_parts()
        if self.lines:
            self.parts.Select(0)
        else:
            self.status.SetLabel("No parts on this board yet.")
        self.start_search()

    def restore(self):
        """What the user chose last time: from this computer, else from the fields saved on the board."""
        first = self.project() not in self.choices  # never opened on this computer: read what the board remembers
        saved = self.choices.setdefault(self.project(), {})
        if first:
            state = bom.board_state(self.board)
            for line in self.lines:
                found = next((state[ref] for ref in line.part.refs if ref in state), None)
                if not found:
                    continue
                key = line.part.key
                if found["link"]:
                    saved[key] = found["link"]
                if found["qty"] and found["qty"] != line.part.quantity:
                    saved["qty|" + key] = found["qty"]
                if found["removed"]:
                    saved["skip|" + key] = 1
            self._save_choices()
        for line in self.lines:
            key = line.part.key
            line.per_board = int(saved.get("qty|" + key, 0) or 0)
            line.removed = bool(saved.get("skip|" + key))
        self.dnp = bom.dnp_count(self.board)

    # quantity per board, and leaving a part out

    def on_qty_typed(self, event):
        typed = self.qty.GetValue()
        digits = "".join(c for c in typed if c in "0123456789")
        if digits != typed:
            self.qty.ChangeValue(digits)
            self.qty.SetInsertionPointEnd()
        if self.selected and digits:
            self.set_per_board(self.selected, int(digits))

    def step_qty(self, change):
        line = self.selected
        if line:
            number = min(max((line.per_board or line.part.quantity) + change, 1), MAX_BOARDS)
            self.qty.ChangeValue(str(number))
            self.set_per_board(line, number)

    def set_per_board(self, line, number):
        number = min(max(number, 1), MAX_BOARDS)
        line.per_board = 0 if number == line.part.quantity else number
        saved = self.choices.setdefault(self.project(), {})
        if line.per_board:
            saved["qty|" + line.part.key] = line.per_board
        else:
            saved.pop("qty|" + line.part.key, None)
        self._save_choices()
        self.rerank()

    def toggle_removed(self):
        line = self.selected
        if not line:
            return
        line.removed = not line.removed
        saved = self.choices.setdefault(self.project(), {})
        if line.removed:
            saved["skip|" + line.part.key] = 1
        else:
            saved.pop("skip|" + line.part.key, None)
        self._save_choices()
        self.paint_part(self.lines.index(line))
        self.paint_summary()
        self.shown = None
        self.paint_offers()

    def on_save_board(self):
        try:
            count = bom.save_fields(self.board, self.lines)
        except Exception as error:
            wx.MessageBox("Souk could not write on the board:\n%s" % error, TITLE, wx.ICON_WARNING, self)
            return
        self.detail.SetLabel(
            "Shop and link written in %d part%s. Save your board (Ctrl+S) to keep them; Souk loads them next time." % (
                count, "" if count == 1 else "s") if count else "Nothing to save yet: no part has a product.")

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
        jobs = {line.part.key: [line.custom] if line.custom else match.queries(line.part) for line in self.lines}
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
            matches = self.rank_line(line, offers, boards)
            line.set_matches(matches, self.saved_choices().get(key, ""), boards, self.km, offers)
            line.searched = finished
            if finished:
                self.done.add(key)
            self.paint_part(number)
            if line is self.selected:
                self.paint_offers_soon()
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
        self.selected = None
        self.free, self.free_words = [], words
        self.free_waiting = len(self.searcher.shops)
        self.shop_filter = ""
        item = self.parts.GetFirstSelected()
        if item >= 0:
            self.parts.Select(item, False)
        old = self.searcher.remembered(words)
        if old:
            self.free = match.sort_search(words, [match.Match(offer, match.GOOD, "", 1) for offer in old])
        self.paint_offers()

        def on_shop(offers):
            wx.CallAfter(self._free_arrived, generation, offers)

        def work():
            self.searcher.search(words, on_shop)
            self.searcher.save()

        threading.Thread(target=work, daemon=True).start()

    def _free_arrived(self, generation, offers):
        if not self or generation != self.free_generation or self.selected:
            return
        self.free_waiting -= 1
        known = {m.offer.url: m for m in self.free}
        for offer in offers:
            known[offer.url] = match.Match(offer, match.GOOD, "", 1)
        self.free = match.sort_search(self.free_words, list(known.values()))
        self.paint_offers_soon()

    def back_to_board(self):
        self.query.ChangeValue("")
        self.free_generation += 1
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
        stock = ""
        if line.removed:
            shop, price, colour = "removed", "", ui.MUTED
        elif choice:
            shop, price = choice.offer.shop, money(line.total(boards))
            stock = {True: "Yes", None: "Ask", False: "No"}[choice.offer.stock]
            colour = ui.RED if choice.offer.stock is False else ui.AMBER if choice.verdict == match.CHECK else ui.BLACK
        elif not line.searched:
            shop, price, colour = "searching...", "", ui.MUTED
        else:
            shop = "your choice" if line.matches else "not sold there" if line.only else "not found"
            price, colour = "", ui.RED
        self.parts.SetItem(number, 2, shop)
        self.parts.SetItem(number, 3, stock)
        self.parts.SetItem(number, 4, price)
        self.parts.SetItemTextColour(number, colour)
        url = choice.offer.image if choice else ""
        self.parts.picture(number, url, lambda: self.paint_part(number))

    def paint_summary(self):
        boards = self.get_boards()
        summary = bom.totals(self.lines, boards)
        self.total.SetLabel("%s TND" % money(summary["total"]))
        head = "%d of %d parts found" % (summary["found"], summary["lines"])
        if self.only_shop():
            head += " at %s" % self.only_shop()
        if self.searching:
            head = "Searching %d shops.  %s so far" % (len(self.searcher.shops), head)
        if summary["check"]:
            head += ",  %d to check" % summary["check"]
        if self.dnp:
            head += ",  %d Do Not Populate skipped" % self.dnp
        self.status.SetLabel(head)
        if not self.exporting:
            by_shop = "   ".join("%s %s" % (name, money(value))
                                 for name, value in sorted(summary["per_shop"].items(), key=lambda item: -item[1]))
            down = self.searcher.unreachable()
            if down:
                by_shop = "Not answering: %s.   %s" % (", ".join(down), by_shop)
            self.detail.SetLabel(by_shop)
        self.Layout()

    def offers_now(self):
        only = self.only_shop()
        if not self.selected:
            return [m for m in self.free if not only or m.offer.shop == only]
        line = self.selected
        items = list(line.matches) + list(line.donors)
        if self.show_others:
            items += line.others()
        seen, unique = set(), []
        for found in items:
            if found.offer.url not in seen and line.sold_by(found.offer.shop):
                seen.add(found.offer.url)
                unique.append(found)
        return unique

    def rank_line(self, line, offers, boards):
        """Normal matching, or, when the user said what the part is, their words decide."""
        if line.custom:
            wanted = match.plain(line.custom).split()
            found = []
            for offer in offers:
                title = match.plain(offer.name)
                ok = all(word in title for word in wanted)
                found.append(match.Match(offer, match.GOOD if ok else match.CHECK,
                                         "" if ok else "the title does not contain all your words", 1))
            return sorted(found, key=lambda m: match.quality(m) + (m.cost(line.needed(boards)), m.offer.shop))
        return match.rank(line.part, offers, boards)

    def on_retarget(self, event=None):
        """The user says what the part really is: search those words for this part only."""
        line = self.selected
        words = self.retarget.GetValue().strip()
        if not line or not words:
            return
        line.custom = words
        self.choices.setdefault(self.project(), {})["words|" + line.part.key] = words
        self._save_choices()
        line.offers, line.matches, line.donors, line.choice, line.searched = [], [], [], None, False
        self.paint_part(self.lines.index(line))
        self.shown = None
        self.paint_offers()

        def work():
            found = self.searcher.search(words)
            self.searcher.save()
            wx.CallAfter(self._retarget_arrived, line, words, found)

        threading.Thread(target=work, daemon=True).start()

    def _retarget_arrived(self, line, words, found):
        if not self or line.custom != words:
            return
        boards = self.get_boards()
        saved = self.saved_choices().get(line.part.key, "")
        line.set_matches(self.rank_line(line, found, boards), saved, boards, self.km, found)
        self.paint_part(self.lines.index(line))
        self.paint_summary()
        self.shown = None
        self.paint_offers()

    def _save_choices(self):
        try:
            search.save_json(self.choices_path, self.choices)
        except OSError:
            pass

    def best_pick(self):
        """Forget the user's choice for this part and pick again."""
        line = self.selected
        if not line:
            return
        saved = self.choices.get(self.project(), {})
        saved.pop(line.part.key, None)
        saved.pop("words|" + line.part.key, None)
        self._save_choices()
        line.donors = []
        if line.custom:  # back to what Souk understood: search again with its own words
            line.custom = ""
            line.offers, line.matches, line.choice, line.searched = [], [], None, False
            self.retarget.ChangeValue("")
            self.paint_part(self.lines.index(line))
            self.start_search()
            return
        matches = match.rank(line.part, line.offers, self.get_boards())
        line.set_matches(matches, "", self.get_boards(), self.km)
        self.paint_part(self.lines.index(line))
        self.paint_summary()
        self.shown = None
        self.paint_offers()

    def toggle_others(self):
        self.show_others = not self.show_others
        self.shown = None
        self.paint_offers()

    def find_donors(self):
        """Search the shops for modules that carry this part. A button, because it asks every shop again."""
        line = self.selected
        if not line:
            return
        ideas = match.donors(line.part)
        self.donor_button.Enable(False)
        self.detail.SetLabel("Looking for modules that carry %s..." % line.part.value)
        generation = self.generation

        def work():
            found = {}
            for words, what, must in ideas:
                for offer in self.searcher.search(words):
                    title = match.plain(offer.name)
                    squeezed = re.sub(r"[^a-z0-9]", "", title)
                    if offer.stock is False or not (re.search(must, title) or re.search(must, squeezed)):
                        continue
                    found[offer.url] = match.Match(offer, match.CHECK,
                                                   "donor: take the part off this board. " + what, 1)
            self.searcher.save()
            wx.CallAfter(self._donors_arrived, line, sorted(
                found.values(), key=lambda m: (match.STOCK_ORDER[m.offer.stock], m.offer.price)))

        threading.Thread(target=work, daemon=True).start()

    def _donors_arrived(self, line, found):
        if not self:
            return
        line.donors = found[:12]
        self.donor_button.Enable(True)
        self.detail.SetLabel("%d module%s found that may carry it." % (len(found), "" if len(found) == 1 else "s")
                             if found else "No module found for it.")
        self.shown = None
        self.paint_offers()

    def paint_offers_soon(self):
        """Results arrive in bursts: redraw the cards at most a few times a second."""
        if not self.rebuild_timer or not self.rebuild_timer.IsRunning():
            self.rebuild_timer = wx.CallLater(250, self.paint_offers)

    def paint_offers(self):
        if not self:
            return
        line = self.selected
        offers = self.offers_now()
        if line:
            self.title.SetLabel(line.part.title)
            self.refs.SetLabel(self._refs_text(line).upper())
            self.reason.SetLabel("Left out of your BOM and the order lists" if line.removed
                                 else line.reason if line.choice else "")
            self.edit_row.ShowItems(True)
            if not self.qty.HasFocus():
                self.qty.ChangeValue(str(line.per_board or line.part.quantity))
            self.remove_button.SetLabel("Put back in BOM" if line.removed else "Remove from BOM")
            ideas = match.donors(line.part)
            weak = not line.choice or line.choice.offer.stock is False
            width = max(self.FromDIP(300), self.cards.GetSize().width - self.FromDIP(24))
            if line.only and not line.choice and line.searched:
                self.hint.SetLabel("%s does not sell it. Pick \"All shops\" at the top to find it elsewhere." % line.only)
            elif ideas and weak:
                self.hint.SetLabel(("Not available? " if line.choice else "Not found? ") + ideas[0][1] + " "
                                   "Using a module means taking the part off it with a soldering iron or hot air.")
            elif weak and line.searched:
                self.hint.SetLabel("Not available. Use \"Show other products\" to pick a close one by hand.")
            else:
                self.hint.SetLabel("")
            self.hint.SetForegroundColour(ui.RED if weak else ui.AMBER)  # red: not available
            self.hint.Wrap(width)
            self.hint.SetMinSize(self.hint.GetBestSize())
            self.retarget_row.ShowItems(True)
            if self.retarget.GetValue() != line.custom and not self.retarget.HasFocus():
                self.retarget.ChangeValue(line.custom)
            self.best_button.Show(bool(line.custom or (line.choice and line.reason == "Your choice")))
            self.others_button.SetLabel("Hide other products" if self.show_others else "Show other products")
            self.others_button.Show(self.show_others or bool(line.others()))
            self.donor_button.Show(bool(ideas))
            self.donor_button.SetLabel("Find a module with it" if not line.donors else "Search modules again")
        elif self.free_words:
            self.title.SetLabel(self.free_words)
            words = "%d products from %d shops" % (len(offers), len({m.offer.shop for m in offers}))
            if self.free_waiting > 0:
                words += ",  still asking %d" % self.free_waiting
            self.refs.SetLabel(words.upper())
            self.reason.SetLabel("")
            for widget in (self.best_button, self.others_button, self.donor_button):
                widget.Show(False)
            self.retarget_row.ShowItems(False)
            self.edit_row.ShowItems(False)
            self.hint.SetLabel("")
        wx.CallAfter(self.Layout)
        counts = {}
        for found in offers:
            counts[found.offer.shop] = counts.get(found.offer.shop, 0) + 1
        if self.shop_filter not in counts:
            self.shop_filter = ""
        visible = [m for m in offers if not self.shop_filter or m.offer.shop == self.shop_filter]
        width = self.cards.GetClientSize().width
        state = ([m.offer.url for m in visible[:MAX_CARDS]], line.choice.offer.url if line and line.choice else "",
                 line.reason if line else "", self.shop_filter, sorted(counts.items()), self.place_in_use(),
                 self.get_boards(), bool(line and line.searched), self.free_waiting > 0, self.show_others,
                 len(line.donors) if line else 0, self.only_shop(), line.per_board if line else 0, width // 40)
        if state == self.shown:
            self.Layout()
            return
        self.shown = state
        self.Freeze()
        try:
            self._paint_chips(counts, len(offers))
            self._paint_cards(visible[:MAX_CARDS], line)
        finally:
            self.Thaw()
        self.Layout()
        self.right_side_changed()

    def right_side_changed(self):
        """Buttons that were removed leave pieces on screen unless the whole area is painted again."""
        def repaint():
            if self:
                self.Layout()
                self.RefreshRect(self.cards.GetParent().GetRect(), True)
                self.Refresh(True)
                self.Update()

        wx.CallAfter(repaint)

    def _paint_chips(self, counts, total):
        self.chips.Clear(True)
        if len(counts) < 2:
            return
        for shop, count in [("", total)] + sorted(counts.items(), key=lambda item: -item[1]):
            chip = ui.button(self.top, "%s  %d" % (shop or "All shops", count), small=True,
                             style="chip_on" if shop == self.shop_filter else "chip")
            chip.Bind(wx.EVT_BUTTON, lambda event, s=shop: wx.CallAfter(self.filter_shop, s))
            self.chips.Add(chip, 0, wx.RIGHT | wx.BOTTOM, self.FromDIP(6))

    def _paint_cards(self, visible, line):
        self.cards.DestroyChildren()
        sizer = self.cards.GetSizer()
        sizer.Clear()
        # leave room for the scroll bar, which appears once the cards are in
        width = self.cards.GetSize().width - wx.SystemSettings.GetMetric(wx.SYS_VSCROLL_X, self.cards) - 2
        for found in visible:
            sizer.Add(OfferCard(self.cards, self, found, line, width), 0, wx.EXPAND)
        if not visible:
            if (line and not line.searched) or (not line and self.free_waiting > 0):
                words = "Asking the shops..."
            elif line:
                words = ("Nothing at %s for this part." % line.only if line.only
                         else "No shop sells this part. Try the search box, or the shops below.")
            elif self.free_words:
                words = "Nothing found. Try a part number, or a French name such as \"condensateur\"."
            else:
                words = ""
            sizer.Add(ui.text(self.cards, words, 10, colour=ui.MUTED), 0, wx.ALL, self.FromDIP(20))
        sizer.Layout()
        self.cards.FitInside()
        self.cards.Scroll(0, 0)

    def on_cards_resized(self, event):
        event.Skip()
        if self.shown and self.shown[-1] != self.cards.GetClientSize().width // 40:
            self.paint_offers_soon()

    def filter_shop(self, shop):
        self.shop_filter = shop
        self.paint_offers()

    def _refs_text(self, line):
        refs = ", ".join(line.part.refs)
        if len(refs) > 60:
            refs = refs[:60].rsplit(",", 1)[0] + "..."
        return "%d needed  /  %s" % (line.needed(self.get_boards()), refs)

    # actions

    def on_part(self, event):
        row = event.GetIndex()
        if not 0 <= row < len(self.lines):
            return
        self.free_generation += 1
        self.free_words = ""
        self.selected = self.lines[row]
        self.shop_filter = ""
        self.show_others = False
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

    def use_offer(self, found):
        line = self.selected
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
        self.paint_offers()

    def open_page(self, found):
        if found and found.offer.url.startswith(("https://", "http://")):
            webbrowser.open(found.offer.url)

    def whatsapp(self, found):
        offer = found.offer
        message = "Bonjour, avez-vous ce produit en stock ?\n%s\n%s" % (offer.name, offer.url)
        link = places.whatsapp_link(offer.shop, message)
        if link:
            webbrowser.open(link)

    def copy(self, words):
        if wx.TheClipboard.Open():
            wx.TheClipboard.SetData(wx.TextDataObject(words))
            wx.TheClipboard.Close()
            self.detail.SetLabel("Copied %s" % words)

    def browse(self, url):
        if self.selected:
            words = match.queries(self.selected.part)[0]
        else:
            words = self.query.GetValue().strip()
        webbrowser.open(url % shops.quote(words))

    def on_export(self):
        if self.exporting:
            return
        if self.searching:
            if wx.MessageBox("The search is not finished. Export what is found so far?", TITLE,
                             wx.YES_NO | wx.ICON_QUESTION, self) != wx.YES:
                return
        printer = pdf.browser()
        try:
            csv_path, page, sheets = bom.export(self.project(), self.lines, self.get_boards(), pdf_links=bool(printer))
        except PermissionError:
            wx.MessageBox("Close the BOM file in Excel, then export again.", TITLE, wx.ICON_WARNING, self)
            return
        except Exception as error:
            wx.MessageBox(str(error), TITLE, wx.ICON_WARNING, self)
            return
        folder = os.path.dirname(csv_path)
        if not printer or not sheets:
            self.detail.SetLabel("Saved in %s: the BOM and %d order lists." % (os.path.basename(folder), len(sheets)))
            open_folder(folder)
            return
        self.exporting = True
        self.export_button.Enable(False)
        self.detail.SetLabel("Making %d PDF order list%s..." % (len(sheets), "" if len(sheets) == 1 else "s"))

        def work():
            made = pdf.make(sheets)
            wx.CallAfter(self._exported, folder, len(sheets), len(made))

        threading.Thread(target=work, daemon=True).start()

    def _exported(self, folder, wanted, made):
        if not self:
            return
        self.exporting = False
        self.export_button.Enable(True)
        words = "Saved in %s: the BOM for Excel and %d PDF order list%s, one per shop." % (
            os.path.basename(folder), made, "" if made == 1 else "s")
        if made < wanted:
            words += " %d PDF could not be made; the web pages are there." % (wanted - made)
        self.detail.SetLabel(words)
        open_folder(folder)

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
