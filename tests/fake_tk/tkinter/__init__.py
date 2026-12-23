"""A stand-in for tkinter, just real enough to BUILD and DRIVE the app's own widget classes without a screen
(used by tests/test_dashboard_widget.py in a separate process). Variables work for real; widgets remember their
options; drawing goes to a recording canvas. Unknown attribute names raise AttributeError on purpose, so a typo in
the app's code is caught instead of silently doing nothing."""
import itertools
import sys

TclError = type("TclError", (Exception,), {})
_ids = itertools.count(1)


class Variable:
    def __init__(self, master=None, value=None, name=None):
        self._v, self._traces = value, []

    def get(self):
        return self._v

    def set(self, v):
        self._v = v
        for cb in self._traces:
            cb()

    def trace_add(self, mode, cb):
        self._traces.append(lambda: cb("v", "", mode))


class StringVar(Variable):
    def __init__(self, master=None, value="", name=None):
        super().__init__(master, str(value))


class IntVar(Variable):
    def __init__(self, master=None, value=0, name=None):
        super().__init__(master, int(value))


class BooleanVar(Variable):
    def __init__(self, master=None, value=False, name=None):
        super().__init__(master, bool(value))


_NOOP = {"set", "itemconfig", "pack", "grid", "place", "pack_forget", "grid_forget", "place_forget", "lift", "lower", "focus_set",
         "focus", "update", "update_idletasks", "pack_propagate", "grid_propagate", "grid_columnconfigure",
         "grid_rowconfigure", "columnconfigure", "rowconfigure", "after_idle", "bind_all", "unbind", "unbind_all",
         "destroy", "event_generate", "title", "geometry", "minsize", "protocol", "attributes", "withdraw",
         "deiconify", "mainloop", "insert", "delete_text", "see", "yview", "xview", "set_text", "state",
         "current", "selection_clear", "tag_configure", "heading", "column", "item", "tag_bind", "selection_set",
         "identify_row", "identify_column", "bbox", "grab_set", "transient",
         "wait_window", "resizable", "iconbitmap", "option_add", "clipboard_clear", "clipboard_append"}


class Misc:
    def __init__(self, master=None, **kw):
        self.master = master
        self._opts = dict(kw)
        self._bindings = {}
        self.children = []
        self._w, self._h = 700, 300
        self.tk = self
        if master is not None and hasattr(master, "children"):
            master.children.append(self)

    # options
    def config(self, **kw):
        self._opts.update(kw)
    configure = config

    def cget(self, key):
        return self._opts.get(key)

    def __setitem__(self, k, v):
        self._opts[k] = v

    def __getitem__(self, k):
        return self._opts.get(k)

    # events / timers (timers never run: tests call the handlers directly)
    def bind(self, seq, fn=None, add=None):
        self._bindings[seq] = fn

    def after(self, ms, fn=None, *a):
        return f"after#{next(_ids)}"

    def after_cancel(self, ident):
        pass

    # size
    def winfo_width(self):
        return self._w

    def winfo_height(self):
        return self._h

    def winfo_reqheight(self):
        return 40

    def winfo_reqwidth(self):
        return 100

    def winfo_exists(self):
        return 1

    def winfo_fpixels(self, spec):
        return 1.3333

    def winfo_pixels(self, spec):
        return 1

    def winfo_rootx(self):
        return 0

    def winfo_rooty(self):
        return 0

    def winfo_x(self):
        return 0

    def winfo_y(self):
        return 0

    def winfo_ismapped(self):
        return 1

    def winfo_toplevel(self):
        return self

    def winfo_children(self):
        return list(self.children)

    def winfo_id(self):
        return 1

    def clipboard_get(self):
        return ""

    def selection(self, *a):
        return ()

    def get_children(self, *a):
        return ()

    def exists(self, *a):
        return False

    def get(self, *a):
        tv = self._opts.get("textvariable")
        return tv.get() if tv is not None else ""

    def call(self, *a):
        return ""

    def __getattr__(self, name):
        if name in _NOOP:
            return lambda *a, **k: None
        raise AttributeError(f"{type(self).__name__!s} has no attribute {name!r} (typo in the app, or a tk method "
                             "the fake does not know)")


class Tk(Misc):
    def winfo_screenheight(self):
        return 1080

    def winfo_screenwidth(self):
        return 1920


