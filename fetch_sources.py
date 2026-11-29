#!/usr/bin/env python3
"""Collect free-game data from five upstreams into data/raw/.

This script never writes data/games.json. It fetches, normalises and then prints
a review report, so a human decides what enters the site. That split is
deliberate: free status is a fact that machines can check, but the radar score,
tagline and "is it worth your time" judgement cannot be generated.

Two kinds of source, and the difference matters:

    fact sources         epic, steam, gog — a machine-readable price, window or
                         licence state that can be asserted as true right now
    announcement feeds   psplus, xbox, prime — an official blog post naming this
                         month's lineup. Authoritative for *what*, silent on the
                         exact window, so these never enter the candidate list.
                         They get their own report section and require a human.

Usage:
    python3 fetch_sources.py                        # all five sources
    python3 fetch_sources.py --epic                 # one fact source (fast, no rate limit)
    python3 fetch_sources.py --steam --steam-limit 20
    python3 fetch_sources.py --steam --weekend-watch 80   # deeper free-weekend probe
    python3 fetch_sources.py --gog --gog-limit 40   # GOG freeware + giveaway banner
    python3 fetch_sources.py --blogs                # only the three announcement feeds
    python3 fetch_sources.py --no-blogs --no-gog    # Epic + Steam only
    python3 fetch_sources.py --country CN --locale zh-CN
    python3 fetch_sources.py --report-only          # offline: rebuild report from data/raw/
    python3 fetch_sources.py --alert                # print one ALERT line when a human is needed
    python3 fetch_sources.py --use-env-proxy        # opt in to HTTP_PROXY/HTTPS_PROXY

Outputs:
    data/raw/epic.json      normalised Epic offers + skipped items
    data/raw/steam.json     normalised Steam free-to-play candidates + free weekends
    data/raw/gog.json       GOG freeware catalog + giveaway banner target
    data/raw/psplus.json    PlayStation Plus monthly lineup (announcement)
    data/raw/xbox.json      Xbox free play days (announcement)
    data/raw/prime.json     Prime Gaming monthly lineup (announcement)
    data/raw/ALERT.md       written by --alert when something needs a human today
    data/raw/report.md      human review report (also printed to stdout)

Sources:
    Epic    store-site-backend-static.ak.epicgames.com/freeGamesPromotions
            Undocumented Store frontend endpoint. No key. It has changed shape
            before, so the previous good snapshot is kept if a fetch fails.
    Steam   store.steampowered.com/search/results (maxprice=free) for the app id
            list, then store.steampowered.com/api/appdetails per app.
            appdetails takes exactly one appid; comma-separated ids return 400.
    GOG     catalog.gog.com/v1/catalog?price=between:0,0 for permanent freeware,
            plus www.gog.com/en/ to find the giveaway banner and the product page
            it points at. The product page renders "Now on giveaway" server-side,
            which is the only giveaway flag GOG exposes; the end date lives in
            client-side Angular state and is not in the HTML at all.
    Blogs   item titles, not page bodies. All three publishers put the lineup in
            the post title ("PlayStation Plus Monthly Games for December: A, B
            and C"), which is far more stable than scraping article HTML.

Known gaps, on purpose:
    - Epic's upcoming feed only marks a promotion, not its price. An upcoming
      offer with discountPercentage == 0 is *probably* a giveaway; it is listed
      as low confidence and never treated as fact.
    - Steam free weekends have no listing endpoint. Steamworks states the free
      package appears only on the game's own store page, so they are found by
      probing a watchlist for a free-licence sub (see the free-weekend section).
      The end time is derived from Steamworks' documented Thursday 10:00 ->
      Monday 10:00 PT window and flagged as estimated.
    - GOG giveaways have no machine-readable end time. The report says "on
      giveaway" and links the store page; the human reads the countdown there.
    - Prime Gaming, PlayStation and Xbox storefronts are NOT scraped. All three
      sit behind a login or a JS-only shell: gaming.amazon.com redirects to an
      empty Luna SPA, and the PS Store chihiro container returns 403 to every
      header combination tried. Their announcements are covered via the blogs
      above; the actual claim pages are not.
    - Nintendo has no comparable announcement feed and is not covered.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GAMES_FILE = ROOT / "data" / "games.json"
RAW_DIR = ROOT / "data" / "raw"
CACHE_DIR = RAW_DIR / ".cache" / "steam"

EPIC_ENDPOINT = "https://store-site-backend-static.ak.epicgames.com/freeGamesPromotions"
STEAM_SEARCH = "https://store.steampowered.com/search/results/"
STEAM_APPDETAILS = "https://store.steampowered.com/api/appdetails"

USER_AGENT = "FreeGameRadarBot/0.1 (data review tool; contact: site owner)"
EXPIRING_WINDOW = timedelta(hours=72)

STEAM_FEATURED = "https://store.steampowered.com/api/featuredcategories"
WEEKEND_WATCHLIST = RAW_DIR / ".cache" / "free-weekend-watchlist.json"
STORE_APP_ID = re.compile(r"store\.steampowered\.com/app/(\d+)")

GOG_CATALOG = "https://catalog.gog.com/v1/catalog"
GOG_HOME = "https://www.gog.com/en/"
# GOG files demos, soundtracks and artbooks under productType "game", and they
# dominate a "trending" sweep of the free catalogue. They stay in the matching
# set (a demo can legitimately match a record) but are never printed as a
# candidate: "Office Party Tech Demo" is not something to put on the radar.
GOG_NON_GAME = re.compile(r"\b(demo|soundtrack|artbook|art book|wallpapers?|beta|playtest|benchmark|dlc)\b", re.I)

# Announcement feeds. `pattern` is matched against the post title only — that is
# where all three publishers put the lineup, and it changes far less often than
# the article markup. `strip` removes the trailing "and More" that turns a real
# game name into a game called "More".
BLOG_FEEDS = {
    "psplus": {
        "url": "https://blog.playstation.com/tag/playstation-plus/feed/",
        "pattern": r"PlayStation Plus Monthly Games for (?P<month>[A-Za-z]+)\s*:\s*(?P<list>.+)$",
        "platforms": ["PlayStation"],
        "label": "PS Plus monthly",
        "note": "需要 PS Plus 会员才能领取，且只在订阅期内可玩；领取窗口到月底。",
    },
    "xbox": {
        "url": "https://news.xbox.com/en-us/feed/",
        "pattern": r"^Free Play Days\s*[–—-]\s*(?P<list>.+)$",
        "platforms": ["Xbox"],
        "label": "Xbox free play days",
        "note": "限时免费试玩，不是永久拥有；通常周四到周日。",
    },
    "prime": {
        "url": "https://primegaming.blog/feed/",
        "pattern": r"Prime Gaming (?P<month>[A-Za-z]+) Content Update\s*:\s*(?P<list>.+)$",
        "platforms": ["PC"],
        "label": "Prime Gaming monthly",
        "note": "需要 Amazon Prime 会员；领取后永久保留，但要逐个手领。",
    },
}

# Seed list of games that run free weekends often enough to be worth a poll.
# This is a shortcut, not a whitelist: a wrong or delisted id only costs one
# request, and misses are expected. Once a weekend is detected the appid is
# appended to the persisted watchlist, so the list mostly matters for the first
# hit of each title.
WEEKEND_REGULARS = {
    "359550": "Rainbow Six Siege",
    "381210": "Dead by Daylight",
    "1158310": "Crusader Kings III",
    "949230": "Cities: Skylines II",
    "1677280": "Company of Heroes 3",
    "548430": "Deep Rock Galactic",
    "2605790": "Deep Rock Galactic: Rogue Core",
    "307960": "IL-2 Sturmovik",
    "440900": "Conan Exiles",
    "686810": "Hell Let Loose",
    "393380": "Squad",
    "1142710": "Total War: WARHAMMER III",
    "1063730": "New World",
    "3282300": "Mistfall Hunter",
}


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #
def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso_seconds(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def money(cents: int | float | None) -> float | None:
    """Epic prices are integer cents; the site reads decimal units."""
    if cents is None:
        return None
    return round(float(cents) / 100, 2)


def normalize_title(title: str) -> str:
    """Loose key for matching upstream titles against data/games.json."""
    text = str(title or "").lower()
    text = text.replace("&", "and")
    text = re.sub(r"[\u2122\u00ae\u00a9]", "", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    text = re.sub(r"^(the)\s+", "", text.strip())
    return re.sub(r"\s+", " ", text).strip()


def clamp(text: str | None, limit: int) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def make_opener(use_env_proxy: bool) -> urllib.request.OpenerDirector:
    """Default to a direct connection.

    On this machine HTTP(S)_PROXY point at a local app proxy that intermittently
    fails TLS, so the default is to bypass it entirely.
    """
    if use_env_proxy:
        return urllib.request.build_opener()
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


class Fetcher:
    def __init__(self, opener: urllib.request.OpenerDirector, timeout: float, verbose: bool = True):
        self.opener = opener
        self.timeout = timeout
        self.verbose = verbose

    def get(self, url: str, *, accept: str = "application/json", retries: int = 3) -> str:
        last_error: Exception | None = None
        for attempt in range(1, retries + 1):
            request = urllib.request.Request(
                url,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": accept,
                    "Accept-Language": "en-US,en;q=0.9",
                },
            )
            try:
                with self.opener.open(request, timeout=self.timeout) as response:
                    return response.read().decode("utf-8", "replace")
            except urllib.error.HTTPError as error:
                last_error = error
                if error.code == 429 or 500 <= error.code < 600:
                    wait = 2.0 * attempt
                    if self.verbose:
                        print(f"    HTTP {error.code}, retrying in {wait:.0f}s", file=sys.stderr)
                    time.sleep(wait)
                    continue
                raise
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                last_error = error
                if attempt == retries:
                    break
                wait = 2.0 * attempt
                if self.verbose:
                    print(f"    network error ({error}), retrying in {wait:.0f}s", file=sys.stderr)
                time.sleep(wait)
        raise RuntimeError(f"request failed after {retries} attempts: {url} — {last_error}")


# --------------------------------------------------------------------------- #
# Epic
# --------------------------------------------------------------------------- #
def epic_offers(element: dict) -> list[dict]:
    """Flatten Epic's nested promotionalOffers groups into a flat list."""
    promotions = element.get("promotions") or {}
    flat: list[dict] = []
    for group in promotions.get("promotionalOffers") or []:
        flat.extend(group.get("promotionalOffers") or [])
    return flat


