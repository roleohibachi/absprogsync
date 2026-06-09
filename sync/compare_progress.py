#!/usr/bin/env python3
"""
compare_progress.py
Compares audiobook reading progress between two Audiobookshelf users.

Configuration via environment variables:
  ABS_URL     - Base URL of your Audiobookshelf instance (default: http://audiobookshelf:13378)
  API_KEY_1   - API token for user 1
  API_KEY_2   - API token for user 2
"""

import os
import sys
import html
import io
import time
import datetime
import requests

ABS_URL = os.environ.get("ABS_URL", "http://audiobookshelf:13378").rstrip("/")
API_KEY_1 = os.environ.get("API_KEY_1", "")
API_KEY_2 = os.environ.get("API_KEY_2", "")
HTML_OUT = os.environ.get("HTML_OUT", "www/index.html")

PROGRESS_BAR_WIDTH = 30
RECENTLY_PLAYED_S = 300  # seconds — treat a progress update this recent as "playing"


def headers(api_key: str) -> dict:
    return {"Authorization": f"Bearer {api_key}"}


def get_me(api_key: str) -> dict:
    """Return the authenticated user object (includes mediaProgress array)."""
    r = requests.get(f"{ABS_URL}/api/me", headers=headers(api_key), timeout=15)
    r.raise_for_status()
    return r.json()


def get_items_in_progress(api_key: str, limit: int = 100) -> list[dict]:
    """Return Library Item Minified objects currently in progress for a user."""
    r = requests.get(
        f"{ABS_URL}/api/me/items-in-progress",
        params={"limit": limit},
        headers=headers(api_key),
        timeout=15,
    )
    r.raise_for_status()
    return r.json().get("libraryItems", [])


def extract_title(item: dict) -> str:
    """Pull the book/podcast title out of a Library Item (Minified) object."""
    return (
        item.get("media", {})
        .get("metadata", {})
        .get("title", item.get("id", "Unknown"))
    )


def extract_author(item: dict) -> str:
    """Pull the primary author name out of a Library Item (Minified) object."""
    return (
        item.get("media", {})
        .get("metadata", {})
        .get("authorName", "")
    )


def get_library_item(item_id: str, api_key: str) -> dict:
    """Return the full Library Item object, which includes media.chapters."""
    r = requests.get(
        f"{ABS_URL}/api/items/{item_id}",
        headers=headers(api_key),
        timeout=15,
    )
    r.raise_for_status()
    return r.json()


def find_chapter(chapters: list[dict], current_time: float) -> tuple[str, float] | None:
    """
    Given a sorted list of chapter dicts (each with 'start', 'end', 'title')
    and a playback position in seconds, return (chapter_title, offset_in_chapter).
    Returns None if there are no chapters.
    """
    if not chapters:
        return None
    # Walk chapters in order; the last one whose start <= current_time wins.
    match = chapters[0]
    for ch in chapters:
        if ch.get("start", 0) <= current_time:
            match = ch
        else:
            break
    offset = current_time - match.get("start", 0)
    return match.get("title", "?"), offset


def progress_bar(ratio: float, width: int = PROGRESS_BAR_WIDTH) -> str:
    filled = round(ratio * width)
    return "█" * filled + "░" * (width - filled)


def format_time(seconds: float) -> str:
    """Format a duration in seconds as h:mm:ss."""
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}"


def format_duration(seconds: float) -> str:
    """Format a duration as natural language, e.g. '3 minutes 41 seconds'."""
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    parts = []
    if h:
        parts.append(f"{h} hour{'s' if h != 1 else ''}")
    if m:
        parts.append(f"{m} minute{'s' if m != 1 else ''}")
    if s or not parts:
        parts.append(f"{s} second{'s' if s != 1 else ''}")
    return " ".join(parts)


