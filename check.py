import json
import os
import sys
import time

import requests

BRANCH = "District 5"
PAGE = "https://scenecinemas.com/english/d5"
MOVIE = "dune"  # matched against part of the title, case-insensitive

NTFY_TOPIC = os.environ["NTFY_TOPIC"].strip()
FILE = "seen.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


def send(title, text, url=None):
    """Send a push notification through ntfy.sh. Returns True on success."""
    headers = {"Title": title, "Priority": "high", "Tags": "clapper"}
    if url:
        headers["Click"] = url
    for attempt in range(4):
        try:
            r = requests.post(f"https://ntfy.sh/{NTFY_TOPIC}", data=text.encode("utf-8"),
                              headers=headers, timeout=(10, 30))
            if r.ok:
                return True
            print("ntfy error:", r.status_code, r.text[:200])
        except requests.RequestException as e:
            print(f"ntfy attempt {attempt + 1} failed: {e}")
        time.sleep(4)
    return False


def get_html(url):
    for attempt in range(3):
        try:
            r = requests.get(url, headers=HEADERS, timeout=(10, 25))
            r.raise_for_status()
            return r.text
        except requests.RequestException as e:
            print(f"GET {url} attempt {attempt + 1} failed: {e}")
            time.sleep(2)
    return None


def pretty(date):  # "2026-12-24" -> "24 Dec"
    _, m, d = date.split("-")
    names = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    return f"{int(d)} {names[int(m) - 1]}"


def find_films():
    html = get_html(PAGE)
    if html is None:
        sys.exit(f"Could not reach {PAGE}")
    marker = "window.SCENE_BRANCH_PROGRAM = "
    start = html.find(marker)
    if start == -1:
        sys.exit("Movie data not found - the site may have changed again")
    films = json.JSONDecoder().raw_decode(html, start + len(marker))[0]["films"]
    print(BRANCH, "->", len(films), "movies")
    return [f for f in films if MOVIE in f["title"].lower()]


def listing(shows, ids):
    """Readable lines for the given showtime ids, shortened if there are many."""
    lines = [shows[i] for i in ids]  # ids are already in date order
    extra = len(lines) - 15
    return "\n".join(lines[:15]) + (f"\n...and {extra} more" if extra > 0 else "")


def main():
    try:
        with open(FILE) as f:
            seen = json.load(f)
    except (OSError, ValueError):
        seen = {}

    films = find_films()
    if not films:
        print(f"'{MOVIE}' is not listed at {BRANCH} right now.")

    failed = False
    for film in films:
        url, title = film["url"], film["title"]
        days = film.get("days") or {}
        dates = sorted(days)
        shows = {}  # showtime id -> "24 Dec 1:00 PM (IMAX)"
        for date in dates:
            for block in days[date]:
                for s in block.get("shows", []):
                    shows[s["event_id"]] = f"{pretty(date)} {s['time']} ({block.get('format', '')})"

        old = seen.get(url)
        msg = None
        if old is None:  # first time: confirm what is already bookable
            body = ", ".join(pretty(d) for d in dates) or "no booking days yet"
            msg = (f"Watching {title}", f"{BRANCH}: {body}")
            old = {"dates": [], "shows": []}
        else:
            new_dates = [d for d in dates if d not in old["dates"]]
            new_shows = [i for i in shows if i not in old["shows"]]
            if new_dates:
                msg = (f"{title}: new booking dates",
                       f"{BRANCH}: " + ", ".join(pretty(d) for d in new_dates)
                       + "\n" + listing(shows, new_shows))
            elif new_shows:
                msg = (f"{title}: new showtimes", f"{BRANCH}:\n" + listing(shows, new_shows))

        if msg and not send(msg[0], msg[1], url):
            failed = True  # don't save, so it retries next run
            continue
        # remember everything ever seen, so a flickering listing can't alert twice
        seen[url] = {"name": title,
                     "dates": sorted(set(old["dates"]) | set(dates)),
                     "shows": sorted(set(old["shows"]) | set(shows))}

    with open(FILE, "w") as f:
        json.dump(seen, f, indent=2, sort_keys=True)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