def epic_upcoming(element: dict) -> list[dict]:
    promotions = element.get("promotions") or {}
    flat: list[dict] = []
    for group in promotions.get("upcomingPromotionalOffers") or []:
        flat.extend(group.get("promotionalOffers") or [])
    return flat


def epic_slug(element: dict) -> str | None:
    for mapping in element.get("offerMappings") or []:
        slug = (mapping or {}).get("pageSlug")
        if slug:
            return slug
    product_slug = element.get("productSlug")
    if product_slug:
        return product_slug.rsplit("/", 1)[-1]
    return element.get("urlSlug")


def epic_item(
    element: dict,
    slug: str | None,
    locale: str,
    free_type: str,
    price: dict,
    starts: str | None,
    ends: str | None,
    fetched_at: str,
) -> dict:
    return {
        "source": "epic",
        "sourceId": element.get("id"),
        "title": element.get("title") or "(untitled)",
        "slug": slug,
        "developer": element.get("developerDisplayName") or None,
        "releaseYear": None,
        "genres": [],
        "platforms": ["PC"],
        "freeType": free_type,
        "price": price,
        "claimStarts": starts,
        "claimEnds": ends,
        "storeUrl": f"https://store.epicgames.com/{locale}/p/{slug}" if slug else None,
        "officialUrl": None,
        "description": clamp(element.get("description"), 240),
        "confidence": "confirmed",
        "fetchedAt": fetched_at,
    }


def fetch_epic(fetcher: Fetcher, country: str, locale: str) -> dict:
    query = urllib.parse.urlencode({"locale": locale, "country": country, "allowCountries": country})
    raw = fetcher.get(f"{EPIC_ENDPOINT}?{query}")
    try:
        payload = json.loads(raw)
        elements = payload["data"]["Catalog"]["searchStore"]["elements"]
    except (json.JSONDecodeError, KeyError, TypeError) as error:
        raise RuntimeError(f"Epic response shape changed — {error}") from error

    fetched_at = iso_seconds(now_utc())
    items: list[dict] = []
    upcoming: list[dict] = []
    skipped: list[dict] = []

    for element in elements:
        total = ((element.get("price") or {}).get("totalPrice")) or {}
        original = total.get("originalPrice")
        current = total.get("discountPrice")
        currency = total.get("currencyCode") or "USD"
        title = element.get("title") or "(untitled)"
        offers = epic_offers(element)
        slug = epic_slug(element)

        price = {"original": money(original), "now": money(current), "currency": currency}

        # Epic lists every item in the Free Games programme here, so the
        # `freegames` category is not a signal. Price is: a giveaway is
        # "was X, now 0" and carries an active window; free-to-play is
        # "was 0, now 0"; everything else is a discount and does not belong on
        # the site.
        if current == 0 and (original or 0) > 0 and offers:
            items.append(
                epic_item(
                    element, slug, locale, "Free to Keep", price,
                    offers[0].get("startDate"), offers[0].get("endDate"), fetched_at,
                )
            )
        elif current == 0 and (original or 0) == 0:
            items.append(epic_item(element, slug, locale, "Free to Play", price, None, None, fetched_at))
        else:
            skipped.append(
                {
                    "title": title,
                    "reason": "discount" if current != original else "full price",
                    "price": {"original": money(original), "now": money(current), "currency": currency},
                }
            )
            # A discount with a pending zero-percent promotion is very likely
            # next week's giveaway. Treat as a hint, never as a fact.
            for offer in epic_upcoming(element):
                percentage = ((offer.get("discountSetting") or {}).get("discountPercentage"))
                starts = parse_iso(offer.get("startDate"))
                if percentage == 0 and starts and starts > now_utc():
                    upcoming.append(
                        {
                            "source": "epic",
                            "title": title,
                            "slug": slug,
                            "price": {"original": money(original), "now": money(current), "currency": currency},
                            "claimStarts": offer.get("startDate"),
                            "claimEnds": offer.get("endDate"),
                            "confidence": "guess",
                            "note": "upcoming promotion with 0% discount — Epic does not publish the future price",
                        }
                    )

    return {
        "source": "epic",
        "endpoint": EPIC_ENDPOINT,
        "fetchedAt": fetched_at,
        "country": country,
        "locale": locale,
        "counts": {
            "seen": len(elements),
            "giveaways": sum(1 for i in items if i["freeType"] == "Free to Keep"),
            "freeToPlay": sum(1 for i in items if i["freeType"] == "Free to Play"),
            "skipped": len(skipped),
            "upcoming": len(upcoming),
        },
        "items": items,
        "upcoming": upcoming,
        "skipped": skipped,
    }


# --------------------------------------------------------------------------- #
# Steam
# --------------------------------------------------------------------------- #
def steam_search_page(
    fetcher: Fetcher, start: int, country: str, language: str, sort_by: str
) -> tuple[list[str], int]:
    query = urllib.parse.urlencode(
        {
            "query": "",
            "start": start,
            "count": 100,
            "maxprice": "free",
            "category1": 998,  # games only
            "sort_by": sort_by,
            "infinite": 1,
            "json": 1,
            "cc": country,
            "l": language,
        }
    )
    raw = fetcher.get(f"{STEAM_SEARCH}?{query}", accept="application/json, text/javascript, */*")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"Steam search returned non-JSON — {error}") from error
    html = payload.get("results_html") or ""
    appids = re.findall(r'data-ds-appid="(\d+)"', html)
    return appids, int(payload.get("total_count") or 0)


def steam_appids(
    fetcher: Fetcher, limit: int, country: str, language: str, sort_by: str
) -> tuple[list[str], int]:
    """Walk the free-game search results.

    `_ASC` is the storefront default order, which surfaces prominent titles;
    `Reviews_DESC` favours small games with a high positive ratio. Neither is a
    popularity metric you can quote, so the sort is recorded in the snapshot and
    the human still decides what is worth listing.
    """
    found: list[str] = []
    seen: set[str] = set()
    total = 0
    for page in range(3):
        appids, total = steam_search_page(fetcher, page * 100, country, language, sort_by)
        if not appids:
            break
        for appid in appids:
            if appid not in seen:
                seen.add(appid)
                found.append(appid)
        if len(found) >= limit:
            break
        time.sleep(1.0)
    return found[:limit], total