def main() -> None:
    if not API_KEY_1 or not API_KEY_2:
        print(
            "Error: API_KEY_1 and API_KEY_2 environment variables must both be set.",
            file=sys.stderr,
        )
        sys.exit(1)

    print(f"Connecting to {ABS_URL} …\n")

    # ── Fetch user data ────────────────────────────────────────────────────────
    try:
        user1 = get_me(API_KEY_1)
        user2 = get_me(API_KEY_2)
    except requests.HTTPError as exc:
        print(f"HTTP error fetching user info: {exc}", file=sys.stderr)
        sys.exit(1)
    except requests.ConnectionError as exc:
        print(f"Could not connect to {ABS_URL}: {exc}", file=sys.stderr)
        sys.exit(1)

    name1 = user1.get("username", "User 1")
    name2 = user2.get("username", "User 2")


    # ── Build progress maps  {libraryItemId: MediaProgress}  ──────────────────
    # Include only books/podcasts that are not yet finished.
    prog1: dict[str, dict] = {
        p["libraryItemId"]: p
        for p in user1.get("mediaProgress", [])
        if not p.get("isFinished", False)
    }
    prog2: dict[str, dict] = {
        p["libraryItemId"]: p
        for p in user2.get("mediaProgress", [])
        if not p.get("isFinished", False)
    }

    common_ids = set(prog1.keys()) & set(prog2.keys())

    if not common_ids:
        print(f"No books currently being read by both {name1} and {name2}.")
        return

    # ── Fetch item metadata for titles ────────────────────────────────────────
    # items-in-progress gives us Library Item Minified objects with metadata.
    # Combine results from both users to maximise coverage.
    title_map: dict[str, str] = {}
    author_map: dict[str, str] = {}
    for api_key in (API_KEY_1, API_KEY_2):
        try:
            for item in get_items_in_progress(api_key):
                iid = item.get("id")
                if iid and iid not in title_map:
                    title_map[iid] = extract_title(item)
                    author_map[iid] = extract_author(item)
        except requests.HTTPError:
            pass  # Partial data is fine; we'll fall back to the item ID.

    # ── Fetch full items for chapter lists ────────────────────────────────────
    chapters_map: dict[str, list[dict]] = {}
    for item_id in common_ids:
        try:
            full_item = get_library_item(item_id, API_KEY_1)
            chapters_map[item_id] = full_item.get("media", {}).get("chapters", [])
        except requests.RequestException as exc:
            print(f"  Warning: could not fetch chapters for {item_id}: {exc}", file=sys.stderr)
            chapters_map[item_id] = []

    # ── Print results ─────────────────────────────────────────────────────────
    col = max(len(name1), len(name2))
    separator = "─" * (col + PROGRESS_BAR_WIDTH + 18)
    now_ms = time.time() * 1000

    print(f"Books being read by both {name1} and {name2}:")
    print()

    for item_id in sorted(
        common_ids,
        key=lambda i: title_map.get(i, i).lower(),
    ):
        title = title_map.get(item_id, item_id)
        author = author_map.get(item_id, "")
        p1 = prog1[item_id]
        p2 = prog2[item_id]

        ratio1 = p1.get("progress", 0.0)
        ratio2 = p2.get("progress", 0.0)
        cur1 = p1.get("currentTime", 0.0)
        cur2 = p2.get("currentTime", 0.0)
        dur = p1.get("duration") or p2.get("duration") or 0.0

        ahead = name1 if cur1 >= cur2 else name2
        diff_s = abs(cur1 - cur2)
        chapters = chapters_map.get(item_id, [])
        ch1 = find_chapter(chapters, cur1)
        ch2 = find_chapter(chapters, cur2)
        playing1 = now_ms - p1.get("lastUpdate", 0) < RECENTLY_PLAYED_S * 1000
        playing2 = now_ms - p2.get("lastUpdate", 0) < RECENTLY_PLAYED_S * 1000

        def chapter_str(ch: tuple[str, float] | None) -> str:
            if ch is None:
                return ""
            return f"  ·  {ch[0]}, {format_time(ch[1])} in chapter"

        heading = f"  {title}"
        if author:
            heading += f"  —  {author}"
        print(heading)
        print(f"  {separator}")
        print(
            f"  {'▶️ ' if playing1 else '⏸️ '}{name1:<{col}}  [{progress_bar(ratio1)}]  "
            f"{ratio1 * 100:5.1f}%  ({format_time(cur1)})"
            f"{chapter_str(ch1)}"
        )
        print(
            f"  {'▶️ ' if playing2 else '⏸️ '}{name2:<{col}}  [{progress_bar(ratio2)}]  "
            f"{ratio2 * 100:5.1f}%  ({format_time(cur2)})"
            f"{chapter_str(ch2)}"
        )
        if dur:
            print(f"  {'Total duration':<{col}}  {format_time(dur)}")
        if diff_s > 5:
            print(f"  {ahead} is ahead by {format_duration(diff_s)}")
        else:
            print(f"  Neck and neck!")
        print()


if __name__ == "__main__":
    # Tee stdout so we write to the console AND capture for the HTML page.
    _real_stdout = sys.stdout

    class _Tee(io.TextIOBase):
        def write(self, s: str) -> int:
            _real_stdout.write(s)
            self._buf.write(s)
            return len(s)
        def flush(self) -> None:
            _real_stdout.flush()
        def __init__(self):
            self._buf = io.StringIO()

    tee = _Tee()
    sys.stdout = tee
    try:
        main()
    finally:
        sys.stdout = _real_stdout

    # Write self-refreshing HTML page.
    text = tee._buf.getvalue()
    updated = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    out_path = HTML_OUT
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(f"""<!doctype html>
<html><head><meta charset="utf-8">
<meta http-equiv="refresh" content="300">
<title>Audiobook Progress</title>
<style>
  body {{ background: #1e1e2e; color: #cdd6f4; font-family: monospace;
          padding: 2rem; max-width: 900px; margin: auto; }}
  pre  {{ white-space: pre-wrap; font-size: 1rem; line-height: 1.6; }}
  footer {{ margin-top: 2rem; font-size: 0.8rem; color: #585b70; }}
</style>
</head><body>
<pre>{html.escape(text)}</pre>
<footer>Updated: {updated} &mdash; auto-refreshes every 5 min</footer>
</body></html>""")
