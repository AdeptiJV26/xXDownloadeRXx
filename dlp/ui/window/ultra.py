"""Plus Ultra mode (system tuning while downloading)."""
import os
import threading

import tkinter as tk
from tkinter import messagebox

from dlp.optional import PU
from dlp.ui.dialogs.ultra import UltraConfirmDialog, UltraDialog


class UltraMixin:
    """Plus Ultra mode (system tuning while downloading)."""

    # ---------------- Plus Ultra: silence everything else while the focused download runs ----------------
    # Works only on top of Focus. It never touches the download, its files or its partial data; every way it can end
    # (focus released, finished, failed, cancelled, app closed, time limit, app crash) puts everything back.
    def _ultra_thread(self, fn, *args):
        self.ultra_busy = True

        def run():
            try:
                res = fn(*args)
            except Exception as e:                      # noqa: BLE001
                res = {"notes": [str(e)]}
            self.events.put(("ultra", (fn.__name__, res)))
        threading.Thread(target=run, daemon=True).start()

    def _ultra_startup(self):
        """Something left over from a crash or a power cut? Put it back now. Also removes a stray Plus Ultra firewall
        rule that no state file owns - such a rule would keep a program offline while Plus Ultra is switched off."""
        if self.ultra is None or not self.ultra.supported:
            return
        if os.path.exists(PU.STATE_FILE):
            self._ultra_thread(self.ultra.recover)
        else:
            threading.Thread(target=self._ultra_sweep, daemon=True).start()

    def _ultra_sweep(self):
        try:
            rep = self.ultra.sweep_orphans()
        except Exception:                               # noqa: BLE001 - housekeeping only
            return
        if rep.get("removed"):
            self.events.put(("flash", f"Removed {rep['removed']} leftover Plus Ultra firewall rule(s) - "
                                      "that program can reach the network again"))

    def toggle_ultra(self):
        if self.ultra is None or not self.ultra.supported:
            self.flash("Plus Ultra needs Windows")
            return
        if self.ultra_busy:
            self.flash("Plus Ultra is working - one moment")
            return
        if self.ultra.active:
            self._ultra_release("Plus Ultra turned off - everything is back to normal")
            return
        if not self.focus_id:
            self.flash("Set Focus on a download first, then Plus Ultra")
            return
        if self.ultra.cfg()["confirm"]:
            self.ultra_busy = True                      # look first, then ask

            def look():
                try:
                    rows = self.ultra.scan()
                except Exception:                       # noqa: BLE001
                    rows = []
                self.events.put(("ultra_scan", rows))
            threading.Thread(target=look, daemon=True).start()
        else:
            self._ultra_thread(self.ultra.engage, None)

    def _ultra_show_confirm(self, rows):
        if not self.focus_id or self.ultra.active:
            return
        if not rows:
            self.flash("PLUS ULTRA - no other network programs found, nothing to silence")
            return
        UltraConfirmDialog(self, rows)

    def _ultra_go(self, names):
        if self.focus_id and not self.ultra.active and not self.ultra_busy:
            self._ultra_thread(self.ultra.engage, names)

    def _ultra_auto(self):
        if self.focus_id and self.ultra is not None and not self.ultra.active and not self.ultra_busy:
            self._ultra_thread(self.ultra.engage, None)

    def _ultra_release(self, message=None):
        if self.ultra is None or not (self.ultra.active or os.path.exists(PU.STATE_FILE)):
            return
        if message:
            self.flash(message)
        self._ultra_thread(self.ultra.release)

    def _ultra_report(self, what, res):
        res = res if isinstance(res, dict) else {}
        if what == "engage":
            msg = PU.describe(res)
            if res.get("ok") and not self.focus_id:     # focus ended while it was starting: undo at once
                self._ultra_release()
            self.flash(msg + ("  |  " + res["notes"][0] if res.get("notes") else ""), 14.0)
        else:
            n = res.get("resumed", 0) + res.get("unblocked", 0) + res.get("restarted", 0)
            if res.get("left"):
                self.flash("PLUS ULTRA - " + str(res["left"]) + " item(s) not restored yet; retrying "
                           "(or run PLUS-ULTRA-RESTORE.bat)", 20.0)
            elif n:
                self.flash(f"PLUS ULTRA released - {res.get('resumed', 0)} program(s) resumed, everything back to normal", 10.0)

    def _ultra_guard(self):
        """The invariants: Plus Ultra never outlives the focus, and never runs past the time limit."""
        u = self.ultra
        if u is None or self.ultra_busy or not u.active:
            return
        if not self.focus_id:
            self._ultra_release("Focus ended - Plus Ultra released, everything is back to normal")
        elif u.elapsed() > u.cfg()["max_minutes"] * 60:
            self._ultra_release("Plus Ultra time limit reached - everything is back to normal")

    def _update_ultra_button(self):
        u = self.ultra
        show = bool(self.focus_id) and u is not None and u.supported
        if show != self._ultra_shown:
            self._ultra_shown = show
            if show:                                    # stage 2: Plus Ultra overrides the Focus button
                self.btn_focus.pack_forget()
                self.btn_ultra.pack(side="right")
                self.btn_exit.pack(side="right", padx=(0, 6))
            else:                                       # back to stage 1
                self.btn_ultra.pack_forget()
                self.btn_exit.pack_forget()
                self.btn_focus.pack(side="right")
        if not show:
            return
        if self.ultra_busy:
            label, active = "\u26A1 Working...", True
        elif u.active:
            label, active = "\u26A1 Plus Ultra ON", True
        else:
            label, active = "\u26A1 Plus Ultra", False
        if (label, active) != self._ultra_sig:
            self._ultra_sig = (label, active)
            self.btn_ultra.set_text(label)
            self.btn_ultra.set_active(active)

    def open_ultra_settings(self):
        if PU is None:
            messagebox.showinfo("Plus Ultra", "plus_ultra.py is missing. Extract the whole zip again.")
            return
        dlg = getattr(self, "_ultra_dialog", None)
        try:
            if dlg is not None and dlg.winfo_exists():
                dlg.deiconify()
                dlg.lift()
                dlg.focus_force()
                return
        except tk.TclError:
            pass
        self._ultra_dialog = UltraDialog(self)
