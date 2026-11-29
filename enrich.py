#!/usr/bin/env python3
"""Attach live player data to every entry in data/games.json.

Writes exactly two things:

    data/enrich.json           read by build.py at render time
    assets/covers/<id>.jpg     capsule art, committed so pages load no remote image

data/games.json is never written. Hand-written names, taglines and descriptions
stay the single source of truth; everything added here is machine-sourced and can
be deleted and regenerated at any time.

Sources, all keyless:
    steamcommunity SearchApps    title -> app id
    steamspy appdetails          review counts, owners, concurrent players, hours, languages
    protondb summaries           Steam Deck rating
    steam CDN                    capsule art (616x353)
    data/raw/*.json              list price of giveaways fetch_sources.py already saw

SteamSpy updates its catalogue slowly and still calls app 730 "Counter-Strike:
Global Offensive", so the app id is agreed on Steam's own search result and the
SteamSpy name is recorded but never used for matching.

Usage:
    python3 enrich.py --probe           print title -> app id candidates, write nothing
    python3 enrich.py                   fetch (24h cache), write enrich.json + covers
    python3 enrich.py --refresh         ignore the cache
    python3 enrich.py --only dota-2     one or more ids, comma separated
    python3 enrich.py --use-env-proxy   honour HTTP_PROXY/HTTPS_PROXY
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GAMES = ROOT / "data" / "games.json"
PINS = ROOT / "data" / "steam_appids.json"
COVER_SRC = ROOT / "data" / "cover_sources.json"
OUT = ROOT / "data" / "enrich.json"
RAW = ROOT / "data" / "raw"
COVERS = ROOT / "assets" / "covers"
CACHE = RAW / ".cache" / "enrich"

# Games whose art could not be refetched this run, so the file already on disk was
# reused. Collected here and reported once at the end instead of per game.
stale_pins: list[str] = []

SEARCH = "https://steamcommunity.com/actions/SearchApps/{}"
SPY = "https://steamspy.com/api.php?request=appdetails&appid={}"
PROTON = "https://www.protondb.com/api/v1/reports/summaries/{}.json"
COVER_PATHS = (
    "https://cdn.cloudflare.steamstatic.com/steam/apps/{}/capsule_616x353.jpg",
    "https://cdn.cloudflare.steamstatic.com/steam/apps/{}/header.jpg",
)

UA = "FreeGameRadar/1.0 (static site build; contact via limzero.com)"

# A search result is only trusted above this title similarity. Below it the
# entry is recorded as "no Steam page" instead of guessing, because a wrong app
# id would put another game's reviews and cover on the page.
MIN_MATCH = 0.72

# Steam's own review bands, in the order the store page applies them.
BANDS = (
    (95, 500, "overwhelming_positive"),
    (80, 0, "very_positive"),
    (70, 0, "mostly_positive"),
    (40, 0, "mixed"),
    (20, 0, "mostly_negative"),
    (0, 0, "very_negative"),
)

CACHE_TTL = 24 * 3600


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def norm(title: str) -> str:
    """Fold a title to something two storefronts can agree on.

    'Bread & Fred' and Epic's 'Bread and Fred' have to collide, 'Pokémon' has to
    lose its accent, and trademark marks have to disappear.
    """
    text = unicodedata.normalize("NFKD", str(title or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower().replace("&", " and ")
    text = re.sub(r"[™®©]", " ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()


class Fetcher:
    """Tiny HTTP client: no proxy by default, JSON or bytes out, cache on disk."""

    def __init__(self, use_env_proxy: bool, timeout: int, refresh: bool):
        if use_env_proxy:
            self.opener = urllib.request.build_opener()
        else:
            self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.timeout = timeout
        self.refresh = refresh
        CACHE.mkdir(parents=True, exist_ok=True)

    def _cached(self, url: str) -> Path:
        key = re.sub(r"[^A-Za-z0-9]+", "-", url)[-120:]
        return CACHE / f"{key}.bin"

    def raw(self, url: str, *, ttl: int = CACHE_TTL) -> bytes | None:
        path = self._cached(url)
        if path.exists() and not self.refresh:
            age = time.time() - path.stat().st_mtime
            if age < ttl:
                return path.read_bytes() or None
        request = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                body = response.read()
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError):
            return None
        path.write_bytes(body)
        return body or None

    def json(self, url: str, *, ttl: int = CACHE_TTL):
        body = self.raw(url, ttl=ttl)
        if not body:
            return None
        try:
            return json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None


def search(fetcher: Fetcher, title: str) -> list[dict]:
    hits = fetcher.json(SEARCH.format(urllib.parse.quote(title)))
    if not isinstance(hits, list):
        return []
    rows = []
    for hit in hits:
        appid = hit.get("appid")
        name = hit.get("name") or ""
        if not appid or not name:
            continue
        rows.append({"appId": int(appid), "name": name, "score": round(similarity(title, name), 3)})
    rows.sort(key=lambda row: -row["score"])
    return rows


def verdict_for(percent: float, total: int) -> str:
    for floor, minimum_reviews, name in BANDS:
        if percent >= floor and total >= minimum_reviews:
            return name
    return "very_negative"


def parse_owners(text: str | None) -> dict | None:
    numbers = re.findall(r"[\d,]+", text or "")
    if len(numbers) < 2:
        return None
    low, high = (int(n.replace(",", "")) for n in numbers[:2])
    if high <= 0:
        return None
    return {"low": low, "high": high}


def load_list_prices() -> dict[str, dict]:
    """Original prices for titles that were free *as a promotion*, not always free.

    fetch_sources.py already records both numbers on every offer it sees; this
    only lifts the ones where the publisher was charging money at some point.
    """
    found: dict[str, dict] = {}
    for path in sorted(RAW.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        for item in payload.get("items") or []:
            price = item.get("price") or {}
            original = price.get("original")
            if not isinstance(original, (int, float)) or original <= 0:
                continue
            title = item.get("title")
            if not title:
                continue
            key = norm(title)
            previous = found.get(key)
            if previous and previous["amount"] >= original:
                continue
            found[key] = {
                "amount": round(float(original), 2),
                "currency": price.get("currency") or "USD",
                "source": item.get("source") or path.stem,
                "observedAt": item.get("fetchedAt") or payload.get("fetchedAt"),
            }
    return found


def resolve(fetcher: Fetcher, game: dict, pins: dict, probe: bool) -> tuple[int | None, str, list[dict]]:
    gid = game["id"]
    if gid in pins:
        pinned = pins[gid]
        return (int(pinned) if pinned else None), "pinned", []
    rows = search(fetcher, game["title"])
    if probe:
        return (rows[0]["appId"] if rows and rows[0]["score"] >= MIN_MATCH else None), "probe", rows
    time.sleep(0.4)
    if not rows:
        return None, "not-found", []
    best = rows[0]
    if best["score"] < MIN_MATCH:
        return None, f"weak match {best['score']}", rows[:3]
    return best["appId"], f"search {best['score']}", rows[:3]


def load_cover_sources() -> dict[str, str]:
    """Hand-pinned art for games whose Steam capsule is missing or wrong.

    Keeping this explicit rather than scraping each publisher's og:image is a
    deliberate trade: a stale pin fails loudly ('cover 404'), while og:image
    scraping quietly picks the wrong picture — zenless.hoyoverse.com returns a
    Honkai: Star Rail banner, which is how this file came to exist.
    """
    if not COVER_SRC.exists():
        return {}
    try:
        payload = json.loads(COVER_SRC.read_text(encoding="utf-8"))
    except ValueError:
        return {}
    out: dict[str, str] = {}
    for gid, spec in (payload.get("games") or {}).items():
        url = (spec or {}).get("url")
        if isinstance(url, str) and url.startswith("http"):
            out[gid] = url
    return out


def sniffformat(blob: bytes) -> str | None:
    """Return the file extension for a JPEG/PNG/WebP blob, or None."""
    if blob[:2] == b"\xff\xd8":
        return "jpg"
    if blob[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if blob[:4] == b"RIFF" and blob[8:12] == b"WEBP":
        return "webp"
    return None


def stored_cover(gid: str) -> str | None:
    for ext in ("jpg", "png", "webp"):
        path = COVERS / f"{gid}.{ext}"
        if path.exists() and path.stat().st_size > 4000:
            return f"assets/covers/{gid}.{ext}"
    return None


def save_cover(gid: str, blob: bytes) -> str | None:
    """Write the blob under the extension it actually is, and drop stale ones.

    The extension has to follow the bytes: several publishers only serve WebP or
    PNG, and renaming a WebP to .jpg is the kind of thing that works locally and
    then breaks one browser somewhere.
    """
    ext = sniffformat(blob)
    if not ext or len(blob) <= 4000:
        return None
    COVERS.mkdir(parents=True, exist_ok=True)
    for other in ("jpg", "png", "webp"):
        if other != ext:
            (COVERS / f"{gid}.{other}").unlink(missing_ok=True)
    (COVERS / f"{gid}.{ext}").write_bytes(blob)
    return f"assets/covers/{gid}.{ext}"


def resolve_cover(fetcher: Fetcher, gid: str, source: str | None, refresh: bool) -> str | None:
    """Pinned source first, then Steam's capsule. Existing files win unless refreshing."""
    if not refresh:
        cached = stored_cover(gid)
        if cached:
            return cached
    blob = fetcher.raw(source, ttl=0) if source else None
    saved = save_cover(gid, blob) if blob else None
    if saved:
        return saved
    # A pinned URL that has rotted must not wipe art that was already on disk: the
    # pin is how a *better* picture gets in, never the only copy of one. Two pins
    # carry a build hash and will rot, so this path is the normal one, not the edge.
    kept = stored_cover(gid)
    if kept:
        stale_pins.append(gid)
    return kept


