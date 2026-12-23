"""Self-update, yt-dlp update, tool checks and start-up notices."""
import os
import shutil
import subprocess
import sys
import threading
import time

from tkinter import messagebox

from dlp.optional import appupdate
from dlp.constants import APP_DIR, APP_VERSION, BIN_DIR, FFMPEG, LAUNCHER, NOWIN, YTDLP
from dlp.process import make_env

from dlp.log import get_logger

log = get_logger(__name__)


class UpdateMixin:
    """Self-update, yt-dlp update, tool checks and start-up notices."""

    # ---------------- updating the app itself ----------------
    def _restart_self(self, why_failed_text):
        """Save everything, start a fresh copy of the app and close this one. Returns False when it cannot restart."""
        if self.ultra is not None:
            try:
                self.ultra.release()
            except Exception:                              # noqa: BLE001
                pass
        self._persist(stop_running=True)
        try:
            subprocess.Popen([sys.executable, LAUNCHER], cwd=APP_DIR, creationflags=NOWIN)
        except OSError as e:
            messagebox.showerror("Could not restart", f"{why_failed_text}\n\n{e}\n\n"
                                 "Close this window and open the app with START.bat.", parent=self)
            return False
        self.destroy()
        return True

    def check_app_update(self, auto=False):
        if appupdate is None:
            if not auto:
                messagebox.showinfo("Update", "appupdate.py is missing. Extract the whole zip again.", parent=self)
            return
        if self._app_upd_busy:
            return
        self._app_upd_busy = True

        def work():
            try:
                res = appupdate.check(APP_DIR, APP_VERSION)
            except appupdate.UpdateError as e:
                res = ("error", str(e))
            except Exception as e:                          # noqa: BLE001
                res = ("error", f"{e.__class__.__name__}: {e}")
            self.events.put(("appupd", (res, auto)))

        threading.Thread(target=work, daemon=True).start()

    def _on_app_update_result(self, res, auto):
        self._app_upd_busy = False
        status, info = res
        log.info("app update check: %s%s", status, f" ({info.get('version')})" if isinstance(info, dict) and info.get("version") else "")
        if status == "available":
            notes = f"\n\nWhat's new:\n{info['notes']}" if info.get("notes") else ""
            if messagebox.askyesno("Update available",
                                   f"Version {info['version']} is available (you have {APP_VERSION}).{notes}\n\n"
                                   "It is downloaded, checked against the publisher's signature and installed. Your "
                                   "settings, codes, queue and downloads are kept, and the app restarts.\n\n"
                                   "Update now?", parent=self):
                self._install_app_update(info)
        elif auto:
            return                                          # the daily check stays silent unless there is news
        elif status == "not_configured":
            messagebox.showinfo("Updates not set up",
                                "This copy has no update address. If you publish updates, fill in update-config.json "
                                "(see README.txt, PUBLISHING UPDATES). Otherwise get new versions from whoever gave "
                                "you this app.", parent=self)
        elif status == "up_to_date":
            messagebox.showinfo("Up to date", f"You have the latest version (v{APP_VERSION}).", parent=self)
        else:
            messagebox.showerror("Update check failed", str(info), parent=self)

    def _install_app_update(self, info):
        log.info("installing app update %s", info.get("version"))
        running = [j for j in self.jobs.values() if j.state == "running"]
        if running and not messagebox.askyesno(
                "Downloads are running",
                f"{len(running)} download(s) are running. The app restarts to finish the update.\n\n"
                "They are saved and you will be offered to resume them. Continue?", parent=self):
            return
        self._app_upd_busy = True

        def work():
            def prog(done, total):
                pct = f" {done * 100 // total}%" if total else ""
                self.events.put(("flash", f"Downloading update {info['version']}...{pct}"))
            try:
                stage = appupdate.download_and_stage(APP_DIR, info, progress=prog)
                self.events.put(("appstage", (info, stage, "")))
            except appupdate.UpdateError as e:
                self.events.put(("appstage", (info, "", str(e))))
            except Exception as e:                          # noqa: BLE001
                self.events.put(("appstage", (info, "", f"{e.__class__.__name__}: {e}")))

        threading.Thread(target=work, daemon=True).start()

    def _on_app_stage(self, info, stage, err):
        self._app_upd_busy = False
        if err:
            log.error("app update not installed: %s", err)
            messagebox.showerror("Update not installed", err + "\n\nNothing was changed.", parent=self)
            return
        old_components = appupdate.file_digest(os.path.join(APP_DIR, "components.json"))
        try:
            backup, changed = appupdate.apply_stage(APP_DIR, stage, APP_VERSION, info["version"])
        except appupdate.UpdateError as e:
            messagebox.showerror("Update not installed", str(e), parent=self)
            return
        shutil.rmtree(os.path.join(APP_DIR, appupdate.STAGE_DIR), ignore_errors=True)
        parts_changed = appupdate.file_digest(os.path.join(APP_DIR, "components.json")) != old_components
        try:
            appupdate.begin_probation(APP_DIR, APP_VERSION, info["version"], backup)
            appupdate._write_json(os.path.join(APP_DIR, appupdate.INSTALLED_NAME),
                                  {"version": info["version"], "from": APP_VERSION, "files": len(changed),
                                   "run_installer": bool(info.get("needs_install") or parts_changed)})
        except OSError:
            pass
        self._restart_self("The update is installed, but the app could not start itself again.")

    def undo_app_update(self):
        log.info("undo app update requested")
        if appupdate is None or not appupdate.latest_backup(APP_DIR):
            messagebox.showinfo("Undo update", "There is no earlier version saved to go back to.", parent=self)
            return
        if not messagebox.askyesno("Undo update", "Go back to the version that was installed before the last update?\n\n"
                                   "Your settings, codes, queue and downloads are kept. The app restarts.", parent=self):
            return
        ver = appupdate.rollback(APP_DIR)
        appupdate.clear_probation(APP_DIR)
        if not ver:
            messagebox.showerror("Undo update", "The saved files could not be restored.", parent=self)
            return
        self._restart_self(f"Version {ver} was restored, but the app could not start itself again.")

    def _post_start_notices(self):
        """Things to tell the person once after start: an automatic rollback, a finished update, the daily check."""
        if appupdate is None:
            return
        note = appupdate.take_rollback_notice(APP_DIR)
        if note:
            messagebox.showwarning("Update undone",
                                   f"Version {note.get('bad', '?')} could not start three times in a row, so the "
                                   f"previous version ({note.get('restored') or 'earlier'}) was put back automatically.",
                                   parent=self)
        done_path = os.path.join(APP_DIR, appupdate.INSTALLED_NAME)
        done = appupdate._read_json(done_path)
        if isinstance(done, dict):
            try:
                os.remove(done_path)
            except OSError:
                pass
            if done.get("run_installer"):
                if messagebox.askyesno("Updated to v" + str(done.get("version", "?")),
                                       "The app is updated. This version also changed its list of downloads "
                                       "(FFmpeg, Deno ...).\n\nRun the installer now so they are brought up to date?",
                                       parent=self):
                    try:
                        os.startfile(os.path.join(APP_DIR, "INSTALL.bat"))   # Windows only
                    except Exception as e:                                   # noqa: BLE001
                        messagebox.showerror("Error", str(e), parent=self)
                    self.destroy()
                    return
            else:
                self.flash_msg, self.flash_until = f"Updated to v{done.get('version', '?')}", time.monotonic() + 10
        self.after(45000, lambda: appupdate.clear_probation(APP_DIR))        # still running after 45 s = healthy
        url, _pub = appupdate.load_config(APP_DIR)
        if (url and self.settings.get("check_app_updates", True) and appupdate.last_check_age(APP_DIR) > 86400
                and not any(j.state == "running" for j in self.jobs.values())):
            self.check_app_update(auto=True)

    # ---------------- yt-dlp self-update ----------------
    def update_ytdlp(self, auto):
        if self.updating or not os.path.exists(YTDLP):
            return
        if any(j.state == "running" for j in self.jobs.values()):
            if not auto:
                messagebox.showinfo("Busy", "Wait for running downloads to finish (or cancel them) before updating.")
            return
        self.updating = True
        self.update_msg = "Checking for yt-dlp updates..."

        def work():
            try:
                r = subprocess.run([YTDLP, "-U"], capture_output=True, text=True, encoding="utf-8",
                                   errors="replace", timeout=180, creationflags=NOWIN,
                                   stdin=subprocess.DEVNULL, env=make_env())
                lines = [l.strip() for l in (r.stdout + "\n" + r.stderr).splitlines() if l.strip()]
                msg = lines[-1] if lines else "Update check finished."
            except Exception as e:
                msg = f"Update check failed: {e}"
            self.events.put(("update", msg))

        threading.Thread(target=work, daemon=True).start()

    # ---------------- startup check ----------------
    def _check_tools(self):
        need = {YTDLP: 3_000_000, FFMPEG: 10_000_000,
                os.path.join(BIN_DIR, "ffprobe.exe"): 10_000_000,
                os.path.join(BIN_DIR, "deno.exe"): 10_000_000}
        missing, damaged = [], []
        for path, min_size in need.items():
            if not os.path.exists(path):
                missing.append(os.path.basename(path))
                continue
            try:
                small = os.path.getsize(path) < min_size
            except OSError:
                small = True
            if small:
                damaged.append(os.path.basename(path))
        if missing or damaged:
            lines = []
            if missing:
                lines.append("Missing: " + ", ".join(missing))
            if damaged:
                lines.append("Damaged or incomplete: " + ", ".join(damaged))
            if messagebox.askyesno("Components need repair",
                                   "\n".join(lines) + "\n\nRun the installer now to repair them?"):
                try:
                    os.startfile(os.path.join(APP_DIR, "INSTALL.bat"))
                except Exception as e:
                    messagebox.showerror("Error", str(e))
                self.destroy()
            return
        self.update_ytdlp(True)
