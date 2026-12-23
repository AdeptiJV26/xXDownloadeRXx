"""Download-table columns that share the table's width instead of keeping fixed pixel widths.

Resize the window and every column grows or shrinks in proportion (none goes below its minimum). Drag a column
border and the columns beside it give or take the difference, so the table always fills its frame exactly and
the new proportions are kept for the next resize."""
from collections import namedtuple

# cid = column id, text = heading, base = preferred width in pixels (also its share of the free space),
# minw = narrowest allowed, anchor = text alignment, fixed = keeps its pixel width (check box, number)
Col = namedtuple("Col", "cid text base minw anchor fixed", defaults=(False,))


def fit_widths(total, weights, mins, fixed=()):
    """Split `total` pixels over the columns in proportion to `weights`. No column gets less than its `mins`;
    columns listed in `fixed` keep their weight as an exact pixel width. The result adds up to `total`
    (unless the minimums alone are wider than that - then every column simply gets its minimum)."""
    n = len(weights)
    out = [0] * n
    for i in fixed:
        out[i] = max(int(mins[i]), int(weights[i]))
    room = total - sum(out[i] for i in fixed)
    active = [i for i in range(n) if i not in fixed]
    while active:
        wsum = sum(max(1.0, weights[i]) for i in active)
        share = {i: room * max(1.0, weights[i]) / wsum for i in active}
        low = [i for i in active if share[i] < mins[i]]
        if not low:
            for i in active:
                out[i] = int(share[i])
            spare = room - sum(out[i] for i in active)        # pixels lost by rounding down go to the widest columns
            for i in sorted(active, key=lambda c: -share[c])[:max(0, spare)]:
                out[i] += 1
            break
        for i in low:                                         # too narrow: pin at the minimum, share out the rest
            out[i] = int(mins[i])
            room -= out[i]
            active.remove(i)
    return out


def drag_widths(before, after, mins, fixed=()):
    """The widths a column drag should end with. `before` / `after` are the widths just before and after the
    drag (Tk moved only the dragged column's right-hand border). The columns next to it absorb the change,
    so the total stays the same. Returns a new list."""
    n = len(before)
    delta = [after[i] - before[i] for i in range(n)]
    d = max(range(n), key=lambda i: abs(delta[i]))
    if delta[d] == 0 or d in fixed:
        return list(after) if d in fixed else list(before)
    flex = [i for i in range(n) if i not in fixed and i != d]
    others = [i for i in flex if i > d] or [i for i in flex if i < d]          # right side first, else the left
    out = list(before)
    if not others:
        return out
    if delta[d] > 0:                                                            # wider: the others give way
        room = {i: max(0, before[i] - mins[i]) for i in others}
        take = min(delta[d], sum(room.values()))
        for i in others:
            out[i] -= round(take * room[i] / sum(room.values())) if take else 0
        out[d] = before[d] + take
    else:                                                                       # narrower: the others take the slack
        give = min(-delta[d], max(0, before[d] - mins[d]))
        wsum = sum(before[i] for i in others)
        for i in others:
            out[i] += round(give * before[i] / wsum)
        out[d] = before[d] - give
    out[d] += sum(before) - sum(out)                                            # rounding: keep the total exact
    return out


class FlexColumns:
    """Gives a Treeview those behaviours. `scale` widens minimum / fixed widths for bigger interface fonts."""

    def __init__(self, tree, cols, scale=1.0):
        self.tree, self.cols = tree, list(cols)
        self.ids = [c.cid for c in self.cols]
        self.mins = [int(c.minw * scale) for c in self.cols]
        self.fixed = [i for i, c in enumerate(self.cols) if c.fixed]
        self.weights = [float(int(c.base * scale) if c.fixed else c.base) for c in self.cols]
        self._width = 0
        self._before = None
        for c, m in zip(self.cols, self.mins):
            tree.heading(c.cid, text=c.text, anchor=c.anchor)
            tree.column(c.cid, width=int(c.base * scale), minwidth=m, anchor=c.anchor, stretch=False)
        tree.bind("<Configure>", self._configure, add="+")
        tree.bind("<ButtonPress-1>", self._press, add="+")
        tree.bind("<ButtonRelease-1>", self._release, add="+")

    def widths(self):
        return [int(self.tree.column(c, "width")) for c in self.ids]

    def apply(self, widths):
        for c, w in zip(self.ids, widths):
            self.tree.column(c, width=int(w))
        self.tree.xview_moveto(0)

    def fit(self):
        if self._width >= 100:
            self.apply(fit_widths(self._width, self.weights, self.mins, self.fixed))

    def _configure(self, e):
        if e.widget is self.tree and e.width != self._width:
            self._width = e.width
            self.fit()

    def _press(self, e):
        on_border = self.tree.identify_region(e.x, e.y) == "separator"
        self._before = self.widths() if on_border else None

    def _release(self, _e):
        before, self._before = self._before, None
        if before is None:
            return
        after = self.widths()
        final = drag_widths(before, after, self.mins, self.fixed)
        self.weights = [float(w) for w in final]
        self.fit()                                  # the same widths again, now also exact for a dragged fixed column
