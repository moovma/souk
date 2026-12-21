"""Colours (Moovma: black, white, acid green), icons and small widgets."""

import hashlib
import io
import math
import os
import sys
import tarfile
from concurrent.futures import ThreadPoolExecutor

import wx

from . import search, shops

# wx.WHITE and friends are empty inside KiCad's Python, so every colour is spelled out
WHITE = wx.Colour(0xFF, 0xFF, 0xFF)
BLACK = wx.Colour(0x00, 0x00, 0x00)
ACID = wx.Colour(0xCC, 0xFF, 0x00)
MUTED = wx.Colour(0x6B, 0x6B, 0x6B)
LINE = wx.Colour(0xDE, 0xDE, 0xDE)
PAGE = wx.Colour(0xF4, 0xF4, 0xF2)
GREEN = wx.Colour(0x2E, 0x7D, 0x00)
AMBER = wx.Colour(0x9A, 0x62, 0x00)
RED = wx.Colour(0xC2, 0x25, 0x1A)
SOFT = wx.Colour(0x9A, 0x9A, 0x9A)  # muted text on black
ACID_SOFT = wx.Colour(0xF2, 0xFF, 0xC2)  # the best pick in a list
WHATSAPP = wx.Colour(0x1D, 0xA8, 0x51)


def _path(gc, points, close=False):
    path = gc.CreatePath()
    path.MoveToPoint(*points[0])
    for point in points[1:]:
        path.AddLineToPoint(*point)
    if close:
        path.CloseSubpath()
    return path


def _draw(gc, name, colour):
    """Icons on a 24 x 24 grid."""
    gc.SetPen(gc.CreatePen(wx.GraphicsPenInfo(colour).Width(2.2).Cap(wx.CAP_ROUND).Join(wx.JOIN_ROUND)))
    gc.SetBrush(wx.Brush(wx.Colour(0, 0, 0, 0)))
    line = lambda *points: gc.StrokePath(_path(gc, points))
    if name == "search":
        gc.DrawEllipse(3, 3, 13, 13)
        line((14.5, 14.5), (21, 21))
    elif name == "refresh":
        path = gc.CreatePath()
        path.AddArc(12, 12, 8, math.radians(-30), math.radians(280), True)
        gc.StrokePath(path)
        line((14.5, 2), (14, 5.5), (17.5, 6.5))
    elif name == "open":
        line((10, 5), (4, 5), (4, 20), (19, 20), (19, 14))
        line((14, 4), (20, 4), (20, 10))
        line((20, 4), (11, 13))
    elif name == "export":
        line((12, 3), (12, 15))
        line((7, 10), (12, 15), (17, 10))
        line((4, 17), (4, 21), (20, 21), (20, 17))
    elif name == "use":
        line((4, 13), (9, 18), (20, 6))
    elif name == "minus":
        line((5, 12), (19, 12))
    elif name == "plus":
        line((5, 12), (19, 12))
        line((12, 5), (12, 19))
    elif name == "chat":
        path = gc.CreatePath()
        path.AddArc(12, 11.5, 8.5, math.radians(130), math.radians(120), True)
        path.AddLineToPoint(4, 21)
        path.CloseSubpath()
        gc.StrokePath(path)
    elif name == "copy":
        gc.DrawRoundedRectangle(8, 8, 12, 12, 2)
        line((5, 15), (4, 15), (4, 4), (15, 4), (15, 5))
    elif name == "chip":
        gc.DrawRoundedRectangle(6, 6, 12, 12, 2)
        for i in (9, 12, 15):
            line((i, 2.5), (i, 6))
            line((i, 18), (i, 21.5))
            line((2.5, i), (6, i))
            line((18, i), (21.5, i))


def icon(window, name, size=16, colour=BLACK):
    pixels = window.FromDIP(size)
    bitmap = wx.Bitmap.FromRGBA(pixels, pixels, 0, 0, 0, 0)
    dc = wx.MemoryDC(bitmap)
    gc = wx.GraphicsContext.Create(dc)
    gc.Scale(pixels / 24.0, pixels / 24.0)
    _draw(gc, name, colour)
    del gc
    dc.SelectObject(wx.NullBitmap)
    return bitmap


FONTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
_faces = {}


def _load_fonts():
    """The website's fonts travel with the plugin (SIL Open Font License, see fonts/OFL.txt)."""
    if sys.platform != "win32":
        return  # elsewhere they are used when installed, with close fonts otherwise
    import ctypes

    for name in os.listdir(FONTS):
        if name.endswith(".ttf"):
            ctypes.windll.gdi32.AddFontResourceExW(os.path.join(FONTS, name), 0x10, 0)  # 0x10: this program only


def _face(*names):
    for name in names:
        if wx.FontEnumerator.IsValidFacename(name):
            return name
    return ""


def font(kind, points, bold=False, italic=False):
    """kind: serif (titles), sans (text), mono (labels), like www.moovma.tn."""
    if not _faces:
        try:
            _load_fonts()
        except Exception:
            pass
        _faces.update(
            serif=_face("DM Serif Display", "Georgia"),
            sans=_face("Manrope", "Segoe UI", "Arial"),
            sans_bold=_face("Manrope SemiBold"),
            mono=_face("DM Mono", "Consolas", "Courier New"),
            mono_bold=_face("DM Mono Medium"),
        )
    face = _faces.get(kind + "_bold") if bold else None
    info = wx.FontInfo(points).FaceName(face or _faces[kind]).Italic(italic)
    if bold and not face:
        info = info.Bold()
    return wx.Font(info)


def text(parent, label="", points=10, bold=False, colour=BLACK, kind="sans"):
    widget = wx.StaticText(parent, label=label)
    widget.SetFont(font(kind, points, bold))
    widget.SetForegroundColour(colour)
    widget.SetBackgroundColour(parent.GetBackgroundColour())
    return widget


def label(parent, words, number="", colour=MUTED):
    """Section label like the website: 01   YOUR BOARD"""
    row = wx.BoxSizer(wx.HORIZONTAL)
    if number:
        ink = WHITE if parent.GetBackgroundColour() == BLACK else BLACK
        row.Add(text(parent, number, 8, colour=ink, kind="mono"), 0, wx.RIGHT, parent.FromDIP(18))
    row.Add(text(parent, words.upper(), 8, colour=colour, kind="mono"))
    return row


# pill styles: background, border, ink; then the same when the mouse is over it
STYLES = {
    "outline": ((WHITE, BLACK, BLACK), (BLACK, BLACK, WHITE)),
    "primary": ((ACID, ACID, BLACK), (BLACK, BLACK, ACID)),
    "dark": ((BLACK, BLACK, WHITE), (ACID, ACID, BLACK)),
    "whatsapp": ((WHATSAPP, WHATSAPP, WHITE), (BLACK, BLACK, WHITE)),
    "flat": ((PAGE, PAGE, BLACK), (ACID, ACID, BLACK)),
    "chip": ((WHITE, LINE, BLACK), (WHITE, BLACK, BLACK)),
    "chip_on": ((BLACK, BLACK, WHITE), (BLACK, BLACK, WHITE)),
}


