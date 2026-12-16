"""Small pieces of the sheet kit that screens build in Python: labels that hug
or fill their width, pill and round buttons, and a segmented control. Shared
by the Nanoleaf and Pi-hole screens."""

from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label

from components.Sheet.sheetkit import (
    KitButton, KitCircleButton, KitTap, glyph, label, paint, with_alpha,
)

CLEAR = [0, 0, 0, 0]


def _text(text, c, size, color="text", extra=True, **kw):
    """A label that hugs its text (no text_size), for short single lines."""
    lbl = Label(text=text, color=c[color] if isinstance(color, str) else color,
                font_name="NunitoExtraBold" if extra else "Nunito", bold=not extra,
                font_size=sp(size), size_hint=(None, None), **kw)
    lbl.bind(texture_size=lambda w, ts: setattr(w, "size", ts))
    lbl.texture_update()
    lbl.size = lbl.texture_size
    return lbl


def _line(text, c, size, color="text", extra=True, **kw):
    """A one-line label that fills its width and shortens with '...'."""
    return label(text, c, size=size, color=color, extra=extra, bold=not extra, shorten=True,
                 shorten_from="right", **kw)


def pill(c, text, icon, cb, kind="quiet", height=dp(44)):
    if kind == "accent":
        fill, fg = c["accent"], c["on_accent"]
    elif kind == "danger":
        fill, fg = with_alpha(c["danger"], 0.16), c["danger"]
    elif kind == "dangerfill":
        fill, fg = c["danger"], c["on_accent"]
    else:
        fill, fg = with_alpha(c["text"], 0.10), c["text"]
    b = KitButton(text=text, glyph=glyph(icon) if icon else "", height=height, fill_color=fill,
                  label_color=fg)
    b.tap_callback = cb
    return b


def circle(c, icon, size, cb):
    b = KitCircleButton(size_hint=(None, None), size=(size, size), glyph=glyph(icon),
                        fill_color=with_alpha(c["text"], 0.10), label_color=c["text"])
    b.tap_callback = cb
    b.pos_hint = {"center_y": 0.5}
    return b


class SegOption(KitTap, Label):
    pass


def segmented(c, labels, index, on_pick, height=dp(40), font=14, width=None):
    """A pill of options, the chosen one filled in the text colour. With a
    width, the options share it equally."""
    seg = BoxLayout(size_hint=(None, None), height=height, spacing=dp(3), padding=dp(3))
    paint(seg, with_alpha(c["text"], 0.08), height / 2.0)
    options = []

    def show(i):
        for j, (opt, bg) in enumerate(options):
            bg.rgba = c["text"] if j == i else CLEAR
            opt.color = c["sheet"] if j == i else c["muted"]

    for i, text in enumerate(labels):
        opt = SegOption(text=text, font_name="NunitoExtraBold", font_size=sp(font),
                        halign="center", valign="middle")
        if width is None:
            opt.size_hint_x = None
            opt.texture_update()
            opt.width = max(dp(70), opt.texture_size[0] + dp(30))
        opt.bind(size=lambda w, s: setattr(w, "text_size", s))
        with opt.canvas.before:
            bg = Color(*CLEAR)
            shape = RoundedRectangle(radius=[(height - dp(6)) / 2.0])
        opt.bind(pos=lambda w, val, r=shape: setattr(r, "pos", w.pos),
                 size=lambda w, val, r=shape: setattr(r, "size", w.size))
        opt.tap_callback = lambda i=i: (show(i), on_pick(i))
        options.append((opt, bg))
        seg.add_widget(opt)
    if width is None:
        seg.width = sum(o.width for o, _ in options) + dp(3) * (len(options) + 1)
    else:
        seg.width = width
    show(index)
    return seg, show