class Toplevel(Misc): pass
class Frame(Misc): pass
class Label(Misc): pass
class Entry(Misc): pass
class Text(Misc): pass
class Button(Misc): pass
class Scrollbar(Misc): pass
class Listbox(Misc): pass


class PhotoImage:
    def __init__(self, *a, **k): pass


class Canvas(Misc):
    def __init__(self, master=None, **kw):
        super().__init__(master, **kw)
        self.items = []
        self._n = 0

    def _add(self, kind, args, kw):
        self._n += 1
        tags = kw.get("tags") or ()
        self.items.append({"kind": kind, "args": args, "opts": kw, "tags": tuple([tags] if isinstance(tags, str) else tags)})
        return self._n

    def create_rectangle(self, *a, **k): return self._add("rect", a, k)
    def create_line(self, *a, **k): return self._add("line", a, k)
    def create_text(self, *a, **k): return self._add("text", a, k)
    def create_oval(self, *a, **k): return self._add("oval", a, k)
    def create_arc(self, *a, **k): return self._add("arc", a, k)
    def create_polygon(self, *a, **k): return self._add("poly", a, k)
    def create_image(self, *a, **k): return self._add("image", a, k)

    def delete(self, what):
        self.items = [] if what == "all" else [i for i in self.items if what not in i["tags"]]

    def coords(self, tag, *new):
        """Move the items with this tag (the first one is enough for the tests)."""
        hit = [i for i in self.items if tag in i["tags"]]
        if new:
            for i in hit:
                i["args"] = tuple(new)
        return list(hit[0]["args"]) if hit else []

    def tag_raise(self, tag, above=None): pass

    def tag_lower(self, tag, below=None):
        low = [i for i in self.items if tag in i["tags"]]
        self.items = low + [i for i in self.items if tag not in i["tags"]]

    def itemconfigure(self, *a, **k): pass


# ---- submodules ---------------------------------------------------------------------------------------------
class _Module:
    pass


class _TtkWidget(Misc):
    pass


ttk = type(sys)("tkinter.ttk")
for _n in ("Combobox", "Spinbox", "Checkbutton", "Frame", "Label", "LabelFrame", "Treeview", "Scrollbar",
           "Entry", "Button", "Radiobutton", "Notebook", "Progressbar", "Separator"):
    setattr(ttk, _n, type(_n, (_TtkWidget,), {}))
ttk.Style = type("Style", (), {"__init__": lambda self, *a, **k: None, "theme_use": lambda self, *a: None,
                               "configure": lambda self, *a, **k: None, "map": lambda self, *a, **k: None,
                               "layout": lambda self, *a, **k: None, "element_create": lambda self, *a, **k: None,
                               "lookup": lambda self, *a, **k: ""})

font = type(sys)("tkinter.font")


class _Font:
    def __init__(self, root=None, font=None, **kw):
        size = (font[1] if isinstance(font, tuple) and len(font) > 1 else 10)
        self._size = abs(int(size))

    def measure(self, text):
        return int(len(text) * self._size * 0.78)

    def metrics(self, what=None):
        return int(self._size * 1.9) if what == "linespace" else {"linespace": int(self._size * 1.9)}

    def actual(self, *a):
        return {"family": "Consolas", "size": self._size}

    def configure(self, **kw):
        pass


font.Font = _Font
font.families = lambda *a, **k: ("Consolas", "Segoe UI", "Arial", "Courier New")
font.nametofont = lambda *a, **k: _Font(font=("x", 10))

filedialog = type(sys)("tkinter.filedialog")
filedialog.asksaveasfilename = lambda **k: ""
filedialog.askopenfilename = lambda **k: ""
filedialog.askdirectory = lambda **k: ""

messagebox = type(sys)("tkinter.messagebox")
messagebox.CALLS = []
for _n, _ret in (("showinfo", "ok"), ("showwarning", "ok"), ("showerror", "ok"), ("askyesno", True),
                 ("askokcancel", True), ("askquestion", "yes")):
    setattr(messagebox, _n, (lambda ret, nm: lambda *a, **k: (messagebox.CALLS.append((nm, a, k)), ret)[1])(_ret, _n))

simpledialog = type(sys)("tkinter.simpledialog")
simpledialog.askstring = lambda *a, **k: None

for _name, _mod in (("ttk", ttk), ("font", font), ("filedialog", filedialog), ("messagebox", messagebox),
                    ("simpledialog", simpledialog)):
    sys.modules["tkinter." + _name] = _mod
