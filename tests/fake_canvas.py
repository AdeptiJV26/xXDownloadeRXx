"""A canvas that only records what is drawn (so charts can be tested without a screen) and, when Pillow is
installed, can paint the result to a PNG for a quick look."""


class FakeCanvas:
    def __init__(self, w=600, h=300, bg="#000000"):
        self.w, self.h, self.bg = w, h, bg
        self.items = []                      # dicts: {"kind", "args", "opts", "tags", "id"}
        self._n = 0

    # ---- the canvas calls the charts use
    def _add(self, kind, args, opts):
        self._n += 1
        tags = opts.get("tags") or ()
        if isinstance(tags, str):
            tags = (tags,)
        self.items.append({"kind": kind, "args": args, "opts": opts, "tags": tuple(tags), "id": self._n})
        return self._n

    def create_rectangle(self, *a, **k): return self._add("rect", a, k)
    def create_line(self, *a, **k): return self._add("line", a, k)
    def create_text(self, *a, **k): return self._add("text", a, k)
    def create_oval(self, *a, **k): return self._add("oval", a, k)
    def create_arc(self, *a, **k): return self._add("arc", a, k)

    def delete(self, what):
        if what == "all":
            self.items = []
        else:
            self.items = [i for i in self.items if what not in i["tags"]]

    def coords(self, tag, *new):
        """Move the items with this tag (the first one is enough for the tests)."""
        hit = [i for i in self.items if tag in i["tags"]]
        if new:
            for i in hit:
                i["args"] = tuple(new)
        return list(hit[0]["args"]) if hit else []

    def tag_lower(self, tag):
        low = [i for i in self.items if tag in i["tags"]]
        self.items = low + [i for i in self.items if tag not in i["tags"]]

    # ---- inspection helpers
    def of(self, kind):
        return [i for i in self.items if i["kind"] == kind]

    def texts(self):
        return [i["opts"].get("text", "") for i in self.of("text")]

    def within_bounds(self, slack=1.5):
        """Every rectangle / text anchor lies inside the canvas (a drawing bug usually shows up here)."""
        bad = []
        for i in self.items:
            if i["kind"] in ("rect", "oval") and len(i["args"]) >= 4:
                x0, y0, x1, y1 = i["args"][:4]
                if min(x0, x1) < -slack or min(y0, y1) < -slack or max(x0, x1) > self.w + slack or max(y0, y1) > self.h + slack:
                    bad.append(i)
            elif i["kind"] == "text":
                x, y = i["args"][:2]
                if not (-slack <= x <= self.w + slack and -slack <= y <= self.h + slack):
                    bad.append(i)
        return bad

    # ---- optional picture
    def save_png(self, path, scale=2):
        from PIL import Image, ImageDraw, ImageFont
        S = scale
        img = Image.new("RGB", (self.w * S, self.h * S), self.bg)
        d = ImageDraw.Draw(img)
        def font(f):
            size = int(f[1] * 1.33 * S)
            for name in ("DejaVuSansMono-Bold.ttf" if "bold" in f else "DejaVuSansMono.ttf",):
                try:
                    return ImageFont.truetype(name, size)
                except OSError:
                    pass
            return ImageFont.load_default()
        for i in self.items:
            o, a, k = i["opts"], i["args"], i["kind"]
            if k == "rect":
                x0, y0, x1, y1 = [v * S for v in a[:4]]
                d.rectangle([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)],
                            fill=o.get("fill") or None, outline=o.get("outline") or None)
            elif k == "line":
                d.line([v * S for v in a[:4]], fill=o.get("fill") or "#888", width=int(S * float(o.get("width", 1))))
            elif k == "oval":
                x0, y0, x1, y1 = [v * S for v in a[:4]]
                wd = int(float(o.get("width", 1)) * S)
                if o.get("fill"):
                    d.ellipse([x0, y0, x1, y1], fill=o["fill"])
                else:
                    d.ellipse([x0 - wd / 2, y0 - wd / 2, x1 + wd / 2, y1 + wd / 2], outline=o.get("outline"), width=wd)
            elif k == "arc":
                x0, y0, x1, y1 = [v * S for v in a[:4]]
                wd = int(float(o.get("width", 1)) * S)
                st, ex = float(o["start"]), float(o["extent"])
                a0, a1 = (-(st + ex), -st) if ex < 0 else (-st, -(st - ex))
                if ex < 0:
                    a0, a1 = -st, -(st + ex)
                d.arc([x0 - wd / 2, y0 - wd / 2, x1 + wd / 2, y1 + wd / 2], start=min(a0, a1), end=max(a0, a1),
                      fill=o.get("outline"), width=wd)
            elif k == "text":
                x, y = a[0] * S, a[1] * S
                f = font(o.get("font", ("x", 9)))
                anchor = o.get("anchor", "center")
                mp = {"nw": "la", "n": "ma", "ne": "ra", "w": "lm", "center": "mm", "e": "rm", "sw": "ls", "s": "ms", "se": "rs"}
                d.text((x, y), o.get("text", ""), fill=o.get("fill") or "#fff", font=f, anchor=mp.get(anchor, "la"))
        img.save(path)
