"""Hover-tip text for a download row: the long version of what the table cells show in short."""
from dlp.args import active_extras, is_audio_args, EXTRA_LABEL
from dlp.formats import quality_short
from dlp.util import fmt_size


def size_tip(j):
    """Longer text for the hover tip of the SIZE column ('' = nothing to add)."""
    lines = []
    done, total, est, complete = j.sizes()
    if j.state == "done" and j.out_bytes:
        lines.append(f"Saved size: {fmt_size(j.out_bytes)}")
        if len(j.files) > 1:
            lines.append(f"Files: {len(j.files)}")
    elif j.state == "running" and j.files and j.playlist:
        lines.append(f"Received so far: {fmt_size(j.net_bytes)} (playlist - total not known)")
    elif total:
        lines.append(f"Downloaded {fmt_size(done)} of {'about ' if est else ''}{fmt_size(total)}"
                     + ("" if complete else " (more files still to come)"))
    elif done:
        lines.append(f"Downloaded so far: {fmt_size(done)}")
    for p in j.parts:
        if len(j.parts) > 1 and p.get("total"):
            lines.append(f"  {(p.get('label') or 'File').title()}: {fmt_size(p.get('done', 0))} of "
                         f"{'about ' if p.get('est') else ''}{fmt_size(p['total'])}")
    if j.net_bytes and j.state in ("done", "failed", "cancelled"):
        lines.append(f"Data received from {j.site}: {fmt_size(j.net_bytes)}")
    return "\n".join(lines)


def format_tip(j):
    lines = [f"Type: {j.category}", f"Code: {j.code}"]
    if j.quality:
        lines.append(f"Quality: {quality_short(j.quality)}")
    if j.on_standard:
        lines.append("Standard code (automatic fallback - your chosen code failed)")
    else:
        ex = active_extras(j.extras, is_audio_args(j.args))
        if ex:
            lines.append("Extras: " + ", ".join(EXTRA_LABEL[k] for k in ex))
    return "\n".join(lines)