class Pill(wx.Control):
    """The website's pill button."""

    def __init__(self, parent, label="", icon_name=None, tip="", style="outline", small=False, round_only=False):
        super().__init__(parent, style=wx.BORDER_NONE)
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.icon_name = icon_name
        self.style = style
        self.small = small
        self.hover = self.down = False
        self.icons = {}
        self.round_only = round_only
        self.SetFont(font("mono", 10 if style == "primary" and not small else 8, bold=style == "primary"))
        if tip:
            self.SetToolTip(tip)
        self.SetCursor(wx.Cursor(wx.CURSOR_HAND))
        self.SetLabel(label)
        self.Bind(wx.EVT_PAINT, self.on_paint)
        self.Bind(wx.EVT_ENTER_WINDOW, lambda e: self._state(hover=True))
        self.Bind(wx.EVT_LEAVE_WINDOW, lambda e: self._state(hover=False, down=False))
        self.Bind(wx.EVT_LEFT_DOWN, lambda e: self._state(down=True))
        self.Bind(wx.EVT_LEFT_UP, self.on_up)

    def SetLabel(self, label):
        self.label = label.upper()
        height = self.FromDIP(26 if self.small else (44 if self.style == "primary" else 32))
        if self.round_only:
            width = height
        else:
            padding = 26 if self.small else 40
            width = self.GetTextExtent(self.label)[0] + self.FromDIP(padding + (20 if self.icon_name else 0))
        self.SetInitialSize((width, height))
        self.SetMinSize((width, height))
        self.Refresh()

    def set_style(self, style):
        self.style = style
        self.Refresh()

    def _state(self, **changes):
        for name, value in changes.items():
            setattr(self, name, value)
        self.Refresh()

    def Enable(self, enable=True):
        result = super().Enable(enable)
        self.Refresh()
        return result

    def on_up(self, event):
        clicked = self.down and self.IsEnabled()
        self._state(down=False)
        if clicked:
            command = wx.CommandEvent(wx.wxEVT_BUTTON, self.GetId())
            command.SetEventObject(self)
            self.GetEventHandler().ProcessEvent(command)

    def on_paint(self, event):
        dc = wx.AutoBufferedPaintDC(self)
        dc.SetBackground(wx.Brush(self.GetParent().GetBackgroundColour()))
        dc.Clear()
        gc = wx.GraphicsContext.Create(dc)
        width, height = self.GetClientSize()
        if self.IsEnabled():
            fill, border, ink = STYLES[self.style][1 if self.hover else 0]
        else:
            fill, border, ink = WHITE, LINE, wx.Colour(0xB0, 0xB0, 0xB0)
        gc.SetBrush(wx.Brush(fill))
        gc.SetPen(wx.Pen(border, 1))
        gc.DrawRoundedRectangle(0.5, 0.5, width - 1.5, height - 1.5, (height - 1.5) / 2.0)
        bitmap = None
        if self.icon_name:
            key = ink.GetRGB()
            bitmap = self.icons.get(key) or self.icons.setdefault(key, icon(self, self.icon_name, 14 if self.small else 16, ink))
        gc.SetFont(self.GetFont(), ink)
        text_width, text_height = gc.GetTextExtent(self.label) if self.label else (0, 0)
        gap = self.FromDIP(7) if bitmap and self.label else 0
        size = bitmap.GetWidth() if bitmap else 0
        x = (width - size - gap - text_width) / 2.0
        if bitmap:
            gc.DrawBitmap(bitmap, x, (height - bitmap.GetHeight()) / 2.0, bitmap.GetWidth(), bitmap.GetHeight())
        if self.label:
            gc.DrawText(self.label, x + size + gap, (height - text_height) / 2.0)


def button(parent, label, icon_name=None, tip="", primary=False, style=None, small=False):
    return Pill(parent, label, icon_name, tip, style or ("primary" if primary else "outline"), small, round_only=not label)


