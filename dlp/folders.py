"""Well-known Windows folders and output-folder cleaning."""
import os

from dlp.constants import DEFAULT_SETTINGS


# --------------------------------------------------------------------------
# save-folder helpers
# --------------------------------------------------------------------------
_FOLDER_IDS = {
    "Downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
    "Desktop": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}",
    "Music": "{4BD8D571-6D19-48D3-BE97-422220080E43}",
    "Videos": "{18989B1D-99B5-455B-841C-AB7C74E4DDFC}",
    "Documents": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
}


def known_folder(name):
    """Real location of a Windows library folder (follows OneDrive redirection)."""
    fallback = os.path.join(os.path.expanduser("~"), name)
    if os.name != "nt":
        return fallback
    try:
        import ctypes

        class GUID(ctypes.Structure):
            _fields_ = [("a", ctypes.c_ulong), ("b", ctypes.c_ushort),
                        ("c", ctypes.c_ushort), ("d", ctypes.c_ubyte * 8)]

        guid = GUID()
        ctypes.windll.ole32.CLSIDFromString(ctypes.c_wchar_p(_FOLDER_IDS[name]), ctypes.byref(guid))
        out = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(out)) == 0:
            path = out.value
            ctypes.windll.ole32.CoTaskMemFree(out)
            if path:
                return path
    except Exception:
        pass
    return fallback


def quick_folders():
    """[(label, path)] shortcut buttons for the save-location panel."""
    items = [(n, known_folder(n)) for n in ("Downloads", "Desktop", "Music", "Videos", "Documents")]
    items.append(("App folder", DEFAULT_SETTINGS["out_dir"]))
    seen, out = set(), []
    for label, path in items:
        key = os.path.normcase(os.path.normpath(path))
        if key in seen:
            continue
        if os.path.isdir(path) or label == "App folder":
            seen.add(key)
            out.append((label, os.path.normpath(path)))
    return out


def clean_dir(s):
    """Tidy what the person typed or pasted: quotes, %VARS%, ~ and slashes."""
    s = (s or "").strip().strip("\"'").strip()
    if not s:
        return ""
    return os.path.normpath(os.path.expandvars(os.path.expanduser(s)))