def steam_appdetails(fetcher: Fetcher, appid: str, country: str, language: str, ttl_hours: float) -> dict | None:
    cache_file = CACHE_DIR / f"{appid}.json"
    if cache_file.exists() and ttl_hours > 0:
        age_hours = (time.time() - cache_file.stat().st_mtime) / 3600
        if age_hours < ttl_hours:
            try:
                return json.loads(cache_file.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                pass

    query = urllib.parse.urlencode({"appids": appid, "cc": country, "l": language})
    raw = fetcher.get(f"{STEAM_APPDETAILS}?{query}")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return None
    entry = payload.get(appid) or {}
    if not entry.get("success"):
        return None
    data = entry.get("data") or {}
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def release_year(data: dict) -> int | None:
    date_text = (data.get("release_date") or {}).get("date") or ""
    match = re.search(r"(19|20)\d{2}", date_text)
    return int(match.group(0)) if match else None


def fetch_steam(
    fetcher: Fetcher,
    limit: int,
    country: str,
    language: str,
    delay: float,
    ttl_hours: float,
    sort_by: str = "_ASC",
) -> dict:
    appids, total = steam_appids(fetcher, limit, country, language, sort_by)
    fetched_at = iso_seconds(now_utc())
    items: list[dict] = []
    skipped: list[dict] = []

    for index, appid in enumerate(appids, start=1):
        try:
            data = steam_appdetails(fetcher, appid, country, language, ttl_hours)
        except RuntimeError as error:
            skipped.append({"appid": appid, "reason": f"fetch failed: {error}"})
            continue
        if not data:
            skipped.append({"appid": appid, "reason": "no appdetails"})
            continue
        if data.get("type") != "game":
            skipped.append({"appid": appid, "reason": f"type={data.get('type')}"})
            continue
        if not data.get("is_free"):
            skipped.append({"appid": appid, "reason": "not free at fetch time"})
            continue

        genres = [g.get("description") for g in data.get("genres") or [] if g.get("description")]
        genres = [g for g in genres if g != "Free To Play"]
        platforms = [name for name, ok in (data.get("platforms") or {}).items() if ok]
        categories = [c.get("description") for c in data.get("categories") or [] if c.get("description")]

        items.append(
            {
                "source": "steam",
                "sourceId": appid,
                "title": data.get("name"),
                "slug": None,
                "developer": (data.get("developers") or [None])[0],
                "publisher": (data.get("publishers") or [None])[0],
                "releaseYear": release_year(data),
                "genres": genres,
                "steamGenres": genres,
                "steamCategories": categories,
                "platforms": ["PC"] if platforms else [],
                "freeType": "Free to Play",
                "price": {"original": 0.0, "now": 0.0, "currency": None},
                "claimStarts": None,
                "claimEnds": None,
                "storeUrl": f"https://store.steampowered.com/app/{appid}",
                "officialUrl": data.get("website") or None,
                "description": clamp(data.get("short_description"), 240),
                "hasInAppPurchases": "In-App Purchases" in categories,
                "confidence": "confirmed",
                "fetchedAt": fetched_at,
            }
        )
        if index < len(appids):
            time.sleep(delay)

    return {
        "source": "steam",
        "endpoint": STEAM_APPDETAILS,
        "fetchedAt": fetched_at,
        "country": country,
        "language": language,
        "sortBy": sort_by,
        "counts": {
            "candidates": len(appids),
            "kept": len(items),
            "skipped": len(skipped),
            "librarySize": total,
        },
        "items": items,
        "skipped": skipped,
    }


# --------------------------------------------------------------------------- #
# Steam free weekends
# --------------------------------------------------------------------------- #
# Steamworks states the constraint plainly: during a free weekend a temporary
# free package appears on the game's own store page next to the paid one, and
# "by default free weekends are not promoted anywhere else in the store". There
# is no "list every free weekend" endpoint, so discovery has to poll appids we
# have a reason to care about and look for that free package. The documented
# tell is a subscription with `is_free_license: true` while `is_free` stays
# false — a permanently free game sets `is_free: true` instead.
#
# The end time is not published either. Steamworks documents the usual window as
# Thursday 10:00 PT to Monday 10:00 PT, so the window is derived from that and
# every item is flagged `claimEndsEstimated`. Never present it as exact.


def pacific() -> timezone | ZoneInfo:
    try:
        return ZoneInfo("America/Los_Angeles")
    except Exception:  # no tzdata on the box — fall back to standard time
        return timezone(timedelta(hours=-8))


def weekend_window(now: datetime) -> tuple[datetime, datetime]:
    """Thursday 10:00 PT → Monday 10:00 PT around `now`."""
    zone = pacific()
    local = now.astimezone(zone)
    ten = local.replace(hour=10, minute=0, second=0, microsecond=0)

    # Most recent Thursday 10:00 (weekday: Mon=0 … Sun=6, Thursday=3).
    back = (local.weekday() - 3) % 7
    start = ten - timedelta(days=back)
    if start > local:
        start -= timedelta(days=7)

    # The window is fixed at four days, so the end is Thursday + 4. Computing it
    # relative to the start keeps the pair consistent; deriving it from "next
    # Monday" instead drifts to an 11-day window when now falls before Thursday
    # 10:00.
    end = start + timedelta(days=4)
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)


def free_weekend_sub(data: dict) -> dict | None:
    for group in data.get("package_groups") or []:
        for sub in group.get("subs") or []:
            if sub.get("is_free_license") and (sub.get("price_in_cents_with_discount") or 0) == 0:
                return sub
    return None


def weekend_watchlist(existing: list[dict]) -> list[str]:
    """Appids worth polling for a free weekend.

    Seeded from titles we already publish, then from whatever was spotted in a
    previous run. Free weekends recur, so yesterday's hit is tomorrow's lead.
    """
    seen: list[str] = []
    for game in existing:
        match = STORE_APP_ID.search(str(game.get("officialUrl") or ""))
        if match:
            seen.append(match.group(1))
    if WEEKEND_WATCHLIST.exists():
        try:
            cached = json.loads(WEEKEND_WATCHLIST.read_text(encoding="utf-8"))
            seen.extend(str(appid) for appid in cached.get("appids") or [])
        except json.JSONDecodeError:
            pass
    return seen


def featured_appids(fetcher: Fetcher, country: str, language: str) -> list[str]:
    """Front-page shelves. Free weekends are nearly always paired with a sale,
    so a running one usually shows up under specials or top sellers."""
    query = urllib.parse.urlencode({"cc": country, "l": language})
    try:
        payload = json.loads(fetcher.get(f"{STEAM_FEATURED}?{query}"))
    except (RuntimeError, json.JSONDecodeError):
        return []
    ids: list[str] = []
    for shelf in ("specials", "top_sellers"):
        for item in ((payload.get(shelf) or {}).get("items") or []):
            if item.get("id"):
                ids.append(str(item["id"]))
    return ids


def save_weekend_watchlist(appids: list[str]) -> None:
    WEEKEND_WATCHLIST.parent.mkdir(parents=True, exist_ok=True)
    WEEKEND_WATCHLIST.write_text(
        json.dumps({"appids": sorted(set(appids)), "updatedAt": iso_seconds(now_utc())}, indent=2),
        encoding="utf-8",
    )


def fetch_steam_weekends(
    fetcher: Fetcher,
    existing: list[dict],
    country: str,
    language: str,
    watch_limit: int,
    delay: float,
    ttl_hours: float,
    skip: set[str],
) -> tuple[list[dict], int]:
    """Return (free weekends found, appids probed)."""
    candidates: list[str] = []
    seeds = list(WEEKEND_REGULARS)
    for appid in seeds + weekend_watchlist(existing) + featured_appids(fetcher, country, language):
        if appid not in candidates and appid not in skip:
            candidates.append(appid)
    candidates = candidates[:watch_limit]

    start, end = weekend_window(now_utc())
    fetched_at = iso_seconds(now_utc())
    found: list[dict] = []

    for index, appid in enumerate(candidates, start=1):
        try:
            data = steam_appdetails(fetcher, appid, country, language, ttl_hours)
        except RuntimeError:
            continue
        if not data or data.get("type") != "game" or data.get("is_free"):
            continue
        sub = free_weekend_sub(data)
        if not sub:
            continue

        price = data.get("price_overview") or {}
        genres = [g.get("description") for g in data.get("genres") or [] if g.get("description")]
        found.append(
            {
                "source": "steam",
                "sourceId": appid,
                "title": data.get("name"),
                "developer": (data.get("developers") or [None])[0],
                "publisher": (data.get("publishers") or [None])[0],
                "releaseYear": release_year(data),
                "genres": [g for g in genres if g != "Free To Play"],
                "platforms": ["PC"] if any((data.get("platforms") or {}).values()) else [],
                "freeType": "Free Weekend",
                "price": {
                    "original": money(price.get("initial")) if price.get("initial") is not None else None,
                    "now": 0.0,
                    "currency": price.get("currency"),
                },
                "claimStarts": iso_seconds(start),
                "claimEnds": iso_seconds(end),
                "claimEndsEstimated": True,
                "storeUrl": f"https://store.steampowered.com/app/{appid}",
                "officialUrl": data.get("website") or None,
                "description": clamp(data.get("short_description"), 240),
                "packageId": sub.get("packageid"),
                "confidence": "confirmed (package) / estimated (end time)",
                "fetchedAt": fetched_at,
            }
        )
        if index < len(candidates):
            time.sleep(delay)

    if found:
        save_weekend_watchlist([item["sourceId"] for item in found] + weekend_watchlist(existing))
    return found, len(candidates)


