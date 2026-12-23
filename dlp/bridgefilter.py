"""Which links from the browser extension are really wanted.

The extension tells every link what it is (kind): "page" (a page of a known site), "embed" (an embedded player),
"media" (a video / audio file) or "stream" (an .m3u8 / .mpd manifest). A manifest only lists the pieces of a video
that the page itself already gives, so when the same batch also contains the video (page / embed / media), the
manifest is a duplicate and downloading it would fetch the video a second time. The popup already leaves them out;
this is the same rule on the app's side, in case a batch arrives from an older popup or another source.

Nothing is dropped when the batch has no 'primary' link, or when a link has no kind (older extension)."""

PRIMARY = ("page", "embed", "media")
MANIFEST = "stream"


def drop_redundant_streams(items):
    """(kept, dropped). items are dicts with an optional 'kind'; the order of the kept ones is unchanged."""
    if not any(i.get("kind") in PRIMARY for i in items):
        return list(items), []
    kept = [i for i in items if i.get("kind") != MANIFEST]
    dropped = [i for i in items if i.get("kind") == MANIFEST]
    return kept, dropped
