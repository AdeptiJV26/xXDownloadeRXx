"""Optional parts. Each name is the module, or None when that file is missing or broken, so the app degrades
instead of crashing (no Plus Ultra / no self-update / browser links refused)."""
try:                                   # Plus Ultra engine; if this file is missing the app works without it
    import plus_ultra as PU
except Exception:                      # noqa: BLE001
    PU = None
try:                                   # link-safety rules shared with the browser helper
    import urlpolicy
except Exception:                      # noqa: BLE001 - browser links are refused (fail closed) without it
    urlpolicy = None
try:                                   # self-update engine
    import appupdate
except Exception:                      # noqa: BLE001 - without it the app simply has no self-update
    appupdate = None