# --------------------------------------------------------------------------- #
# GOG
# --------------------------------------------------------------------------- #
GOG_GIVEAWAY_MARK = "Now on giveaway"


def gog_year(product: dict) -> int | None:
    stamp = str(product.get("releaseDate") or "")
    head = stamp[:4]
    return int(head) if head.isdigit() else None


def gog_item(product: dict, currency: str, fetched_at: str, reportable: bool) -> dict:
    price = product.get("price") or {}
    base = (price.get("baseMoney") or {}).get("amount")
    final = (price.get("finalMoney") or {}).get("amount")
    slug = product.get("slug")
    return {
        "source": "gog",
        "sourceId": str(product.get("id") or slug),
        "title": product.get("title") or "(untitled)",
        "slug": slug,
        "developer": ", ".join(product.get("developers") or []) or None,
        "releaseYear": gog_year(product),
        "genres": [g.get("name") for g in (product.get("genres") or []) if g.get("name")][:4],
        "platforms": ["PC"],
        "freeType": "Free to Keep",
        "price": {
            "original": float(base) if base else 0.0,
            "now": float(final) if final else 0.0,
            "currency": currency,
        },
        "claimStarts": None,
        "claimEnds": None,
        "storeUrl": product.get("storeLink") or (f"https://www.gog.com/en/game/{slug}" if slug else None),
        "officialUrl": None,
        "description": None,
        "confidence": "confirmed",
        # 440 titles are permanently free on GOG. All of them go into the
        # matching set (so "not in any source" stays honest), but only the few
        # with any review activity are worth printing as candidates — otherwise
        # the report becomes a catalogue dump nobody reads.
        "reportable": reportable,
        "fetchedAt": fetched_at,
    }


def fetch_gog(fetcher: Fetcher, country: str, currency: str, limit: int, report: int) -> dict:
    fetched_at = iso_seconds(now_utc())
    products: list[dict] = []
    seen_pages: list[int] = []
    page = 1
    while len(products) < limit and page <= 6:
        query = urllib.parse.urlencode(
            {
                "limit": "48",
                "price": "between:0,0",
                "productType": "in:game,pack",
                "countryCode": country,
                "locale": "en-US",
                "currencyCode": currency,
                "order": "desc:trending",
                "page": str(page),
            }
        )
        raw = fetcher.get(f"{GOG_CATALOG}?{query}")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as error:
            raise RuntimeError(f"GOG catalog returned non-JSON — {error}") from error
        batch = payload.get("products") or []
        if not batch:
            break
        products.extend(batch)
        seen_pages.append(page)
        if page >= int(payload.get("pages") or 1):
            break
        page += 1

    # Deduplicate: the catalog can repeat a product across pages when the
    # trending order shifts mid-crawl.
    unique: dict[str, dict] = {}
    for product in products:
        key = str(product.get("id") or product.get("slug"))
        unique.setdefault(key, product)
    products = list(unique.values())[:limit]

    ranked = sorted(
        (p for p in products if not GOG_NON_GAME.search(str(p.get("title") or ""))),
        key=lambda p: -(p.get("reviewsCount") or 0),
    )
    reportable_ids = {str(p.get("id") or p.get("slug")) for p in ranked[:report]}
    items = [
        gog_item(p, currency, fetched_at, str(p.get("id") or p.get("slug")) in reportable_ids)
        for p in products
    ]

    giveaways: list[dict] = []
    skipped: list[dict] = []
    banner = gog_giveaway_banner(fetcher)
    if banner:
        slug = banner.get("slug")
        mark = banner.get("onGiveaway")
        if mark:
            giveaways.append(
                {
                    "source": "gog",
                    "title": banner.get("title") or slug,
                    "slug": slug,
                    "storeUrl": banner.get("storeUrl"),
                    "price": {"original": banner.get("base"), "now": 0.0, "currency": currency},
                    "claimStarts": None,
                    "claimEnds": None,
                    "confidence": "confirmed",
                    "note": "页面写着 Now on giveaway，但 GOG 不公开截止时间——去商店页看倒计时",
                }
            )
        else:
            skipped.append(
                {
                    "title": banner.get("title") or slug,
                    "reason": f"首页横幅指向它，但商品页没有 giveaway 标记（现价 {banner.get('final')}）",
                }
            )

    return {
        "source": "gog",
        "kind": "catalog",
        "endpoint": GOG_CATALOG,
        "fetchedAt": fetched_at,
        "country": country,
        "currency": currency,
        "pages": seen_pages,
        "counts": {
            "seen": len(items),
            "giveaways": len(giveaways),
            "freeToPlay": len(items),
            "skipped": len(skipped),
            "reportable": len(reportable_ids),
        },
        "items": items,
        "giveaways": giveaways,
        "skipped": skipped,
    }


def gog_giveaway_banner(fetcher: Fetcher) -> dict | None:
    """Find the giveaway GOG is currently advertising on its homepage.

    The banner is server-rendered, but the product page it points at is the only
    place that says whether the offer is actually live — GOG's homepage keeps a
    promo slot around after a giveaway closes. So the banner is a lead, and the
    product page is the evidence.
    """
    try:
        home = fetcher.get(GOG_HOME, accept="text/html,application/xhtml+xml", retries=2)
    except RuntimeError:
        return None
    start = home.find('id="giveaway"')
    if start < 0:
        return None
    # The overlay link sits a few hundred bytes into the block; a bounded window
    # keeps the match from wandering into an unrelated shelf further down.
    block = home[start : start + 6000]
    found = re.search(r"https://www\.gog\.com/[a-z]{2}/game/([a-z0-9_]+)", block)
    if not found:
        return None
    slug = found.group(1)
    store_url = f"https://www.gog.com/en/game/{slug}"
    try:
        page = fetcher.get(store_url, accept="text/html,application/xhtml+xml", retries=2)
    except RuntimeError:
        return {"slug": slug, "storeUrl": store_url, "onGiveaway": None, "title": None}

    title = None
    meta = re.search(r'property="og:title" content="([^"]*)"', page)
    if meta:
        title = re.sub(r"\s*\|\s*GOG\.COM\s*$", "", meta.group(1)).strip()
        title = re.sub(r"\s*\d+% off\s*$", "", title, flags=re.I).strip() or None
    price = re.search(r'"price":\{"finalAmount":"([\d.]+)","baseAmount":"([\d.]+)"', page)
    return {
        "slug": slug,
        "storeUrl": store_url,
        "title": title,
        "onGiveaway": GOG_GIVEAWAY_MARK in page,
        "base": float(price.group(2)) if price else None,
        "final": float(price.group(1)) if price else None,
    }


# --------------------------------------------------------------------------- #
# Announcement feeds (PlayStation Plus, Xbox, Prime Gaming)
# --------------------------------------------------------------------------- #
CDATA = re.compile(r"^\s*<!\[CDATA\[(.*?)\]\]>\s*$", re.S)


def rss_date(value: str) -> datetime | None:
    """RFC-822 timestamp as UTC. None when the feed omits or mangles it."""
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def untag(value: str | None) -> str:
    if not value:
        return ""
    text = value.strip()
    cdata = CDATA.match(text)
    if cdata:
        text = cdata.group(1)
    else:
        text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def split_lineup(text: str) -> list[str]:
    """Turn "A, B, and C and More" into ["A", "B", "C"].

    Split on a comma *followed by whitespace* and on the word "and". A comma
    without a space is part of a number ("Warhammer 40,000"), and splitting on
    "&" would break "Dungeons & Dragons", so neither is touched.
    """
    cleaned = re.sub(r"[,\s]*\band\s+More\b.*$", "", text, flags=re.I)
    cleaned = re.sub(r"^and\s+", "", cleaned.strip(), flags=re.I)
    parts = re.split(r",\s+|\s+and\s+", cleaned)
    games = []
    for part in parts:
        # ", and X" splits on the comma first, which leaves "and X" behind.
        name = re.sub(r"^and\s+", "", part.strip(), flags=re.I)
        name = name.strip(" .\u2019'\"\u201c\u201d")
        if not name or name.lower() in {"more", "and more", "the rest"}:
            continue
        # Medium truncates long post titles, which leaves a half name behind
        # ("Sid Meier’s…"). Half a title is worse than no title.
        if name.endswith(("\u2026", "...")):
            continue
        games.append(name)
    return games