class Fade(wx.Control):
    """Black turning into acid green through a field of curvy tiles: solid shapes first, thin outlines last."""

    def __init__(self, parent, width=260, tile=13):
        super().__init__(parent, style=wx.BORDER_NONE)
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.tile = tile
        self.SetMinSize((self.FromDIP(width), -1))
        self.Bind(wx.EVT_PAINT, self.on_paint)
        self.Bind(wx.EVT_SIZE, lambda event: (self.Refresh(), event.Skip()))

    def on_paint(self, event):
        import random

        dc = wx.AutoBufferedPaintDC(self)
        width, height = self.GetClientSize()
        dc.SetBackground(wx.Brush(ACID))
        dc.Clear()
        gc = wx.GraphicsContext.Create(dc)
        size = float(self.FromDIP(self.tile))
        columns, rows = int(math.ceil(width / size)) + 1, int(math.ceil(height / size)) + 1
        random.seed(7)
        fade = gc.CreateLinearGradientBrush(0, 0, width, 0, wx.Colour(0, 0, 0, 255), wx.Colour(0, 0, 0, 0))
        gc.SetBrush(fade)
        gc.SetPen(wx.TRANSPARENT_PEN)
        gc.DrawRectangle(0, 0, width, height)
        half = size / 2.0
        thickest = size * 0.62
        pens = {}
        for column in range(columns):
            # the stroke thins smoothly from left to right: solid shapes, then lines, then hair lines
            across = (column + 0.5) / (columns - 1.0)
            amount = max(0.0, 1.0 - across) ** 1.6
            weight = max(1.0, thickest * amount)
            # the last stretch fades out completely, so the lines dissolve into the green block
            alpha = int(255 * min(1.0, max(0.0, (1.0 - across) / 0.3)) ** 1.2)
            key = (round(weight, 1), alpha // 8)
            pen = pens.get(key)
            if pen is None:
                pen = pens[key] = wx.Pen(wx.Colour(0, 0, 0, alpha), int(round(weight)) if weight >= 2 else 1)
                pen.SetCap(wx.CAP_ROUND)
            gc.SetPen(pen)
            for row in range(rows):
                flip = random.random() < 0.5
                x, y = column * size, row * size
                path = gc.CreatePath()
                if not flip:
                    path.AddArc(x, y, half, 0, math.pi / 2, True)
                    path.MoveToPoint(x + size / 2.0, y + size)
                    path.AddArc(x + size, y + size, half, math.pi, 1.5 * math.pi, True)
                else:
                    path.AddArc(x + size, y, half, math.pi / 2, math.pi, True)
                    path.MoveToPoint(x, y + size / 2.0)
                    path.AddArc(x, y + size, half, 1.5 * math.pi, 2 * math.pi, True)
                gc.StrokePath(path)


class Stepper(wx.Panel):
    """One rounded pill: a round minus, the number you can type, a round plus."""

    def __init__(self, parent, value="1", digits=5, less="One board less", more="One board more"):
        super().__init__(parent)
        self.SetBackgroundColour(PAGE)
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.minus = Pill(self, "", "minus", less, style="flat", small=True, round_only=True)
        self.plus = Pill(self, "", "plus", more, style="flat", small=True, round_only=True)
        self.field = wx.TextCtrl(self, value=value, style=wx.TE_CENTRE | wx.BORDER_NONE,
                                 size=(self.FromDIP(14 + 9 * digits), -1))
        self.field.SetFont(font("sans", 12, bold=True))
        self.field.SetBackgroundColour(PAGE)
        self.field.SetMaxLength(digits)
        row = wx.BoxSizer(wx.HORIZONTAL)
        gap = self.FromDIP(7)  # far enough in that the square corners of the buttons stay inside the pill
        row.Add(self.minus, 0, wx.ALL, gap)
        row.Add(self.field, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT | wx.RIGHT, self.FromDIP(4))
        row.Add(self.plus, 0, wx.ALL, gap)
        self.SetSizer(row)
        self.Bind(wx.EVT_PAINT, self.on_paint)

    def on_paint(self, event):
        dc = wx.AutoBufferedPaintDC(self)
        dc.SetBackground(wx.Brush(self.GetParent().GetBackgroundColour()))
        dc.Clear()
        gc = wx.GraphicsContext.Create(dc)
        width, height = self.GetClientSize()
        gc.SetBrush(wx.Brush(PAGE))
        gc.SetPen(wx.TRANSPARENT_PEN)
        gc.DrawRoundedRectangle(0, 0, width, height, height / 2.0)


class Badge(wx.Control):
    """A small coloured label: IN STOCK, OUT OF STOCK..."""

    def __init__(self, parent, words, fill, ink):
        super().__init__(parent, style=wx.BORDER_NONE)
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.words, self.fill, self.ink = words.upper(), fill, ink
        self.SetFont(font("mono", 7, bold=True))
        width = self.GetTextExtent(self.words)[0] + self.FromDIP(16)
        self.SetInitialSize((width, self.FromDIP(20)))
        self.Bind(wx.EVT_PAINT, self.on_paint)

    def on_paint(self, event):
        dc = wx.AutoBufferedPaintDC(self)
        dc.SetBackground(wx.Brush(self.GetParent().GetBackgroundColour()))
        dc.Clear()
        gc = wx.GraphicsContext.Create(dc)
        width, height = self.GetClientSize()
        gc.SetBrush(wx.Brush(self.fill))
        gc.SetPen(wx.Pen(self.fill, 1))
        gc.DrawRoundedRectangle(0, 0, width - 1, height - 1, (height - 1) / 2.0)
        gc.SetFont(self.GetFont(), self.ink)
        text_width, text_height = gc.GetTextExtent(self.words)
        gc.DrawText(self.words, (width - text_width) / 2.0, (height - text_height) / 2.0)


STOCK = {  # words, background, ink
    True: ("In stock", wx.Colour(0xE3, 0xF6, 0xDA), wx.Colour(0x1E, 0x6B, 0x00)),
    None: ("Ask the shop", wx.Colour(0xEE, 0xEE, 0xEE), wx.Colour(0x55, 0x55, 0x55)),
    False: ("Out of stock", wx.Colour(0xFB, 0xE3, 0xE0), wx.Colour(0xB0, 0x20, 0x16)),
}


def stock_badge(parent, stock):
    words, fill, ink = STOCK[stock]
    return Badge(parent, words, fill, ink)


def panel(parent, colour=WHITE):
    widget = wx.Panel(parent)
    widget.SetBackgroundColour(colour)
    return widget


def square(image, size):
    """Fit a picture in a white square."""
    ratio = min(size / float(image.GetWidth()), size / float(image.GetHeight()))
    width, height = max(1, int(image.GetWidth() * ratio)), max(1, int(image.GetHeight() * ratio))
    scaled = image.Scale(width, height, wx.IMAGE_QUALITY_HIGH)
    bitmap = wx.Bitmap(size, size)
    dc = wx.MemoryDC(bitmap)
    dc.SetBackground(wx.Brush(WHITE))
    dc.Clear()
    dc.DrawBitmap(wx.Bitmap(scaled), (size - width) // 2, (size - height) // 2, True)
    dc.SelectObject(wx.NullBitmap)
    return bitmap


def kicad_logo(size):
    """The logo from the KiCad that is running (nothing of KiCad's is shipped with the plugin)."""
    base = os.path.dirname(os.path.dirname(sys.executable))
    try:
        with tarfile.open(os.path.join(base, "share", "kicad", "resources", "images.tar.gz")) as archive:
            names = {name.split("/")[-1]: name for name in archive.getnames()}
            data = archive.extractfile(names.get("icon_kicad_dark_128.png") or names["icon_kicad_128.png"]).read()
        image = wx.Image(io.BytesIO(data))
        return wx.Bitmap(image.Scale(size, size, wx.IMAGE_QUALITY_HIGH))
    except Exception:
        return None


class Pictures:
    """Product photos, downloaded from the shops in the background and kept on disk."""

    def __init__(self):
        self.folder = os.path.join(search.data_folder(), "images")
        os.makedirs(self.folder, exist_ok=True)
        self.images = {}  # url -> wx.Image or None
        self.waiting = {}  # url -> callbacks
        self.pool = ThreadPoolExecutor(max_workers=4)

    def get(self, url, ready):
        """Return the picture now if known, else None and call ready() when it arrives."""
        if not url.startswith("https://"):
            return None
        if url in self.images:
            return self.images[url]
        if url in self.waiting:
            self.waiting[url].append(ready)
        else:
            self.waiting[url] = [ready]
            self.pool.submit(self._download, url)
        return None

    def _download(self, url):
        path = os.path.join(self.folder, hashlib.sha1(url.encode("utf-8")).hexdigest())
        data = None
        try:
            if os.path.exists(path):
                with open(path, "rb") as f:
                    data = f.read()
            else:
                data = shops.fetch(url, {"Accept": "image/jpeg,image/png,image/webp"})
                with open(path, "wb") as f:
                    f.write(data)
        except Exception:
            pass
        wx.CallAfter(self._arrived, url, data)

    def _arrived(self, url, data):
        image = None
        if data:
            quiet = wx.LogNull()  # an unreadable picture must not open an error box
            image = wx.Image(io.BytesIO(data))
            del quiet
            if not image.IsOk():
                image = None
        self.images[url] = image
        for ready in self.waiting.pop(url, []):
            try:
                ready()
            except RuntimeError:  # the window is gone
                pass