def steam_cover(fetcher: Fetcher, gid: str, appid: int, refresh: bool) -> str | None:
    if not refresh:
        cached = stored_cover(gid)
        if cached:
            return cached
    for template in COVER_PATHS:
        blob = fetcher.raw(template.format(appid), ttl=0)
        if blob:
            saved = save_cover(gid, blob)
            if saved:
                return saved
    # Same rule as the pins: a failed refetch keeps whatever is already filed.
    kept = stored_cover(gid)
    if kept:
        stale_pins.append(gid)
    return kept


def build_entry(fetcher: Fetcher, gid: str, appid: int, refresh: bool, cover: str | None) -> dict:
    spy = fetcher.json(SPY.format(appid)) or {}
    if not isinstance(spy, dict):
        spy = {}
    time.sleep(1.1)

    positive = int(spy.get("positive") or 0)
    negative = int(spy.get("negative") or 0)
    total = positive + negative
    percent = round(positive * 100 / total, 1) if total else None

    languages = [part.strip() for part in str(spy.get("languages") or "").split(",") if part.strip()]
    hours = spy.get("average_forever")
    ccu = spy.get("ccu")

    proton = fetcher.json(PROTON.format(appid), ttl=CACHE_TTL) or {}
    if not isinstance(proton, dict):
        proton = {}

    cover_rel = cover

    # SteamSpy ships a placeholder row for apps it has not indexed yet — every
    # one of them reads "0 .. 20,000" owners, zero reviews and zero players.
    # Writing those through would put "0 playing now" on a game with millions of
    # players, so anything tied to the sample only counts once reviews exist.
    indexed = total > 0
    entry: dict = {
        "steamAppId": appid,
        "steamName": spy.get("name"),
        "cover": cover_rel,
        "ccu": int(ccu) if indexed and isinstance(ccu, int) and ccu > 0 else None,
        "avgHours": round(hours / 60) if indexed and isinstance(hours, (int, float)) and hours > 0 else None,
        "owners": parse_owners(spy.get("owners")) if indexed else None,
        "simplifiedChinese": "Simplified Chinese" in languages if languages else None,
        "review": None,
        "proton": None,
        "fetchedAt": now_iso(),
    }
    if indexed:
        entry["review"] = {
            "positive": positive,
            "negative": negative,
            "total": total,
            "percent": percent,
            "verdict": verdict_for(percent, total),
        }
    if proton.get("tier"):
        entry["proton"] = {
            "tier": proton.get("tier"),
            "bestTier": proton.get("bestReportedTier"),
            "reports": proton.get("total"),
        }
    return entry