def fetch_blog(fetcher: Fetcher, key: str) -> dict:
    spec = BLOG_FEEDS[key]
    fetched_at = iso_seconds(now_utc())
    raw = fetcher.get(spec["url"], accept="application/rss+xml, application/xml, text/xml")
    entries = re.findall(r"<item>(.*?)</item>", raw, re.S)[:15]
    if not entries:
        raise RuntimeError(f"{key} feed returned no <item> entries")

    pattern = re.compile(spec["pattern"], re.I | re.M)
    posts: list[dict] = []
    for entry in entries:
        title = untag(re.search(r"<title>(.*?)</title>", entry, re.S).group(1) if re.search(r"<title>(.*?)</title>", entry, re.S) else "")
        if not title:
            continue
        match = pattern.search(title)
        if not match:
            continue
        link = untag(re.search(r"<link>(.*?)</link>", entry, re.S).group(1) if re.search(r"<link>(.*?)</link>", entry, re.S) else "")
        published = untag(re.search(r"<pubDate>(.*?)</pubDate>", entry, re.S).group(1) if re.search(r"<pubDate>(.*?)</pubDate>", entry, re.S) else "")
        games = split_lineup(match.group("list"))
        if not games:
            continue
        stamp = rss_date(published)
        posts.append(
            {
                "title": title,
                "link": link,
                "published": published,
                "publishedAt": iso_seconds(stamp) if stamp else None,
                "month": (match.groupdict().get("month") or "").strip() or None,
                "games": games,
            }
        )

    # Newest first: RSS is usually already ordered, but Prime's feed interleaves
    # service posts with lineups and the order is not guaranteed.
    posts.sort(key=lambda post: post.get("publishedAt") or "", reverse=True)
    newest = posts[0].get("publishedAt") if posts else None
    newest_at = parse_iso(newest) if newest else None
    # A feed that keeps returning last year's lineup looks identical to a feed
    # with fresh news unless the age is checked. Prime Gaming moved its updates
    # to the Luna blog and this feed went quiet, which is exactly this case.
    outdated = bool(newest_at) and (now_utc() - newest_at) > timedelta(days=45)

    return {
        "source": key,
        "kind": "announcement",
        "feed": spec["url"],
        "label": spec["label"],
        "note": spec["note"],
        "platforms": spec["platforms"],
        "fetchedAt": fetched_at,
        "counts": {
            "posts": len(entries),
            "matched": len(posts),
            "games": sum(len(post["games"]) for post in posts),
        },
        "newest": newest,
        "outdated": outdated,
        "posts": posts,
    }