def main() -> int:
    parser = argparse.ArgumentParser(description="Enrich games.json entries with live player data")
    parser.add_argument("--probe", action="store_true", help="print search candidates and exit")
    parser.add_argument("--refresh", action="store_true", help="ignore the 24h cache")
    parser.add_argument("--only", default="", help="comma separated game ids")
    parser.add_argument("--timeout", type=int, default=25)
    parser.add_argument("--use-env-proxy", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    games = json.loads(GAMES.read_text(encoding="utf-8"))["games"]
    pins = json.loads(PINS.read_text(encoding="utf-8")) if PINS.exists() else {}
    fetcher = Fetcher(args.use_env_proxy, args.timeout, args.refresh)
    cover_sources = load_cover_sources()

    wanted = {part.strip() for part in args.only.split(",") if part.strip()}
    if wanted:
        games = [game for game in games if game["id"] in wanted]

    if args.probe:
        for game in games:
            appid, why, rows = resolve(fetcher, game, pins, probe=True)
            head = f"{appid}" if appid else "----"
            print(f"{game['id']:26} {head:>8}  {game['title']}")
            for row in rows[:3]:
                print(f"{'':38} {row['score']:.2f}  {row['appId']:>8}  {row['name']}")
            time.sleep(0.4)
        return 0

    previous: dict = {}
    if OUT.exists():
        try:
            previous = json.loads(OUT.read_text(encoding="utf-8")).get("games") or {}
        except ValueError:
            previous = {}

    prices = load_list_prices()
    # --only refreshes a subset, so it starts from what is already on disk.
    # Without it the run covers every game, and anything else would be stale
    # leftovers from a previous data file.
    entries: dict[str, dict] = dict(previous) if wanted else {}
    appids: dict[str, int | None] = {}
    missed: list[str] = []
    no_appid: list[str] = []
    no_cover: list[str] = []

    for index, game in enumerate(games, start=1):
        gid = game["id"]
        pinned_art = cover_sources.get(gid)
        appid, why, _ = resolve(fetcher, game, pins, probe=False)
        appids[gid] = appid
        if appid is None:
            no_appid.append(f"{gid} ({why})")
            # No Steam page, but the card still needs a picture: an entry is worth
            # keeping when a pinned source exists, otherwise the older entry goes.
            art = resolve_cover(fetcher, gid, pinned_art, args.refresh)
            if art:
                entries[gid] = {"cover": art, "fetchedAt": now_iso()}
            else:
                no_cover.append(gid)
                entries.pop(gid, None)
            if not args.quiet:
                print(
                    f"[{index:2}/{len(games)}] {gid:26} no Steam page — {why}"
                    f"  art {art or 'none'}"
                )
            continue
        cover = resolve_cover(fetcher, gid, pinned_art, args.refresh) if pinned_art else None
        if not cover:
            cover = steam_cover(fetcher, gid, appid, args.refresh)
        if not cover:
            no_cover.append(gid)
        entry = build_entry(fetcher, gid, appid, args.refresh, cover)
        if not entry.get("review") and not entry.get("ccu"):
            missed.append(gid)
        entries[gid] = entry
        if not args.quiet:
            review = entry["review"]
            percent = f"{review['percent']}%" if review else "n/a"
            print(
                f"[{index:2}/{len(games)}] {gid:26} {appid:>8}  "
                f"{percent:>6}  ccu {entry['ccu'] or 0:>7}  {entry['cover'] or 'no art'}"
            )

    for game in games:
        key = norm(game["title"])
        price = prices.get(key)
        entry = entries.get(game["id"])
        if price and entry:
            entry["listPrice"] = price
        elif price and game["id"] not in entries:
            entries[game["id"]] = {"listPrice": price, "fetchedAt": now_iso()}

    payload = {
        "$comment": (
            "Generated by enrich.py — machine-sourced player data. Never hand edit; "
            "the hand-written copy lives in data/games.json."
        ),
        "generatedAt": now_iso(),
        "games": {gid: entries[gid] for gid in sorted(entries)},
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Report only what this run covered: with --only the file keeps entries the
    # run never touched, and counting those would make the summary meaningless.
    scope = {gid: entries[gid] for gid in {game["id"] for game in games} if gid in entries}
    with_art = sum(1 for entry in scope.values() if entry.get("cover"))
    with_review = sum(1 for entry in scope.values() if entry.get("review"))
    with_price = sum(1 for entry in scope.values() if entry.get("listPrice"))
    print(
        f"enriched {len(scope)}/{len(games)} — {with_art} covers, {with_review} review sets, "
        f"{with_price} list prices -> {OUT.relative_to(ROOT)}"
    )
    if no_appid:
        print(f"no Steam page ({len(no_appid)}): {', '.join(no_appid)}")
    if missed:
        print(f"empty payload ({len(missed)}): {', '.join(missed)}")
    if no_cover:
        print(f"no cover art ({len(no_cover)}): {', '.join(no_cover)} — check data/cover_sources.json")
    if stale_pins:
        print(
            f"refetch failed, kept stored art ({len(stale_pins)}): {', '.join(sorted(stale_pins))} "
            "— the pin probably rotted (build hash in the URL); replace it when convenient"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