# --------------------------------------------------------------------------- #
# diff against data/games.json
# --------------------------------------------------------------------------- #
def load_existing() -> list[dict]:
    if not GAMES_FILE.exists():
        raise SystemExit(f"error: {GAMES_FILE} not found")
    try:
        payload = json.loads(GAMES_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise SystemExit(f"error: data/games.json is not valid JSON — {error}")
    games = payload.get("games")
    if not isinstance(games, list):
        raise SystemExit("error: data/games.json has no 'games' array")
    return games


def build_diff(existing: list[dict], payloads: list[dict]) -> dict:
    by_source: dict[str, list[dict]] = {}
    for payload in payloads:
        by_source[payload["source"]] = payload.get("items") or []

    known: dict[str, dict] = {normalize_title(game.get("title", "")): game for game in existing}
    upstream: dict[str, dict] = {}
    for items in by_source.values():
        for item in items:
            upstream.setdefault(normalize_title(item.get("title", "")), item)

    fresh = [
        item
        for key, item in upstream.items()
        if key not in known and item.get("reportable", True)
    ]
    # Epic first, then anything else: a timed giveaway is worth reading before a
    # permanent freeware listing that will still be there next month.
    fresh.sort(key=lambda item: (item["source"] != "epic", item.get("title") or ""))

    changed = []
    for key, item in upstream.items():
        game = known.get(key)
        if not game:
            continue
        if game.get("freeType") != item.get("freeType"):
            changed.append({"title": game.get("title"), "was": game.get("freeType"), "now": item.get("freeType"), "source": item.get("source")})

    # Any giveaway with a machine-readable deadline about to lapse. Epic is the
    # only source that publishes one today, but the rule should not hardcode
    # that — a source that gains a window later should light up without an edit.
    expiring = []
    horizon = now_utc() + EXPIRING_WINDOW
    for items in by_source.values():
        for item in items:
            if item.get("freeType") != "Free to Keep":
                continue
            ends = parse_iso(item.get("claimEnds"))
            if not ends or ends <= now_utc() or ends > horizon:
                continue
            expiring.append({**item, "endsIn": ends - now_utc(), "tracked": normalize_title(item["title"]) in known})
    expiring.sort(key=lambda item: item["endsIn"])

    # Records we already publish as "Free to Keep" that upstream cannot confirm.
    # Some are permanent freeware (Cave Story), which no endpoint lists, so this
    # is a review queue rather than a delete list.
    unconfirmed = [
        game
        for game in existing
        if game.get("freeType") == "Free to Keep" and normalize_title(game.get("title", "")) not in upstream
    ]

    silent = [game for game in existing if normalize_title(game.get("title", "")) not in upstream]

    return {
        "fresh": fresh,
        "changed": changed,
        "expiring": expiring,
        "unconfirmed": unconfirmed,
        "silent": silent,
        "matched": sum(1 for key in upstream if key in known),
        "bySource": {source: len(items) for source, items in by_source.items()},
    }


# --------------------------------------------------------------------------- #
# report
# --------------------------------------------------------------------------- #
def human_delta(delta: timedelta) -> str:
    total_minutes = max(0, int(delta.total_seconds() // 60))
    days, remainder = divmod(total_minutes, 1440)
    hours, minutes = divmod(remainder, 60)
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def table(headers: list[str], rows: list[list[str]]) -> str:
    if not rows:
        return "_none_\n"
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for row in rows:
        out.append("| " + " | ".join(str(cell).replace("|", "\\|") for cell in row) + " |")
    return "\n".join(out) + "\n"


def render_report(
    diff: dict,
    payloads: dict[str, dict],
    meta: dict,
    announcements: dict[str, dict] | None = None,
) -> str:
    announcements = announcements or {}
    lines: list[str] = []
    lines.append("# Free Game Radar — source review\n")
    lines.append(f"Generated {meta['generatedAt']} · country `{meta['country']}`\n")
    lines.append("This file is a **review queue**, not an import. Edit `data/games.json` by hand, then run `python3 build.py`.\n")

    lines.append("## What came back\n")
    rows = []
    for source, payload in payloads.items():
        counts = payload["counts"]
        rows.append(
            [
                source,
                counts.get("seen") or counts.get("candidates"),
                counts.get("giveaways", "—"),
                counts.get("freeToPlay", counts.get("kept", "—")),
                counts.get("skipped", "—"),
                payload["fetchedAt"] + (" (cached)" if payload.get("stale") else ""),
            ]
        )
    lines.append(table(["source", "seen", "free-to-keep", "free-to-play", "skipped", "fetched"], rows))
    if payloads.get("gog"):
        lines.append(
            f"\nGOG: {payloads['gog']['counts']['seen']} permanently free titles kept for matching, "
            f"{payloads['gog']['counts']['reportable']} of them (most-reviewed) printable as candidates.\n"
        )

    lines.append("\n## Needs a human\n")
    buckets = [
        ["new", len(diff["fresh"]), "write a score + one honest sentence, then add to games.json"],
        ["expiring ≤72h", len(diff["expiring"]), "confirm deadline, or drop the Free to Keep badge"],
        ["free weekend", sum(len(p.get("weekends") or []) for p in payloads.values()), "play-now, not keep — needs a third freeType before import"],
        ["status changed", len(diff["changed"]), "upstream disagrees with games.json — check by hand"],
        ["free to keep, unconfirmed", len(diff["unconfirmed"]), "permanent freeware or dead giveaway — verify"],
        ["not in any source", len(diff["silent"]), "fine for hand-curated entries; check the link still works"],
    ]
    if announcements:
        buckets.append(
            [
                "announcements",
                sum(len(p["posts"]) for p in announcements.values()),
                "publisher blog lineups — read them, they are not importable as-is",
            ]
        )
    lines.append(table(["bucket", "count", "what to do"], buckets))

    lines.append("\n## Live and upcoming giveaways (Epic)\n")
    giveaways = [
        item
        for item in diff.get("epicItems", [])
        if item["freeType"] == "Free to Keep"
        and (parse_iso(item.get("claimEnds")) or now_utc()) > now_utc()
    ]
    rows = []
    for item in sorted(giveaways, key=lambda i: i.get("claimEnds") or ""):
        ends = parse_iso(item.get("claimEnds"))
        rows.append(
            [
                item["title"],
                f"{item['price']['original']:.2f} {item['price']['currency']}",
                ends.strftime("%Y-%m-%d %H:%M UTC") if ends else "?",
                human_delta(ends - now_utc()) if ends else "?",
                "tracked" if normalize_title(item["title"]) in meta["knownTitles"] else "**new**",
            ]
        )
    lines.append(table(["title", "was", "ends", "left", "site"], rows))

    for payload in payloads.values():
        upcoming = payload.get("upcoming") or []
        if upcoming:
            lines.append("\n### Probably next week (low confidence)\n")
            lines.append("Epic shows a pending 0%-off promotion but not the future price. Verify on the store before publishing.\n")
            lines.append(
                table(
                    ["title", "starts", "ends"],
                    [
                        [
                            item["title"],
                            (parse_iso(item.get("claimStarts")) or now_utc()).strftime("%Y-%m-%d"),
                            (parse_iso(item.get("claimEnds")) or now_utc()).strftime("%Y-%m-%d"),
                        ]
                        for item in upcoming
                    ],
                )
            )

    gog_giveaways: list[dict] = []
    for payload in payloads.values():
        if payload.get("source") == "gog":
            gog_giveaways = payload.get("giveaways") or []
    if gog_giveaways:
        lines.append("\n## GOG giveaway\n")
        lines.append(
            "GOG 只在商品页写一句 `Now on giveaway`，截止时间留在客户端状态里，任何接口都不返回。"
            "去商店页读倒计时，再把真实时间填进 `claimEnds`。\n"
        )
        gog_rows = []
        for item in gog_giveaways:
            was = (item.get("price") or {}).get("original")
            gog_rows.append(
                [
                    item.get("title") or item.get("slug"),
                    f"{was:.2f} {(item.get('price') or {}).get('currency', '')}".strip() if was else "?",
                    "not published",
                    item.get("storeUrl") or "",
                ]
            )
        lines.append(table(["title", "was", "deadline", "link"], gog_rows))

    if announcements:
        lines.append("\n## Announcements — read, do not import\n")
        lines.append(
            "These are the publishers' own blog posts, and the lineups in them are real. But no feed publishes the "
            "claim window, and every one of these sits behind a membership — which is why they stay out of the "
            "candidate list above. The site publishes what a reader can go and keep.\n"
        )
        ann_rows = []
        for payload in announcements.values():
            newest = payload.get("newest") or "—"
            if payload.get("outdated"):
                newest += " **(outdated)**"
            elif payload.get("stale"):
                newest += " (cached)"
            ann_rows.append(
                [
                    payload.get("label", payload["source"]),
                    payload["counts"]["matched"],
                    payload["counts"]["games"],
                    newest[:10],
                    payload["feed"],
                ]
            )
        lines.append(table(["feed", "matched posts", "games listed", "newest post", "source"], ann_rows))
        for payload in announcements.values():
            label = payload.get("label", payload["source"])
            if not payload["posts"]:
                # A feed that stops matching is a broken pattern, not an empty
                # month. Say it out loud — silence reads as "no games this month".
                lines.append(
                    f"\n**{label}** — 0 条匹配。这大概率是标题格式变了，不是本月没游戏；先打开 RSS 原文核对标题。\n"
                )
                continue
            lines.append(f"\n### {label}\n")
            if payload.get("outdated"):
                newest_at = parse_iso(payload.get("newest"))
                age = f"{(now_utc() - newest_at).days} 天" if newest_at else "很久"
                lines.append(
                    f"**这个源已经 {age}没有新公告了。** 大概率是换了发布渠道，不是本月没有内容——"
                    "先确认这个 feed 还该不该继续用，别把它当成「这个月没有免费游戏」。\n"
                )
            lines.append(payload.get("note", "") + "\n")
            for post in payload["posts"][:2]:
                month = post.get("month") or "?"
                published = (post.get("published") or "")[:16]
                games = ", ".join(post["games"])
                lines.append(f"- **{month}** · {published} · {games} — [原文]({post['link']})")
            if len(payload["posts"]) > 2:
                lines.append(
                    f"\n_另有 {len(payload['posts']) - 2} 篇更早的公告，完整列表在 `data/raw/{payload['source']}.json`。_"
                )
            lines.append("")

    weekend_rows = []
    probed = 0
    for payload in payloads.values():
        if payload.get("source") != "steam":
            continue
        probed = payload["counts"].get("weekendsProbed") or 0
        for item in payload.get("weekends") or []:
            ends = parse_iso(item.get("claimEnds"))
            was = item.get("price", {}).get("original")
            weekend_rows.append(
                [
                    item.get("title"),
                    f"{was:.2f}" if was else "—",
                    ends.strftime("%a %Y-%m-%d %H:%M UTC") if ends else "?",
                    human_delta(ends - now_utc()) if ends else "?",
                    "estimated",
                ]
            )

    if weekend_rows or probed:
        lines.append("\n## Steam free weekends\n")
        lines.append(
            "Free weekends are not listed by any Steam endpoint — the free package only appears on the "
            "game's own store page — so this is a probe of "
            f"{probed} appid{'s' if probed != 1 else ''} "
            "(watchlist: titles already tracked, previous hits, front-page shelves). "
            "**End times are derived** from Steamworks' documented Thursday 10:00 → Monday 10:00 PT window, "
            "not scraped, so confirm before publishing a countdown.\n"
        )
        if weekend_rows:
            lines.append(table(["title", "was", "ends (est.)", "left", "time source"], weekend_rows))
            lines.append(
                "\nA free weekend is play-now, not keep-forever. It needs a third `freeType` on the site "
                "(the current build.py accepts `Free to Play` and `Free to Keep` only), and the page should "
                "carry the deadline. Decide before importing.\n"
            )
        else:
            lines.append("_No free weekend detected in this probe. That is a normal result, not an error._\n")

    if diff["expiring"]:
        lines.append("\n## Expiring within 72 hours\n")
        lines.append(
            table(
                ["title", "was", "ends in", "already on site"],
                [
                    [
                        item["title"],
                        f"{item['price']['original']:.2f} {item['price']['currency']}",
                        human_delta(item["endsIn"]),
                        "yes" if item["tracked"] else "no",
                    ]
                    for item in diff["expiring"]
                ],
            )
        )

    lines.append("\n## New candidates\n")
    if diff["fresh"]:
        rows = []
        for item in diff["fresh"]:
            rows.append(
                [
                    item["source"],
                    item["title"],
                    item.get("developer") or "—",
                    item.get("releaseYear") or "—",
                    ", ".join(item.get("genres") or []) or "—",
                    f"{item['price']['original']:.2f}" if item["freeType"] == "Free to Keep" else "—",
                    "yes" if item.get("hasInAppPurchases") else "",
                    item.get("storeUrl") or "",
                ]
            )
        lines.append(table(["src", "title", "developer", "year", "genres", "was", "iap", "link"], rows))
        lines.append(
            "\nDo not paste these in as-is. Each needs a `radarScore`, a `tagline` and a "
            "`highlights` list written for a reader, otherwise the page is just a store listing.\n"
        )
    else:
        lines.append("_No new titles — everything upstream is already tracked._\n")

    if diff["changed"]:
        lines.append("\n## Upstream disagrees with games.json\n")
        lines.append(
            table(
                ["title", "games.json", "upstream", "source"],
                [[row["title"], row["was"], row["now"], row["source"]] for row in diff["changed"]],
            )
        )

    if diff["unconfirmed"]:
        lines.append("\n## Published as Free to Keep, upstream cannot confirm\n")
        lines.append("Permanent freeware never appears in these feeds, so absence is not proof of expiry.\n")
        lines.append(
            table(
                ["title", "addedAt", "officialUrl"],
                [[g.get("title"), g.get("addedAt", "?"), g.get("officialUrl") or ""] for g in diff["unconfirmed"]],
            )
        )

    # A concrete template beats a schema description: the reviewer only fills
    # the fields a machine cannot know.
    if diff["fresh"]:
        first = diff["fresh"][0]
        template = {
            "id": re.sub(r"[^a-z0-9]+", "-", (first.get("title") or "new-game").lower()).strip("-")[:60],
            "title": first.get("title"),
            "developer": first.get("developer") or "FILL IN",
            "releaseYear": first.get("releaseYear") or 2026,
            "genres": first.get("genres") or ["FILL IN"],
            "platforms": first.get("platforms") or ["PC"],
            "freeType": first.get("freeType"),
            "radarScore": 0,
            "tagline": "one line, your voice, no marketing speak",
            "description": "two sentences: what it is, and who should bother.",
            "highlights": ["...", "...", "..."],
            "monetization": "FILL IN — how it makes money",
            "modes": ["Single-player"],
            "officialUrl": first.get("officialUrl") or first.get("storeUrl"),
            "colors": ["#1f2937", "#93c5fd"],
            "featured": False,
            "addedAt": meta["generatedAt"][:10],
        }
        lines.append("\n## Import template\n")
        lines.append(
            "Copy this into the `games` array, replace every `FILL IN`, double-check `releaseYear` "
            "and `genres` (upstream metadata is coarse), then run `python3 build.py --check`.\n"
        )
        claim_ends = first.get("claimEnds") if template["freeType"] == "Free to Keep" else None
        if claim_ends:
            # Keep the deadline next to freeType: build.py reads it to render the
            # "Free until …" badge and to warn once the giveaway closes.
            ordered = {}
            for key, value in template.items():
                ordered[key] = value
                if key == "freeType":
                    ordered["claimEnds"] = claim_ends
            template = ordered
            if first.get("claimEndsEstimated"):
                lines.append(
                    f"`claimEnds` here is **derived**, not scraped (`{claim_ends}`) — confirm the real "
                    "end time on the store page before importing, or delete the field.\n"
                )
        lines.append("```json\n" + json.dumps(template, ensure_ascii=False, indent=2) + "\n```\n")

    lines.append("\n## Skipped upstream items\n")
    skipped_rows = []
    for payload in payloads.values():
        for entry in payload.get("skipped") or []:
            skipped_rows.append([payload["source"], entry.get("title") or entry.get("appid"), entry.get("reason")])
    lines.append(table(["src", "item", "reason"], skipped_rows[:40]))
    if len(skipped_rows) > 40:
        lines.append(f"\n_{len(skipped_rows) - 40} more in data/raw/*.json._\n")

    return "\n".join(lines)


def print_summary(
    diff: dict,
    payloads: dict[str, dict],
    announcements: dict[str, dict] | None = None,
) -> None:
    print()
    for source, payload in payloads.items():
        counts = payload["counts"]
        if source == "epic":
            print(
                f"Epic   {counts['giveaways']} free-to-keep · {counts['freeToPlay']} free-to-play · "
                f"{counts['skipped']} skipped (paid/discount) · {counts['upcoming']} maybe-upcoming"
            )
        elif source == "steam":
            weekend_note = f" · {counts['weekends']} on free weekend" if counts.get("weekends") else ""
            if not counts.get("candidates"):
                print(f"Steam  free-library sweep skipped{weekend_note}")
            else:
                print(
                    f"Steam  {counts['kept']} free games kept from {counts['candidates']} checked "
                    f"({counts['skipped']} skipped){weekend_note} · library reports {counts['librarySize']} free titles"
                )
        elif source == "gog":
            print(
                f"GOG    {counts['seen']} 款永久免费（{counts['reportable']} 款列进候选）"
                f" · {counts['giveaways']} 个赠送 · {counts['skipped']} 个横幅排除"
            )
        else:
            print(f"{source:<6} {counts}")

    for payload in (announcements or {}).values():
        label = payload.get("label", payload["source"])
        counts = payload["counts"]
        if counts["matched"]:
            mark = "（内容过期）" if payload.get("outdated") else ""
            print(f"Blog   {label}: {counts['matched']} 篇匹配 · {counts['games']} 款在列{mark}")
        else:
            print(f"Blog   {label}: 0 篇匹配 — 标题格式可能变了")

    print()
    print("需要你审:")
    print(f"  新增候选       {len(diff['fresh'])}")
    if diff["expiring"]:
        soonest = min(diff["expiring"], key=lambda item: item["endsIn"])
        print(f"  72h 内到期     {len(diff['expiring'])}（最近 {soonest['title']} — {human_delta(soonest['endsIn'])} 后）")
    else:
        print("  72h 内到期     0")
    print(f"  状态冲突       {len(diff['changed'])}")
    print(f"  Free to Keep 存疑 {len(diff['unconfirmed'])}")
    print(f"  上游无记录     {len(diff['silent'])}（人工维护条目属正常）")
    if announcements:
        posts = sum(len(p["posts"]) for p in announcements.values())
        print(f"  公告待读       {posts} 篇（不能直接导入，见报告）")


# --------------------------------------------------------------------------- #
# io
# --------------------------------------------------------------------------- #
def write_json(path: Path, payload: dict) -> None:
    """Atomic write, so an interrupted run never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


FACT_SOURCES = ("epic", "steam", "gog")


def select_sources(args) -> tuple[set[str], set[str]]:
    """Explicit flags narrow the run; no flags means everything.

    `--epic --blogs` is a valid combination: one fact source plus the feeds.
    """
    explicit = {name for name in (*FACT_SOURCES, "blogs") if getattr(args, name)}
    if explicit:
        facts = {name for name in explicit if name in FACT_SOURCES}
        blogs = set(BLOG_FEEDS) if "blogs" in explicit else set()
    else:
        facts, blogs = set(FACT_SOURCES), set(BLOG_FEEDS)
    if args.no_gog:
        facts.discard("gog")
    if args.no_blogs:
        blogs = set()
    return facts, blogs


def alert_notes(diff: dict, payloads: dict[str, dict], failures: list[str] | None = None) -> list[str]:
    notes = []
    if failures:
        # A source that quietly fell back to yesterday's snapshot is the one
        # failure you will not notice by reading the report — so it is an alert.
        names = ", ".join(failure.split(":", 1)[0] for failure in failures)
        notes.append(f"{len(failures)} 个源抓取失败（{names}），报告用的是旧快照")
    if diff["fresh"]:
        notes.append(f"{len(diff['fresh'])} 个新候选")
    if diff["expiring"]:
        soonest = min(diff["expiring"], key=lambda item: item["endsIn"])
        notes.append(
            f"{len(diff['expiring'])} 个 72h 内到期（最近 {soonest['title']}，{human_delta(soonest['endsIn'])} 后）"
        )
    if diff["changed"]:
        notes.append(f"{len(diff['changed'])} 条状态与站点不符")
    for payload in payloads.values():
        if payload.get("source") == "gog" and payload.get("giveaways"):
            notes.append(f"GOG 有 {len(payload['giveaways'])} 个赠送待确认")
    return notes


def write_alert(notes: list[str], failures: list[str] | None = None) -> None:
    """Keep data/raw/ALERT.md in sync with today's state.

    Deleting the file when nothing is actionable matters: a stale ALERT.md makes
    yesterday's news look like today's, which is worse than no alert at all.
    """
    path = RAW_DIR / "ALERT.md"
    if not notes:
        if path.exists():
            path.unlink()
        return
    body = "\n".join(f"- {note}" for note in notes)
    failure_block = ""
    if failures:
        failure_block = "\n\n## 失败明细\n\n" + "\n".join(f"- `{failure}`" for failure in failures) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"# 需要处理\n\n{iso_seconds(now_utc())}\n\n{body}\n{failure_block}\n完整审阅队列：`data/raw/report.md`\n",
        encoding="utf-8",
    )


def carry_forward(source: str, payloads: dict[str, dict], quiet: bool = False) -> bool:
    """Reuse the last snapshot, marked stale.

    Two callers, two meanings: after a failed fetch this is a fallback worth
    printing, and for a source the run never asked for it is just bookkeeping —
    saying "keeping previous snapshot" there would imply a failure that did not
    happen, which is exactly the kind of noise that trains you to ignore logs.
    """
    snapshot = RAW_DIR / f"{source}.json"
    if not snapshot.exists():
        return False
    if not quiet:
        print(f"       keeping previous snapshot ({snapshot.name})", file=sys.stderr)
    cached = json.loads(snapshot.read_text(encoding="utf-8"))
    cached["stale"] = True
    payloads[source] = cached
    return True


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Fetch free-game data from Epic, Steam, GOG and three announcement feeds into data/raw/."
    )
    parser.add_argument("--epic", action="store_true", help="fetch Epic only")
    parser.add_argument("--steam", action="store_true", help="fetch Steam only")
    parser.add_argument("--gog", action="store_true", help="fetch GOG only")
    parser.add_argument("--blogs", action="store_true", help="fetch the announcement feeds only")
    parser.add_argument("--no-gog", action="store_true", help="skip GOG")
    parser.add_argument("--no-blogs", action="store_true", help="skip PlayStation / Xbox / Prime announcements")
    parser.add_argument("--gog-limit", type=int, default=144, help="free GOG titles to keep for matching (default 144)")
    parser.add_argument(
        "--gog-report",
        type=int,
        default=12,
        help="how many of those to print as candidates, most-reviewed first (default 12)",
    )
    parser.add_argument("--country", default="US", help="store country code (default US)")
    parser.add_argument("--currency", default="USD", help="currency for GOG prices (default USD)")
    parser.add_argument("--locale", default="en-US", help="Epic locale (default en-US)")
    parser.add_argument("--language", default="english", help="Steam language (default english)")
    parser.add_argument("--steam-limit", type=int, default=30, help="how many free Steam apps to enrich (default 30)")
    parser.add_argument("--steam-delay", type=float, default=1.5, help="seconds between appdetails calls (default 1.5)")
    parser.add_argument(
        "--steam-sort",
        default="_ASC",
        choices=["_ASC", "Reviews_DESC", "Released_DESC"],
        help="_ASC = storefront default order (default); Reviews_DESC = high positive-ratio niche games",
    )
    parser.add_argument("--cache-ttl", type=float, default=12.0, help="hours to reuse cached appdetails (0 disables)")
    parser.add_argument("--no-steam-weekend", action="store_true", help="skip the Steam free-weekend probe")
    parser.add_argument(
        "--weekend-watch",
        type=int,
        default=40,
        help="how many appids to poll for a free weekend (default 40; there is no listing endpoint)",
    )
    parser.add_argument("--timeout", type=float, default=25.0, help="per-request timeout in seconds")
    parser.add_argument("--report-only", action="store_true", help="offline: rebuild the report from data/raw/")
    parser.add_argument(
        "--alert",
        action="store_true",
        help="write data/raw/ALERT.md and print one ALERT line when something needs a human today",
    )
    parser.add_argument("--use-env-proxy", action="store_true", help="honour HTTP_PROXY/HTTPS_PROXY instead of connecting directly")
    parser.add_argument("--quiet", action="store_true", help="only print the summary")
    args = parser.parse_args()

    facts, blogs = select_sources(args)
    existing = load_existing()
    payloads: dict[str, dict] = {}
    announcements: dict[str, dict] = {}
    written: list[str] = []
    failures: list[str] = []

    if args.report_only:
        for source in FACT_SOURCES:
            path = RAW_DIR / f"{source}.json"
            if path.exists():
                payloads[source] = json.loads(path.read_text(encoding="utf-8"))
        for key in blogs:
            path = RAW_DIR / f"{key}.json"
            if path.exists():
                announcements[key] = json.loads(path.read_text(encoding="utf-8"))
        if not payloads and not announcements:
            print("error: no snapshots in data/raw/ — run a real fetch first", file=sys.stderr)
            return 1
    else:
        fetcher = Fetcher(make_opener(args.use_env_proxy), args.timeout, verbose=not args.quiet)

        if "epic" in facts:
            if not args.quiet:
                print(f"Epic   fetching {args.country}/{args.locale} …")
            try:
                payload = fetch_epic(fetcher, args.country, args.locale)
                payloads["epic"] = payload
                write_json(RAW_DIR / "epic.json", payload)
                written.append("epic")
            except RuntimeError as error:
                failures.append(f"epic: {error}")
                carry_forward("epic", payloads)

        if "steam" in facts:
            try:
                if args.steam_limit > 0:
                    if not args.quiet:
                        print(f"Steam  scanning free library, enriching {args.steam_limit} apps …")
                    payload = fetch_steam(
                        fetcher,
                        args.steam_limit,
                        args.country,
                        args.language,
                        args.steam_delay,
                        args.cache_ttl,
                        args.steam_sort,
                    )
                else:
                    # --steam-limit 0 skips the free-library sweep but the
                    # weekend probe is a separate search and still runs.
                    payload = {
                        "source": "steam",
                        "fetchedAt": iso_seconds(now_utc()),
                        "country": args.country,
                        "language": args.language,
                        "counts": {"candidates": 0, "kept": 0, "skipped": 0, "librarySize": 0},
                        "items": [],
                        "skipped": [],
                    }
                if not args.no_steam_weekend and args.weekend_watch > 0:
                    if not args.quiet:
                        print(f"       probing {args.weekend_watch} appids for free weekends …")
                    already_free = {str(item.get("sourceId")) for item in payload.get("items") or []}
                    weekends, probed = fetch_steam_weekends(
                        fetcher,
                        existing,
                        args.country,
                        args.language,
                        args.weekend_watch,
                        args.steam_delay,
                        args.cache_ttl,
                        already_free,
                    )
                    payload["weekends"] = weekends
                    payload["counts"]["weekends"] = len(weekends)
                    payload["counts"]["weekendsProbed"] = probed
                payloads["steam"] = payload
                if args.steam_limit > 0:
                    # Never overwrite the snapshot with the stub payload a
                    # probe-only run builds, or the kept list would be wiped.
                    write_json(RAW_DIR / "steam.json", payload)
                    written.append("steam")
            except RuntimeError as error:
                failures.append(f"steam: {error}")
                carry_forward("steam", payloads)

        if "gog" in facts:
            if not args.quiet:
                print(f"GOG    catalog sweep ({args.country}/{args.currency}), keeping {args.gog_limit} free titles …")
            try:
                payload = fetch_gog(fetcher, args.country, args.currency, args.gog_limit, args.gog_report)
                payloads["gog"] = payload
                write_json(RAW_DIR / "gog.json", payload)
                written.append("gog")
            except RuntimeError as error:
                failures.append(f"gog: {error}")
                carry_forward("gog", payloads)

        for key in sorted(blogs):
            label = BLOG_FEEDS[key]["label"]
            if not args.quiet:
                print(f"Blog   {label} …")
            try:
                payload = fetch_blog(fetcher, key)
                announcements[key] = payload
                write_json(RAW_DIR / f"{key}.json", payload)
                written.append(key)
            except RuntimeError as error:
                failures.append(f"{key}: {error}")
                snapshot = RAW_DIR / f"{key}.json"
                if snapshot.exists():
                    print(f"       keeping previous snapshot ({snapshot.name})", file=sys.stderr)
                    cached = json.loads(snapshot.read_text(encoding="utf-8"))
                    cached["stale"] = True
                    announcements[key] = cached

        # A partial run must not blank out the columns it did not ask for: carry
        # the last snapshot forward and mark it stale so timestamps stay honest.
        for source in FACT_SOURCES:
            if source not in payloads:
                carry_forward(source, payloads, quiet=True)

    if not payloads and not announcements:
        print("error: every source failed, nothing written", file=sys.stderr)
        for failure in failures:
            print(f"  - {failure}", file=sys.stderr)
        return 1

    diff = build_diff(existing, list(payloads.values()))
    if not payloads:
        # A blogs-only run says nothing about the catalogue. Blank these rather
        # than let the report claim all 33 titles are missing from every source.
        diff["silent"] = []
        diff["unconfirmed"] = []
        diff["matched"] = 0
    diff["epicItems"] = payloads.get("epic", {}).get("items") or []
    meta = {
        "generatedAt": iso_seconds(now_utc()),
        "country": args.country,
        "knownTitles": {normalize_title(game.get("title", "")) for game in existing},
    }
    report = render_report(diff, payloads, meta, announcements)
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    (RAW_DIR / "report.md").write_text(report, encoding="utf-8")

    if not args.quiet:
        print(f"\nraw     data/raw/{' + '.join(f'{s}.json' for s in (written or list(payloads)))}")
        print(f"report  data/raw/report.md   ({len(report.splitlines())} lines)")
    print_summary(diff, payloads, announcements)

    if args.alert:
        notes = alert_notes(diff, payloads, failures)
        write_alert(notes, failures)
        if notes:
            print(f"\nALERT  {' · '.join(notes)}")
        else:
            print("\nALERT-CLEAR  今天没有需要处理的事")

    if failures:
        print("\n注意：以下源失败，报告基于上一份快照:")
        for failure in failures:
            print(f"  - {failure}")
        return 0
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
        sys.exit(130)
