#!/usr/bin/env python3
"""Pre-render Free Game Radar pages from data/games.json, in English and Chinese.

Every page is written twice: once at the site root (English, the default) and
once under /zh/ (Chinese). Per language the output is:

    index.html / games.html / about.html / 404.html
    game/<id>.html            one page per game
    genre/<genre-slug>.html   one page per genre with 2+ games
    platform/<slug>.html      one page per platform

URLs never change for the English site, which is the whole point: the Chinese
tree is additive, cross-linked with hreflang, and the two trees are generated
from the same data so they cannot drift.

Usage:
    python3 build.py                          # build both languages, skip sitemap
    SITE_URL=https://example.com python3 build.py
    python3 build.py --site-url https://example.com
    python3 build.py --check                  # validate data only, write nothing
    python3 build.py --lang zh                # one language only

The script is idempotent: re-running rewrites every page and deletes stale files
whose game / genre / platform no longer exists in the data file.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unicodedata
from datetime import date, datetime, timezone
from pathlib import Path

import site_i18n as i18n

ROOT = Path(__file__).resolve().parent
DATA_FILE = ROOT / "data" / "games.json"
ENRICH_FILE = ROOT / "data" / "enrich.json"
AVAIL_FILE = ROOT / "data" / "availability.json"
OUT_DIR = ROOT / "game"
GENRE_DIR = ROOT / "genre"
PLATFORM_DIR = ROOT / "platform"

LANGS = i18n.LANGS
T = i18n.t

# zh display names for genres / platforms / modes, loaded from data/games.json by
# main() before any page is rendered. Module-level on purpose: it is read-only
# after load and threading it through every helper would add noise, not safety.
TAXONOMY: dict = {}

# Genres with fewer titles than this get no landing page: a one-game page is
# thin content, and thin pages are exactly what ad reviewers penalise.
MIN_GAMES = 2

REQUIRED_FIELDS = {
    "id": str,
    "title": str,
    "developer": str,
    "releaseYear": int,
    "genres": list,
    "platforms": list,
    "freeType": str,
    "radarScore": int,
    "tagline": str,
    "description": str,
    "highlights": list,
    "monetization": str,
    "modes": list,
    "officialUrl": str,
    "colors": list,
    "addedAt": str,
}

FREE_TYPES = ("Free to Play", "Free to Keep")
PLATFORM_ORDER = ["PC", "PlayStation", "Xbox", "Switch", "Mobile"]
PLATFORM_SHORT = {"PC": "PC", "PlayStation": "PS", "Xbox": "Xbox", "Switch": "Switch", "Mobile": "Mobile"}
OS_NAMES = {
    "PC": "Windows",
    "PlayStation": "PlayStation",
    "Xbox": "Xbox",
    "Switch": "Nintendo Switch",
    "Mobile": "Android, iOS",
}

# Machine-sourced player data (enrich.py) and hand-checked availability notes,
# both keyed by game id and both read-only here. Missing files are normal: the
# site renders fine with neither, it just shows fewer facts.
ENRICH: dict = {}
AVAILABILITY: dict = {}
ENRICH_STAMP: str = ""

SPRITE = """  <svg class="svg-sprite" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <symbol id="i-search" viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"></circle><path d="m20 20-3.5-3.5"></path></symbol>
    <symbol id="i-arrow" viewBox="0 0 24 24"><path d="M5 12h14"></path><path d="m13 6 6 6-6 6"></path></symbol>
    <symbol id="i-menu" viewBox="0 0 24 24"><path d="M4 7h16M4 12h16M4 17h16"></path></symbol>
    <symbol id="i-close" viewBox="0 0 24 24"><path d="m6 6 12 12M18 6 6 18"></path></symbol>
    <symbol id="i-external" viewBox="0 0 24 24"><path d="M14 4h6v6"></path><path d="M20 4 10 14"></path><path d="M18 13v6a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h6"></path></symbol>
    <symbol id="i-check" viewBox="0 0 24 24"><path d="m4 12 5 5L20 6"></path></symbol>
    <symbol id="i-radar" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"></circle><circle cx="12" cy="12" r="4.5"></circle><path d="M12 12 19 6"></path><circle cx="12" cy="12" r="1" fill="currentColor" stroke="none"></circle></symbol>
    <symbol id="i-spark" viewBox="0 0 24 24"><path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M18 6l-2.5 2.5M8.5 15.5 6 18"></path></symbol>
    <symbol id="i-controller" viewBox="0 0 24 24"><path d="M7 8h10a4 4 0 0 1 3.9 4.9l-.8 4a3 3 0 0 1-5.2 1.3L13.5 17h-3l-1.4 1.2A3 3 0 0 1 3.9 16.9l-.8-4A4 4 0 0 1 7 8Z"></path><path d="M8 11v3M6.5 12.5h3M16 12h.01M18 13.5h.01"></path></symbol>
    <clipPath id="flag-shape"><rect width="30" height="20" rx="2"></rect></clipPath>
    <symbol id="flag-cn" viewBox="0 0 30 20">
      <g clip-path="url(#flag-shape)">
        <rect width="30" height="20" fill="#de2910"></rect>
        <polygon points="0,-1 0.225,-0.309 0.951,-0.309 0.363,0.118 0.588,0.809 0,0.382 -0.588,0.809 -0.363,0.118 -0.951,-0.309 -0.225,-0.309" fill="#ffde00" transform="translate(5 5) scale(3)"></polygon>
        <polygon points="0,-1 0.225,-0.309 0.951,-0.309 0.363,0.118 0.588,0.809 0,0.382 -0.588,0.809 -0.363,0.118 -0.951,-0.309 -0.225,-0.309" fill="#ffde00" transform="translate(10 2) scale(1.1)"></polygon>
        <polygon points="0,-1 0.225,-0.309 0.951,-0.309 0.363,0.118 0.588,0.809 0,0.382 -0.588,0.809 -0.363,0.118 -0.951,-0.309 -0.225,-0.309" fill="#ffde00" transform="translate(12 4) scale(1.1)"></polygon>
        <polygon points="0,-1 0.225,-0.309 0.951,-0.309 0.363,0.118 0.588,0.809 0,0.382 -0.588,0.809 -0.363,0.118 -0.951,-0.309 -0.225,-0.309" fill="#ffde00" transform="translate(12 7) scale(1.1)"></polygon>
        <polygon points="0,-1 0.225,-0.309 0.951,-0.309 0.363,0.118 0.588,0.809 0,0.382 -0.588,0.809 -0.363,0.118 -0.951,-0.309 -0.225,-0.309" fill="#ffde00" transform="translate(10 9) scale(1.1)"></polygon>
      </g>
    </symbol>
    <symbol id="flag-us" viewBox="0 0 30 20">
      <g clip-path="url(#flag-shape)">
        <rect width="30" height="20" fill="#fff"></rect>
        <rect y="0" width="30" height="1.5385" fill="#b22234"></rect>
        <rect y="3.0769" width="30" height="1.5385" fill="#b22234"></rect>
        <rect y="6.1538" width="30" height="1.5385" fill="#b22234"></rect>
        <rect y="9.2308" width="30" height="1.5385" fill="#b22234"></rect>
        <rect y="12.3077" width="30" height="1.5385" fill="#b22234"></rect>
        <rect y="15.3846" width="30" height="1.5385" fill="#b22234"></rect>
        <rect y="18.4615" width="30" height="1.5385" fill="#b22234"></rect>
        <rect width="12" height="10.7692" fill="#3c3b6e"></rect>
        <circle cx="2" cy="1.6" r="0.6" fill="#fff"></circle><circle cx="6" cy="1.6" r="0.6" fill="#fff"></circle><circle cx="10" cy="1.6" r="0.6" fill="#fff"></circle>
        <circle cx="2" cy="4.4" r="0.6" fill="#fff"></circle><circle cx="6" cy="4.4" r="0.6" fill="#fff"></circle><circle cx="10" cy="4.4" r="0.6" fill="#fff"></circle>
        <circle cx="2" cy="7.2" r="0.6" fill="#fff"></circle><circle cx="6" cy="7.2" r="0.6" fill="#fff"></circle><circle cx="10" cy="7.2" r="0.6" fill="#fff"></circle>
        <circle cx="2" cy="9.6" r="0.6" fill="#fff"></circle><circle cx="6" cy="9.6" r="0.6" fill="#fff"></circle><circle cx="10" cy="9.6" r="0.6" fill="#fff"></circle>
      </g>
    </symbol>
  </svg>"""


# --------------------------------------------------------------------------- #
# paths and languages
# --------------------------------------------------------------------------- #

def lang_base(lang: str, depth: int) -> str:
    """Relative prefix back to the site root from a page inside a language tree.

    depth counts folders below the language root: 0 for index.html, 1 for
    game/<id>.html. Chinese pages sit one folder deeper on disk, hence the +1.
    """
    return "../" * (depth + (1 if i18n.LANG_DIR[lang] else 0))


def page_url(path: str) -> str:
    """The URL a built page is actually served at: extension-less.

    Cloudflare Pages answers /about.html with a 308 to /about, and /index.html
    with a 308 to its folder, so a canonical or sitemap entry that keeps the .html
    points at a redirect of itself. Files on disk keep their .html name — that is
    what makes `python3 -m http.server` and file:// work for local preview — but
    every URL handed to a crawler drops it.
    """
    if path == "index.html":
        return ""
    if path.endswith("/index.html"):
        return path[: -len("index.html")]
    return path[: -len(".html")] if path.endswith(".html") else path


def site_path(lang: str, path: str) -> str:
    """Root-relative URL, e.g. '/zh/game/x'. Used for canonical + hreflang."""
    prefix = i18n.LANG_DIR[lang]
    page = page_url(path)
    if not prefix:
        return f"/{page}"
    return f"/{prefix}/{page}" if page else f"/{prefix}/"


def manifest_href(lang: str, base: str) -> str:
    """Path to this language's own webmanifest.

    Each tree ships its own so that installing from /zh/ opens the Chinese home,
    not the English one. Chinese pages carry one extra `../` in `base` to reach
    shared assets, but their manifest lives *inside* zh/ — so that bump is undone
    here rather than threaded through as a second depth argument.
    """
    if not i18n.LANG_DIR[lang]:
        return f"{base}site.webmanifest"
    return f"{(base[3:] if base.startswith('../') else base)}site.webmanifest"


def alt_href(base: str, path: str, target: str) -> str:
    """Relative link from the current page to the same page in `target` language."""
    prefix = i18n.LANG_DIR[target]
    return f"{base}{prefix}/{path}" if prefix else f"{base}{path}"


def lang_switch_html(lang: str, base: str, path: str) -> str:
    """Language toggle: a flag for the *other* tree, same page, never home.

    The visible text is gone on purpose — a flag reads in both trees without
    asking the reader to parse Latin letters or hanzi. The access name stays in
    the real language, so screen readers and hover still say what the link does.
    """
    other = "zh" if lang == "en" else "en"
    flag = "flag-cn" if other == "zh" else "flag-us"
    return (
        f'<a class="lang-switch" href="{esc(alt_href(base, path, other))}" '
        f'hreflang="{i18n.LANG_TAG[other]}" lang="{i18n.LANG_TAG[other]}" '
        f'aria-label="{esc(i18n.LANG_SWITCH_LABEL[lang])}" '
        f'title="{esc(i18n.LANG_SWITCH_LABEL[lang])}">'
        f'<svg class="lang-switch__flag" viewBox="0 0 30 20" aria-hidden="true" focusable="false">'
        f'<use href="#{flag}"></use></svg></a>'
    )


def alternates_html(lang: str, path: str, site_url: str) -> str:
    """hreflang block: both trees plus x-default for every page that exists twice."""
    rows = []
    for target in LANGS:
        href = (site_url + site_path(target, path)) if site_url else site_path(target, path)
        rows.append(f'  <link rel="alternate" hreflang="{i18n.LANG_TAG[target]}" href="{esc(href)}">')
    default = (site_url + site_path("en", path)) if site_url else site_path("en", path)
    rows.append(f'  <link rel="alternate" hreflang="x-default" href="{esc(default)}">')
    return "\n" + "\n".join(rows)


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #

def esc(value) -> str:
    """Escape text for HTML text nodes and quoted attributes."""
    text = "" if value is None else str(value)
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


CJK_CLASS = r"\u3400-\u4dbf\u4e00-\u9fff"
CJK_CHAR = re.compile(f"[{CJK_CLASS}]")


def monogram(title: str, lang: str = "en") -> str:
    """Mark printed on the generated cover. Same rule as assets/app.js.

    Chinese takes the first Han character instead of initials — 「堡垒之夜」→ 堡.
    Without this, "Apex 英雄" would come out as the mixed pair "A英", which reads
    like a typo rather than a logo.
    """
    if lang == "zh":
        han = CJK_CHAR.search(str(title))
        if han:
            return han.group(0)
    cleaned = re.sub(r"[^\w\s]", " ", str(title), flags=re.UNICODE)
    words = [w for w in cleaned.split() if w]
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][0].upper()
    return (words[0][0] + words[1][0]).upper()


def parse_claim_ends(value) -> datetime | None:
    """Parse an optional ISO-8601 giveaway deadline. Returns None when absent or unusable."""
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment


def claim_window(game: dict, now: datetime | None = None) -> tuple[datetime | None, bool]:
    """(deadline, still-running). A deadline in the past means the giveaway is over."""
    ends = parse_claim_ends(game.get("claimEnds"))
    if ends is None:
        return None, False
    return ends, ends > (now or datetime.now(timezone.utc))


def day_label(ends: datetime, lang: str) -> str:
    """'3 Dec' / '12月3日' — the short form used in badges, flags and data attributes."""
    if lang == "zh":
        return f"{ends.month}月{ends.day}日"
    return f"{ends.day} {ends.strftime('%b')}"


def deadline_label(ends: datetime, lang: str, now: datetime | None = None) -> str:
    """Badge text. Absolute on purpose: this is baked into HTML and must not go stale.

    The live countdown is added by assets/app.js from the same data-claim-ends value.
    """
    if ends <= (now or datetime.now(timezone.utc)):
        return T(lang, "detail.giveaway_ended")
    return T(lang, "detail.free_until", day=day_label(ends, lang))


def deadline_absolute(ends: datetime, lang: str) -> str:
    """'3 Dec 2026, 16:00 UTC' / '2026年12月3日 16:00 UTC' — nothing to decode."""
    if lang == "zh":
        return f"{ends.year}年{ends.month}月{ends.day}日 {ends.strftime('%H:%M')} UTC"
    return f"{ends.day} {ends.strftime('%b %Y')}, {ends.strftime('%H:%M')} UTC"


def prose(game: dict, lang: str, field: str):
    """Localized prose field, falling back to the English record when zh is missing.

    Missing Chinese copy is reported by `zh_gaps()` at build time, so the fallback
    is a safety net for new entries, not a way of life.
    """
    if lang != "en":
        localized = ((game.get("i18n") or {}).get(lang) or {}).get(field)
        if localized:
            return localized
    return game[field]


def local(lang: str, kind: str, value: str, taxonomy: dict) -> str:
    """Display name for a genre / platform / mode in the current language."""
    return i18n.taxonomy_label(lang, kind, value, taxonomy)


def zh_name(game: dict) -> str:
    """The optional Chinese title. Absent for games that have no Chinese name we
    are willing to assert (open-source projects, titles with no official 中文名)."""
    return ((game.get("i18n") or {}).get("zh") or {}).get("title") or ""


def display_title(game: dict, lang: str) -> str:
    """The title a page shows.

    English always uses the record's own title; Chinese prefers the localized name
    and falls back to it. The English title stays the canonical key either way:
    it derives the id, the URL, and the entity in JSON-LD.
    """
    if lang == "en":
        return game["title"]
    return zh_name(game) or game["title"]


def title_alt(game: dict, lang: str) -> str:
    """Original English title to print under a localized one — empty when there is
    nothing worth adding, so callers can simply test truthiness."""
    if lang != "zh":
        return ""
    name = zh_name(game)
    return game["title"] if name and name != game["title"] else ""


def alternate_name(game: dict, lang: str) -> str:
    """The other language's name, for schema.org alternateName.

    Both directions: the pairing is the only thing that tells a search engine
    「堡垒之夜」and "Fortnite" are one game rather than two.
    """
    name = zh_name(game)
    if not name or name == game["title"]:
        return ""
    return game["title"] if lang == "zh" else name


def clamp(text: str, limit: int = 158) -> str:
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rsplit(" ", 1)[0] + "…"


def related_games(game: dict, games: list[dict], limit: int = 3) -> list[dict]:
    """Genre match weighs 2, shared platform 1, then radar score — mirrors app.js."""
    scored = []
    for candidate in games:
        if candidate["id"] == game["id"]:
            continue
        affinity = 2 if set(candidate["genres"]) & set(game["genres"]) else 0
        if set(candidate["platforms"]) & set(game["platforms"]):
            affinity += 1
        scored.append((affinity, candidate["radarScore"], candidate["title"], candidate))
    scored.sort(key=lambda row: (-row[0], -row[1], row[2]))
    return [row[3] for row in scored[:limit]]


def load_enrich() -> tuple[dict, str]:
    """Player data written by enrich.py. Absent or broken just means no facts."""
    if not ENRICH_FILE.exists():
        return {}, ""
    try:
        payload = json.loads(ENRICH_FILE.read_text(encoding="utf-8"))
    except ValueError:
        return {}, ""
    games = payload.get("games")
    if not isinstance(games, dict):
        return {}, ""
    return games, str(payload.get("generatedAt") or "")[:10]


def load_availability() -> dict:
    """Hand-checked China-access notes. Kept apart from enrich on purpose: these
    are judgements, not measurements, and they go stale without warning."""
    if not AVAIL_FILE.exists():
        return {}
    try:
        payload = json.loads(AVAIL_FILE.read_text(encoding="utf-8"))
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}


def enrich_of(game: dict) -> dict:
    return ENRICH.get(game["id"]) or {}


CN_VALUES = ("direct", "store", "blocked")
ACCEL_VALUES = ("none", "optional", "needed")


def availability_of(game: dict) -> dict:
    """Validated China notes for one game.

    Values outside the three allowed sets are dropped rather than rendered: the
    table is hand-edited, a typo there should cost one missing row, not a build
    that dies on a KeyError halfway through the Chinese tree.
    """
    rows = AVAILABILITY.get(game["id"]) or {}
    clean: dict = {}
    if rows.get("cn") in CN_VALUES:
        clean["cn"] = rows["cn"]
    if rows.get("accel") in ACCEL_VALUES:
        clean["accel"] = rows["accel"]
    if rows.get("note"):
        clean["note"] = str(rows["note"])
    return clean


def cover_src(game: dict, base: str) -> str | None:
    """Local capsule art for this game, or None when no Steam page exists."""
    art = enrich_of(game).get("cover")
    return f"{base}{art}" if art else None


def compact(number: int, lang: str) -> str:
    """Abbreviate the way each language reads it: 万 for Chinese, K/M for English."""
    if lang == "zh":
        if number >= 100_000_000:
            return f"{number / 100_000_000:.1f} 亿".replace(".0 亿", " 亿")
        if number >= 10_000:
            return f"{number / 10_000:.1f} 万".replace(".0 万", " 万")
        return f"{number:,}"
    if number >= 1_000_000:
        return f"{number / 1_000_000:.1f}M".replace(".0M", "M")
    if number >= 10_000:
        return f"{number / 1_000:.0f}K"
    return f"{number:,}"


CURRENCY_SYMBOL = {"USD": "US$", "CNY": "¥", "EUR": "€", "GBP": "£", "JPY": "¥"}


def money(price: dict) -> str:
    symbol = CURRENCY_SYMBOL.get(price.get("currency") or "USD", "")
    amount = price.get("amount") or 0
    return f"{symbol}{amount:.2f}".rstrip("0").rstrip(".") if symbol else f"{amount:.2f}"


def player_facts(game: dict, lang: str) -> list[tuple[str, str, str]]:
    """(label, value, note) triples for the player-data strip.

    Every entry is optional. A game without a Steam page and without hand notes
    returns nothing and the whole section disappears.
    """
    data = enrich_of(game)
    avail = availability_of(game)
    facts: list[tuple[str, str, str]] = []

    review = data.get("review")
    if review:
        facts.append((
            T(lang, "players.reviews"),
            f"{review['percent']:g}%",
            f"{T(lang, 'verdict.' + review['verdict'])} · "
            f"{T(lang, 'players.reviews_count', count=compact(review['total'], lang))}",
        ))

    if data.get("ccu"):
        facts.append((T(lang, "players.playing"), compact(data["ccu"], lang), T(lang, "players.playing_note")))

    if data.get("avgHours"):
        facts.append((
            T(lang, "players.hours"),
            T(lang, "players.hours_value", hours=data["avgHours"]),
            T(lang, "players.hours_note"),
        ))

    if data.get("simplifiedChinese") is not None:
        facts.append((
            T(lang, "players.chinese"),
            T(lang, "players.yes" if data["simplifiedChinese"] else "players.no"),
            "",
        ))

    proton = data.get("proton") or {}
    if proton.get("tier"):
        facts.append((T(lang, "players.deck"), T(lang, "deck." + proton["tier"]), T(lang, "players.deck_note")))

    price = data.get("listPrice")
    if price and (price.get("amount") or 0) > 0:
        facts.append((T(lang, "players.price"), money(price), T(lang, "players.price_note")))

    if avail.get("cn"):
        # The note is written in Chinese on purpose — it explains a China-only
        # fact, and inventing an English version would be a translation of a
        # judgement rather than a measurement.
        note = (avail.get("note") or "") if lang == "zh" else ""
        facts.append((T(lang, "players.cn"), T(lang, "cn." + avail["cn"]), note))
    if avail.get("accel"):
        facts.append((T(lang, "players.accel"), T(lang, "accel." + avail["accel"]), ""))

    return facts


def player_stats(game: dict, lang: str) -> str:
    facts = player_facts(game, lang)
    if not facts:
        return ""
    cells = "".join(
        f'<div class="stat"><dt>{esc(label)}</dt><dd><span class="stat__value">{esc(value)}</span>'
        + (f'<span class="stat__note">{esc(note)}</span>' if note else "")
        + "</dd></div>"
        for label, value, note in facts
    )
    hand_checked = any(key in availability_of(game) for key in ("cn", "accel"))
    # Games with no indexed Steam page still get a panel from ProtonDB and the
    # hand-checked rows, but claiming "Steam data pulled <date>" over numbers that
    # never touched Steam is the kind of small lie this site is meant to avoid.
    measured = any(
        enrich_of(game).get(key) for key in ("review", "ccu", "avgHours", "proton", "simplifiedChinese")
    )
    stamp_parts = []
    if measured:
        stamp_parts.append(T(lang, "players.stamp", date=ENRICH_STAMP or "—"))
    if hand_checked:
        stamp_parts.append(T(lang, "players.stamp_manual"))
    stamp = " · ".join(stamp_parts)
    return f"""
          <section class="detail-players">
            <div class="section-head">
              <div>
                <p class="eyebrow">{esc(T(lang, 'players.eyebrow'))}</p>
                <h2>{esc(T(lang, 'players.title'))}</h2>
              </div>
              <p class="detail-players__stamp">{esc(stamp)}</p>
            </div>
            <dl class="stat-grid">{cells}</dl>
          </section>"""


def card_deadline(game: dict, lang: str) -> str:
    """Small 'Ends 3 Dec' marker for cards, or '' when the entry has no deadline.

    Kept out of the cover art on purpose: the badge and the score chip already
    occupy both top corners, and a third pill crowds the card at narrow widths.
    """
    ends, live = claim_window(game)
    if ends is None:
        return ""
    stamp = esc(ends.isoformat().replace("+00:00", "Z"))
    label = day_label(ends, lang)
    modifier = "" if live else " ends-flag--over"
    text = T(lang, "card.ends" if live else "card.ended", day=label)
    return (
        f'<span class="ends-flag game-card__ends{modifier}" data-claim-ends="{stamp}" '
        f'data-claim-mode="flag" data-ends-label="{esc(label)}">{esc(text)}</span>'
    )


def card(game: dict, href: str, lang: str, taxonomy: dict, base: str = "../") -> str:
    keep = game["freeType"] == "Free to Keep"
    chips = "".join(f"<span>{esc(PLATFORM_SHORT.get(p, p))}</span>" for p in game["platforms"][:3])
    if len(game["platforms"]) > 3:
        chips += f"<span>+{len(game['platforms']) - 3}</span>"
    badge_class = "game-card__badge game-card__badge--keep" if keep else "game-card__badge"
    badge_text = esc(i18n.free_label(lang, game["freeType"]))
    genres = " · ".join(esc(local(lang, "genres", g, taxonomy)) for g in game["genres"][:2])
    name = display_title(game, lang)
    aria = esc(T(lang, "card.view_details", title=name))
    art = cover_src(game, base)
    if art:
        cover_class = "game-card__cover game-card__cover--art"
        art_html = (
            f'<img class="game-card__art" src="{esc(art)}" alt="" width="616" height="353" '
            f'loading="lazy" decoding="async">'
        )
    else:
        cover_class = "game-card__cover"
        art_html = f'<span class="game-card__monogram" aria-hidden="true">{esc(monogram(name, lang))}</span>'
    return f"""<article class="game-card">
  <a class="game-card__link" href="{esc(href)}" aria-label="{aria}">
    <div class="{cover_class}" style="--c1:{esc(game['colors'][0])};--c2:{esc(game['colors'][1])}">
      {art_html}
      <span class="{badge_class}">{badge_text}</span>
      <span class="game-card__score">{game['radarScore']}<span>/100</span></span>
      <div class="game-card__platforms">{chips}</div>
    </div>
    <div class="game-card__body">
      <div class="game-card__genres">{genres}</div>
      <h3 class="game-card__title">{esc(name)}</h3>
      <p class="game-card__meta"><span class="game-card__meta-text">{esc(game['developer'])} · {game['releaseYear']}</span>{card_deadline(game, lang)}</p>
    </div>
  </a>
</article>"""


def header(lang: str, base: str, path: str, current: str = "", *, search: bool = True) -> str:
    """Site header. `current` marks the active nav item: discover / library / about."""
    def nav_item(href: str, label: str, key: str) -> str:
        mark = ' aria-current="page"' if key and key == current else ""
        return f'<a href="{href}"{mark}>{esc(label)}</a>'

    anchor = ' id="top"' if search else ""
    search_button = (
        f'\n        <button class="icon-btn" type="button" data-search-trigger aria-label="{esc(T(lang, "header.search"))}">'
        f'\n          <svg class="icon" aria-hidden="true"><use href="#i-search"></use></svg>'
        f"\n        </button>"
        if search
        else ""
    )
    return f"""  <header class="site-header"{anchor}>
    <div class="container header-inner">
      <a class="brand" href="{base}index.html" aria-label="{esc(T(lang, 'header.home_aria'))}">
        <svg class="brand__mark" aria-hidden="true"><use href="#i-radar"></use></svg>
        <span class="brand__text">{T(lang, 'brand.mark')}</span>
      </a>

      <nav class="site-nav" id="siteNav" aria-label="{esc(T(lang, 'header.nav_aria'))}">
        {nav_item(f"{base}index.html", T(lang, "nav.discover"), "discover")}
        {nav_item(f"{base}games.html", T(lang, "nav.library"), "library")}
        {nav_item(f"{base}index.html#rankings", T(lang, "nav.rankings"), "")}
        {nav_item(f"{base}about.html", T(lang, "nav.about"), "about")}
      </nav>

      <div class="header-actions">{search_button}
        {lang_switch_html(lang, base, path)}
        <a class="btn btn--primary btn--sm header-cta" href="{base}games.html">{esc(T(lang, 'header.browse'))}</a>
        <button class="menu-btn" type="button" aria-controls="siteNav" aria-expanded="false" aria-label="{esc(T(lang, 'header.menu_open'))}">
          <svg class="icon icon--menu" aria-hidden="true"><use href="#i-menu"></use></svg>
          <svg class="icon icon--close" aria-hidden="true"><use href="#i-close"></use></svg>
        </button>
      </div>
    </div>
  </header>"""


def footer(lang: str, base: str) -> str:
    keep = "Free%20to%20Keep"
    play = "Free%20to%20Play"
    return f"""  <footer class="site-footer">
    <div class="container footer-grid">
      <div class="footer-brand">
        <a class="brand" href="{base}index.html" aria-label="{esc(T(lang, 'header.home_aria'))}">
          <svg class="brand__mark" aria-hidden="true"><use href="#i-radar"></use></svg>
          <span class="brand__text">{T(lang, 'brand.mark')}</span>
        </a>
        <p>{esc(T(lang, 'footer.blurb'))}</p>
      </div>
      <div class="footer-col">
        <h2>{esc(T(lang, 'footer.browse'))}</h2>
        <a href="{base}games.html">{esc(T(lang, 'footer.all_games'))}</a>
        <a href="{base}games.html?free={play}">{esc(T(lang, 'footer.free_play'))}</a>
        <a href="{base}games.html?free={keep}">{esc(T(lang, 'footer.free_keep'))}</a>
        <a href="{base}games.html?sort=popular">{esc(T(lang, 'footer.top_rated'))}</a>
      </div>
      <div class="footer-col">
        <h2>{esc(T(lang, 'footer.platforms'))}</h2>
        <a href="{base}platform/pc.html">PC</a>
        <a href="{base}platform/playstation.html">PlayStation</a>
        <a href="{base}platform/xbox.html">Xbox</a>
        <a href="{base}platform/switch.html">Switch</a>
        <a href="{base}platform/mobile.html">{esc(local(lang, 'platforms', 'Mobile', TAXONOMY))}</a>
      </div>
      <div class="footer-col">
        <h2>{esc(T(lang, 'footer.about'))}</h2>
        <a href="{base}about.html">{esc(T(lang, 'footer.about_what'))}</a>
        <a href="{base}about.html#selection">{esc(T(lang, 'footer.about_selection'))}</a>
        <a href="{base}about.html#data">{T(lang, 'footer.about_data')}</a>
        <a href="{base}about.html#contact">{esc(T(lang, 'footer.about_contact'))}</a>
      </div>
    </div>
    <div class="container footer-bottom">
      <p>{esc(T(lang, 'footer.copy'))}</p>
      <p class="mono">{esc(T(lang, 'footer.tagline'))}</p>
    </div>
  </footer>"""


def footer_mini(lang: str) -> str:
    return f"""  <footer class="site-footer site-footer--mini">
    <div class="container footer-bottom">
      <p>{esc(T(lang, 'footer.copy_short'))}</p>
      <p class="mono">{esc(T(lang, 'footer.tagline'))}</p>
    </div>
  </footer>"""


def detail_article(game: dict, games: list[dict], lang: str, base: str, genre_slugs: dict[str, str], platform_slugs: dict[str, str]) -> str:
    keep = game["freeType"] == "Free to Keep"
    badge_mod = "badge--amber" if keep else "badge--lime"
    type_title = esc(i18n.free_label(lang, game["freeType"], title_case=True))
    tagline = prose(game, lang, "tagline")
    description = prose(game, lang, "description")
    monetization = prose(game, lang, "monetization")
    highlights_src = prose(game, lang, "highlights")
    name = display_title(game, lang)
    alt_name = title_alt(game, lang)

    def platform_badge(platform: str) -> str:
        name = esc(local(lang, "platforms", platform, TAXONOMY))
        slug = platform_slugs.get(platform)
        if slug:
            return f'<a class="badge" href="{base}platform/{slug}.html">{name}</a>'
        return f'<span class="badge">{name}</span>'

    platform_badges = "".join(platform_badge(p) for p in game["platforms"])
    ends, live = claim_window(game)
    meta_rows = [
        (esc(T(lang, "detail.meta_dev")), esc(game["developer"])),
        (esc(T(lang, "detail.meta_released")), str(game["releaseYear"])),
        (esc(T(lang, "detail.meta_access")), type_title),
        (esc(T(lang, "detail.meta_platforms")), " · ".join(esc(PLATFORM_SHORT.get(p, p)) for p in game["platforms"])),
        (esc(T(lang, "detail.meta_modes")), " · ".join(esc(local(lang, "modes", m, TAXONOMY)) for m in game["modes"])),
    ]
    deadline_badge = ""
    type_badge = f'<span class="badge {badge_mod}">{type_title}</span>'
    cta_label = esc(T(lang, "detail.cta_play"))
    if ends is not None:
        stamp = esc(ends.isoformat().replace("+00:00", "Z"))
        day = esc(day_label(ends, lang))
        deadline_badge = (
            f'<span class="badge {"badge--amber" if live else "badge--closed"}" '
            f'data-claim-ends="{stamp}" data-claim-mode="countdown" data-ends-label="{day}">'
            f"{esc(deadline_label(ends, lang))}</span>"
        )
        # Short label on purpose: the meta grid gives <dt> a narrow column and
        # "Offer ends" would wrap onto two lines.
        meta_rows.append(
            (esc(T(lang, "detail.meta_ends" if live else "detail.meta_ended")), esc(deadline_absolute(ends, lang)))
        )
        if live:
            # One amber badge is enough: the deadline already says the game is free.
            # Free to Keep stays visible on the cover badge and in the Access row.
            type_badge = ""
            cta_label = esc(T(lang, "detail.cta_claim"))
        else:
            cta_label = esc(T(lang, "detail.cta_store"))
    meta_html = "".join(f"<div><dt>{label}</dt><dd>{value}</dd></div>" for label, value in meta_rows)
    highlights = "".join(
        f'<li><svg class="icon" aria-hidden="true"><use href="#i-check"></use></svg><span>{esc(h)}</span></li>'
        for h in highlights_src
    )

    def genre_tag(genre: str) -> str:
        name = esc(local(lang, "genres", genre, TAXONOMY))
        slug = genre_slugs.get(genre)
        if slug:
            return f'<a href="{base}genre/{slug}.html">{name}</a>'
        return f"<span>{name}</span>"

    def platform_tag(platform: str) -> str:
        name = esc(local(lang, "platforms", platform, TAXONOMY))
        slug = platform_slugs.get(platform)
        if slug:
            return f'<a href="{base}platform/{slug}.html">{name}</a>'
        return f"<span>{name}</span>"

    genres = "".join(genre_tag(g) for g in game["genres"])
    platforms = "".join(platform_tag(p) for p in game["platforms"])
    related = related_games(game, games)
    related_html = "\n".join(card(item, f"{item['id']}.html", lang, TAXONOMY, base) for item in related)

    primary_genre = game["genres"][0]
    primary_label = local(lang, "genres", primary_genre, TAXONOMY)
    if primary_genre in genre_slugs:
        genre_filter = f"{base}genre/{genre_slugs[primary_genre]}.html"
        genre_filter_label = esc(T(lang, "detail.browse_all", value=primary_label))
    else:
        genre_filter = f"{base}games.html?genre={esc(primary_genre)}"
        genre_filter_label = esc(T(lang, "detail.browse", value=primary_label))

    # The English original, small, under the Chinese name. It is the name the game
    # is known by everywhere else — store pages, videos, Discord — so hiding it
    # would make the page harder to trust, not more Chinese.
    alt_line = f'\n              <p class="detail-title-alt" lang="en">{esc(alt_name)}</p>' if alt_name else ""

    art = cover_src(game, base)
    if art:
        detail_cover_class = "detail-cover detail-cover--art"
        detail_art = (
            f'<img class="detail-cover__art" src="{esc(art)}" alt="" width="616" height="353" '
            f'decoding="async">'
        )
    else:
        detail_cover_class = "detail-cover"
        detail_art = f'<span class="detail-cover__monogram" aria-hidden="true">{esc(monogram(name, lang))}</span>'
    players = player_stats(game, lang)

    return f"""      <div class="container">
        <article class="game-detail">
          <div class="detail-hero">
            <div class="{detail_cover_class}" style="--c1:{esc(game['colors'][0])};--c2:{esc(game['colors'][1])}">
              {detail_art}
              <span class="detail-cover__badge">{type_title}</span>
            </div>

            <div class="detail-body">
              <p class="eyebrow">{esc(local(lang, 'genres', game['genres'][0], TAXONOMY))} <span class="eyebrow__divider">/</span> {esc(T(lang, 'detail.eyebrow_tail'))}</p>
              <h1>{esc(name)}</h1>{alt_line}
              <p class="detail-tagline">{esc(tagline)}</p>
              <div class="detail-badges">{type_badge}{deadline_badge}
                {platform_badges}
                <span class="badge">{game['releaseYear']}</span>
              </div>
              <p class="detail-desc">{esc(description)}</p>
              <div class="detail-actions">
                <a class="btn btn--primary" href="{esc(game['officialUrl'])}" target="_blank" rel="noopener">{cta_label} <svg class="icon" aria-hidden="true"><use href="#i-external"></use></svg></a>
                <a class="btn btn--ghost" href="{base}games.html">{esc(T(lang, 'detail.back'))}</a>
              </div>
            </div>

            <aside class="detail-score" aria-label="{esc(T(lang, 'detail.facts_aria'))}">
              <div class="score-ring" style="--score:{game['radarScore']}"><span>{game['radarScore']}</span></div>
              <p>{esc(T(lang, 'detail.score'))}</p>
              <dl class="detail-meta">{meta_html}</dl>
            </aside>
          </div>

          <div class="detail-grid">
            <section class="detail-section">
              <h2>{esc(T(lang, 'detail.why'))}</h2>
              <ul class="highlight-list">{highlights}</ul>
            </section>

            <aside class="detail-aside">
              <div class="callout">
                <h3>{esc(T(lang, 'detail.money'))}</h3>
                <p>{esc(monetization)}</p>
              </div>
              <div class="tag-block">
                <h3>{esc(T(lang, 'detail.genres'))}</h3>
                <div class="tag-block__items">{genres}</div>
              </div>
              <div class="tag-block">
                <h3>{esc(T(lang, 'detail.platforms'))}</h3>
                <div class="tag-block__items">{platforms}</div>
              </div>
            </aside>
          </div>
{players}

          <section class="detail-related">
            <div class="section-head">
              <div>
                <p class="eyebrow">{esc(T(lang, 'detail.next'))}</p>
                <h2>{esc(T(lang, 'detail.more'))}</h2>
              </div>
              <a class="text-link" href="{genre_filter}">{genre_filter_label} <svg class="icon" aria-hidden="true"><use href="#i-arrow"></use></svg></a>
            </div>
            <div class="game-grid game-grid--related">
{related_html}
            </div>
          </section>
        </article>
      </div>"""


def json_ld(game: dict, lang: str, site_url: str) -> str:
    path = f"game/{game['id']}.html"
    url = (site_url + site_path(lang, path)) if site_url else None
    video_game = {
        "@context": "https://schema.org",
        "@type": "VideoGame",
        "name": display_title(game, lang),
        "description": prose(game, lang, "description"),
        "applicationCategory": "Game",
        "operatingSystem": ", ".join(OS_NAMES.get(p, p) for p in game["platforms"]),
        "genre": [local(lang, "genres", g, TAXONOMY) for g in game["genres"]],
        "inLanguage": i18n.LANG_TAG[lang],
        "author": {"@type": "Organization", "name": game["developer"]},
        "datePublished": str(game["releaseYear"]),
        "isAccessibleForFree": True,
        "offers": {
            "@type": "Offer",
            "price": "0",
            "priceCurrency": "USD",
            "category": game["freeType"],
            "availability": "https://schema.org/InStock",
        },
    }
    if alternate_name(game, lang):
        video_game["alternateName"] = alternate_name(game, lang)
    if url:
        video_game["url"] = url

    blocks = [video_game]

    if url:
        blocks.append({
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": T(lang, "detail.crumb_home"),
                 "item": site_url + site_path(lang, "index.html")},
                {"@type": "ListItem", "position": 2, "name": T(lang, "detail.crumb_library"),
                 "item": site_url + site_path(lang, "games.html")},
                {"@type": "ListItem", "position": 3, "name": display_title(game, lang), "item": url},
            ],
        })

    return "\n".join(
        '  <script type="application/ld+json">' + json.dumps(block, ensure_ascii=False, indent=2) + "</script>"
        for block in blocks
    )


def detail_page(game: dict, games: list[dict], lang: str, site_url: str, genre_slugs: dict[str, str], platform_slugs: dict[str, str]) -> str:
    base = lang_base(lang, 1)
    path = f"game/{game['id']}.html"
    name = display_title(game, lang)
    alt_name = title_alt(game, lang)
    if alt_name:
        title = T(lang, "detail.title_with_alt", title=name, alt=alt_name, brand=T(lang, "brand.plain"))
    else:
        title = f"{name} — {T(lang, 'brand.plain')}"
    description = T(
        lang,
        "detail.meta_desc",
        title=name,
        developer=game["developer"],
        tagline=prose(game, lang, "tagline"),
        free=i18n.free_label(lang, game["freeType"], title_case=True),
        # Chinese runs platform names with 顿号; the English list keeps the plain
        # comma run it has always used, so this must not go through join_list there.
        platforms=(
            join_list(lang, [local(lang, "platforms", p, TAXONOMY) for p in game["platforms"]])
            if lang == "zh"
            else ", ".join(local(lang, "platforms", p, TAXONOMY) for p in game["platforms"])
        ),
    )
    description = clamp(zh_spacing(description) if lang == "zh" else description)
    # Root-relative fallback keeps the canonical tag valid on any host/domain.
    canonical = (site_url + site_path(lang, path)) if site_url else site_path(lang, path)
    canonical_tag = f'\n  <link rel="canonical" href="{esc(canonical)}">'
    og_url = f'\n  <meta property="og:url" content="{esc(canonical)}">' if site_url else ""
    return f"""<!DOCTYPE html>
<html lang="{i18n.LANG_TAG[lang]}">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(title)}</title>
  <meta name="description" content="{esc(description)}">
  <meta name="theme-color" content="#06080b">
  <meta property="og:type" content="article">
  <meta property="og:site_name" content="{esc(T(lang, 'brand.plain'))}">
  <meta property="og:locale" content="{i18n.OG_LOCALE[lang]}">
  <meta property="og:title" content="{esc(T(lang, 'detail.og_title', title=name, free=i18n.free_label(lang, game['freeType'], title_case=True)))}">
  <meta property="og:description" content="{esc(clamp(prose(game, lang, 'tagline') + ' ' + prose(game, lang, 'description'), 200))}">{og_url}
  <meta name="twitter:card" content="summary">
  <link rel="icon" href="{base}assets/favicon.svg" type="image/svg+xml">
  <link rel="manifest" href="{manifest_href(lang, base)}">
  <link rel="stylesheet" href="{base}assets/styles.css">{canonical_tag}{alternates_html(lang, path, site_url)}
{json_ld(game, lang, site_url)}
</head>
<body data-page="detail-static" data-base="{base}" data-game-id="{esc(game['id'])}">
  <a class="skip-link" href="#main">{esc(T(lang, 'common.skip'))}</a>

{SPRITE}

{header(lang, base, path, 'library')}

  <main id="main">
    <div class="container">
      <nav class="breadcrumb" aria-label="Breadcrumb">
        <a href="{base}index.html">{esc(T(lang, 'detail.crumb_home'))}</a>
        <span aria-hidden="true">/</span>
        <a href="{base}games.html">{esc(T(lang, 'detail.crumb_library'))}</a>
        <span aria-hidden="true">/</span>
        <span aria-current="page">{esc(name)}</span>
      </nav>
    </div>

    <section class="detail-shell" id="gameDetail">
{detail_article(game, games, lang, base, genre_slugs, platform_slugs)}
    </section>
  </main>

{footer(lang, base)}

  <script src="{base}assets/app.js" defer></script>
</body>
</html>
"""


# --------------------------------------------------------------------------- #
# genre / platform landing pages
# --------------------------------------------------------------------------- #

def slugify(value: str) -> str:
    ascii_only = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_only.lower()).strip("-")
    return slug or "games"


def sort_by_score(games: list[dict]) -> list[dict]:
    return sorted(games, key=lambda g: (-g["radarScore"], g["title"]))


def join_list(lang: str, items: list[str]) -> str:
    """Comma list with a proper conjunction. Chinese past three items drops the
    conjunction for a plain 顿号 run, and pads the two-item 和 when either side is
    Latin — otherwise "Switch和手机" reads as one word.
    """
    if len(items) <= 1:
        return "".join(items)
    if lang == "zh":
        if len(items) > 2:
            return "、".join(items)
        latin_edge = items[0][-1].isascii() and items[0][-1].isalnum() or items[1][0].isascii() and items[1][0].isalnum()
        return items[0] + (" 和 " if latin_edge else "和") + items[1]
    return ", ".join(items[:-1]) + " and " + items[-1]


def zh_spacing(text: str) -> str:
    """Fix the gap between Chinese and Latin in generated Chinese sentences.

    Names, counts and platform lists are substituted into templates, so the space
    cannot be decided at the call site: 「信号最强的是 堡垒之夜」has a stray gap,
    「是The Finals」has none. One pass at the end gets every case right — pad
    CJK↔Latin boundaries, then collapse gaps that sit between two Han characters.

    Letters only, never digits: 「反恐精英2」and 「守望先锋2」are official names and
    must not turn into 「反恐精英 2」.
    """
    text = re.sub(rf"([{CJK_CLASS}])(?=[A-Za-z])", r"\1 ", text)
    text = re.sub(rf"(?<=[A-Za-z])(?=[{CJK_CLASS}])", " ", text)
    text = re.sub(rf"([{CJK_CLASS}])[ \t]+([{CJK_CLASS}])", r"\1\2", text)
    return text


def access_sentence(lang: str, items: list[dict]) -> str:
    """Describe the free-to-play / free-to-keep split without '1 can be' grammar."""
    keep = [g for g in items if g["freeType"] == "Free to Keep"]
    free = [g for g in items if g["freeType"] == "Free to Play"]
    count = len(items)

    if not keep:
        return T(lang, "coll.access_all_free", count=count)
    if not free:
        # "All 2 can be claimed" reads like a machine wrote it; two-item pages
        # are the only place this branch shows up in practice.
        if count == 2:
            return T(lang, "coll.access_all_keep_both")
        return T(lang, "coll.access_all_keep", count=count)

    keep_phrase = (
        T(lang, "coll.access_keep_one") if len(keep) == 1 else T(lang, "coll.access_keep_many", count=len(keep))
    )
    free_phrase = (
        T(lang, "coll.access_free_one") if len(free) == 1 else T(lang, "coll.access_free_many", count=len(free))
    )
    return T(lang, "coll.access_mixed", keep=keep_phrase, free=free_phrase)


def collection_copy(lang: str, kind: str, value: str, items: list[dict]) -> tuple[str, str]:
    """Return (lede paragraph, meta description). Written from the data, not boilerplate."""
    count = len(items)
    top = max(items, key=lambda g: g["radarScore"])
    platforms = [p for p in PLATFORM_ORDER if any(p in g["platforms"] for g in items)]
    top_titles = join_list(lang, [display_title(g, lang) for g in sort_by_score(items)[:3]])
    access = access_sentence(lang, items)

    if kind == "genre":
        # English copy lowercases the genre mid-sentence ("action rpg games");
        # Chinese has no case, so it uses the localized label as-is.
        label = value.lower() if lang == "en" else local(lang, "genres", value, TAXONOMY)
        lede = T(
            lang,
            "coll.lede_genre",
            count=count,
            value=label,
            access=access,
            platforms=join_list(lang, [local(lang, "platforms", p, TAXONOMY) for p in platforms]),
            top=display_title(top, lang),
            score=top["radarScore"],
        )
        meta = T(lang, "coll.meta_genre", count=count, value=label, top=top_titles)
    else:
        platform_label = local(lang, "platforms", value, TAXONOMY)
        genre_counts: dict[str, int] = {}
        for game in items:
            for genre in game["genres"]:
                genre_counts[genre] = genre_counts.get(genre, 0) + 1
        lead_genre, lead_count = max(genre_counts.items(), key=lambda row: (row[1], row[0]))
        lede = T(
            lang,
            "coll.lede_platform",
            count=count,
            platform=platform_label,
            access=access,
            lead_genre=local(lang, "genres", lead_genre, TAXONOMY),
            lead_count=lead_count,
            top=display_title(top, lang),
            score=top["radarScore"],
        )
        meta = T(lang, "coll.meta_platform", platform=platform_label, count=count, top=top_titles)

    if lang == "zh":
        lede, meta = zh_spacing(lede), zh_spacing(meta)
    return lede, clamp(meta, 158)


def collection_json_ld(lang: str, kind: str, value: str, items: list[dict], site_url: str, canonical: str) -> str:
    label = local(lang, "genres" if kind == "genre" else "platforms", value, TAXONOMY)
    node = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": T(lang, "coll.schema", value=label),
        "description": T(lang, "coll.schema_desc", count=len(items), value=label),
        "inLanguage": i18n.LANG_TAG[lang],
        "isPartOf": {"@type": "WebSite", "name": T(lang, "brand.plain")},
        "mainEntity": {
            "@type": "ItemList",
            "numberOfItems": len(items),
            "itemListElement": [
                {
                    "@type": "ListItem",
                    "position": index + 1,
                    "name": display_title(game, lang),
                    **({"url": site_url + site_path(lang, f"game/{game['id']}.html")} if site_url else {}),
                }
                for index, game in enumerate(sort_by_score(items))
            ],
        },
    }
    blocks = [node]

    if site_url:
        blocks.append({
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": T(lang, "detail.crumb_home"),
                 "item": site_url + site_path(lang, "index.html")},
                {"@type": "ListItem", "position": 2, "name": T(lang, "detail.crumb_library"),
                 "item": site_url + site_path(lang, "games.html")},
                {"@type": "ListItem", "position": 3, "name": T(lang, "coll.schema", value=label), "item": canonical},
            ],
        })

    return "\n".join(
        '  <script type="application/ld+json">' + json.dumps(block, ensure_ascii=False, indent=2) + "</script>"
        for block in blocks
    )


def collection_page(
    lang: str,
    kind: str,
    value: str,
    items: list[dict],
    genre_slugs: dict[str, str],
    platform_slugs: dict[str, str],
    site_url: str,
) -> str:
    base = lang_base(lang, 1)
    slug = genre_slugs[value] if kind == "genre" else platform_slugs[value]
    path = f"{kind}/{slug}.html"
    canonical = (site_url + site_path(lang, path)) if site_url else site_path(lang, path)
    og_url = f'\n  <meta property="og:url" content="{esc(canonical)}">' if site_url else ""
    lede, meta = collection_copy(lang, kind, value, items)
    label = local(lang, "genres" if kind == "genre" else "platforms", value, TAXONOMY)
    heading_value = value.lower() if (lang == "en" and kind == "genre") else label
    heading = T(lang, "coll.h1_genre" if kind == "genre" else "coll.h1_platform", value=heading_value)
    eyebrow_kind = T(lang, "coll.eyebrow_genre" if kind == "genre" else "coll.eyebrow_platform")
    stats_label = T(lang, "coll.stat_genre") if kind == "genre" else T(lang, "coll.stat_platform", value=esc(label))

    cards = "\n".join(card(game, f"../game/{game['id']}.html", lang, TAXONOMY, base) for game in sort_by_score(items))

    other_genres = sorted(name for name in genre_slugs if not (kind == "genre" and name == value))
    genre_links = "".join(
        f'<a class="chip" href="../genre/{genre_slugs[name]}.html">{esc(local(lang, "genres", name, TAXONOMY))}</a>'
        for name in other_genres
    )
    other_platforms = [p for p in PLATFORM_ORDER if p in platform_slugs and not (kind == "platform" and p == value)]
    platform_links = "".join(
        f'<a class="chip" href="../platform/{platform_slugs[name]}.html">{esc(local(lang, "platforms", name, TAXONOMY))}</a>'
        for name in other_platforms
    )

    library_link = (
        f"../games.html?genre={esc(value)}"
        if kind == "genre"
        else f"../games.html?platform={esc(value)}"
    )
    cross_heading = T(lang, "coll.other_genres" if kind == "genre" else "coll.all_genres")
    platform_heading = T(lang, "coll.by_platform" if kind == "genre" else "coll.other_platforms")

    return f"""<!DOCTYPE html>
<html lang="{i18n.LANG_TAG[lang]}">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(T(lang, 'coll.title', value=label))}</title>
  <meta name="description" content="{esc(meta)}">
  <meta name="theme-color" content="#06080b">
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="{esc(T(lang, 'brand.plain'))}">
  <meta property="og:locale" content="{i18n.OG_LOCALE[lang]}">
  <meta property="og:title" content="{esc(T(lang, 'coll.og_title', value=label))}">
  <meta property="og:description" content="{esc(clamp(lede, 200))}">{og_url}
  <meta name="twitter:card" content="summary">
  <link rel="icon" href="{base}assets/favicon.svg" type="image/svg+xml">
  <link rel="manifest" href="{manifest_href(lang, base)}">
  <link rel="stylesheet" href="{base}assets/styles.css">
  <link rel="canonical" href="{esc(canonical)}">{alternates_html(lang, path, site_url)}
{collection_json_ld(lang, kind, value, items, site_url, canonical)}
</head>
<body data-page="collection" data-base="{base}">
  <a class="skip-link" href="#main">{esc(T(lang, 'common.skip'))}</a>

{SPRITE}

{header(lang, base, path, 'library')}

  <main id="main">
    <section class="page-hero">
      <div class="container page-hero__inner">
        <div>
          <p class="eyebrow">{esc(eyebrow_kind)} <span class="eyebrow__divider">/</span> {esc(label)}</p>
          <h1>{esc(heading)}<br><span class="accent">{esc(T(lang, 'coll.h1_tail'))}</span></h1>
          <p class="page-hero__lede">{esc(lede)}</p>
        </div>
        <div class="page-hero__stat">
          <span>{len(items)}</span>
          <p>{stats_label}</p>
        </div>
      </div>
    </section>

    <section class="section section--library">
      <div class="container">
        <div class="section-head">
          <div>
            <p class="eyebrow">{esc(T(lang, 'coll.sorted'))}</p>
            <h2>{esc(T(lang, 'coll.every', value=label))}</h2>
          </div>
          <a class="text-link" href="{library_link}">{esc(T(lang, 'coll.filter_link'))} <svg class="icon" aria-hidden="true"><use href="#i-arrow"></use></svg></a>
        </div>

        <div class="game-grid game-grid--library">
{cards}
        </div>

        <div class="collection-links">
          <div class="tag-block">
            <h2>{esc(cross_heading)}</h2>
            <div class="tag-block__items">{genre_links}</div>
          </div>
          <div class="tag-block">
            <h2>{esc(platform_heading)}</h2>
            <div class="tag-block__items">{platform_links}</div>
          </div>
        </div>
      </div>
    </section>
  </main>

{footer(lang, base)}

  <script src="{base}assets/app.js" defer></script>
</body>
</html>
"""


# --------------------------------------------------------------------------- #
# validation
# --------------------------------------------------------------------------- #

def validate(games: list[dict]) -> list[str]:
    problems: list[str] = []
    seen: set[str] = set()

    for index, game in enumerate(games):
        label = game.get("id") or f"#{index}"
        for field, expected in REQUIRED_FIELDS.items():
            if field not in game:
                problems.append(f"{label}: missing field '{field}'")
            elif not isinstance(game[field], expected) or isinstance(game[field], bool):
                problems.append(f"{label}: '{field}' should be {expected.__name__}")

        if not isinstance(game.get("id"), str):
            continue
        game_id = game["id"]
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", game_id):
            problems.append(f"{label}: id must be lowercase letters, digits and single hyphens")
        if game_id in seen:
            problems.append(f"{label}: duplicate id")
        seen.add(game_id)

        if game.get("freeType") not in FREE_TYPES:
            problems.append(f"{label}: freeType must be one of {FREE_TYPES}")
        if len(game.get("colors") or []) != 2:
            problems.append(f"{label}: colors needs exactly two hex values")
        elif not all(re.fullmatch(r"#[0-9a-fA-F]{3,8}", str(c)) for c in game["colors"]):
            problems.append(f"{label}: colors values must be hex like #1f2937")
        if game.get("genres") and not all(isinstance(g, str) and g.strip() for g in game["genres"]):
            problems.append(f"{label}: genres must be non-empty strings")
        if game.get("platforms"):
            unknown = [p for p in game["platforms"] if p not in PLATFORM_ORDER]
            if unknown:
                problems.append(f"{label}: unknown platform(s) {unknown}; use {PLATFORM_ORDER}")
        if isinstance(game.get("radarScore"), int) and not 0 <= game["radarScore"] <= 100:
            problems.append(f"{label}: radarScore must be between 0 and 100")
        if isinstance(game.get("releaseYear"), int) and not 1950 <= game["releaseYear"] <= 2100:
            problems.append(f"{label}: releaseYear looks wrong")
        try:
            date.fromisoformat(str(game.get("addedAt", "")))
        except ValueError:
            problems.append(f"{label}: addedAt must be YYYY-MM-DD")
        if game.get("claimEnds") is not None and parse_claim_ends(game["claimEnds"]) is None:
            problems.append(f"{label}: claimEnds must be ISO-8601 like 2026-12-03T16:00:00Z")

        block = game.get("i18n")
        if block is not None:
            if not isinstance(block, dict):
                problems.append(f"{label}: i18n must be an object keyed by language")
                continue
            for lang, copy in block.items():
                if lang not in LANGS:
                    problems.append(f"{label}: i18n has unknown language '{lang}'")
                    continue
                if not isinstance(copy, dict):
                    problems.append(f"{label}: i18n.{lang} must be an object")
                    continue
                for field in ("tagline", "description", "monetization"):
                    value = copy.get(field)
                    if value is not None and (not isinstance(value, str) or not value.strip()):
                        problems.append(f"{label}: i18n.{lang}.{field} must be a non-empty string")
                highlights = copy.get("highlights")
                if highlights is not None and (
                    not isinstance(highlights, list)
                    or not all(isinstance(h, str) and h.strip() for h in highlights)
                ):
                    problems.append(f"{label}: i18n.{lang}.highlights must be a list of non-empty strings")

    return problems


def zh_gaps(games: list[dict], taxonomy: dict) -> list[str]:
    """Missing Chinese copy. A gap is a warning, not a failure: the zh page falls
    back to English prose, which is ugly but honest. Reported so it gets fixed."""
    gaps = []
    for game in games:
        zh = ((game.get("i18n") or {}).get("zh") or {})
        missing = [f for f in ("tagline", "description", "highlights", "monetization") if not zh.get(f)]
        if missing:
            gaps.append(f"{game['id']}: missing zh {', '.join(missing)}")

    for kind, values in (
        ("genres", {g for game in games for g in game["genres"]}),
        ("platforms", {p for game in games for p in game["platforms"]}),
        ("modes", {m for game in games for m in game["modes"]}),
    ):
        names = taxonomy.get(kind) or {}
        for value in sorted(values - set(names)):
            gaps.append(f"taxonomy.{kind}: no zh name for '{value}'")
    return gaps


def expired_giveaways(games: list[dict], now: datetime | None = None) -> list[dict]:
    """Entries whose claim window has closed. Kept as a warning: the page is still valid,
    but the 'Free to Keep' badge is now a lie and the human should delist it."""
    now = now or datetime.now(timezone.utc)
    closed = []
    for game in games:
        ends, live = claim_window(game, now)
        if ends is not None and not live:
            closed.append(game)
    return closed


# --------------------------------------------------------------------------- #
# build
# --------------------------------------------------------------------------- #

def sitemap(
    games: list[dict],
    facets: dict[str, dict[str, list[dict]]],
    genre_slugs: dict[str, str],
    platform_slugs: dict[str, str],
    site_url: str,
    updated: str,
) -> str:
    entries = [
        ("index.html", "1.0", "daily"),
        ("games.html", "0.9", "daily"),
        ("about.html", "0.4", "monthly"),
    ]
    entries += [(f"genre/{genre_slugs[name]}.html", "0.7", "weekly") for name in sorted(facets["genres"])]
    entries += [(f"platform/{platform_slugs[name]}.html", "0.7", "weekly") for name in facets["platforms"]]
    entries += [(f"game/{game['id']}.html", "0.8", "weekly") for game in games]

    rows = []
    for path, priority, changefreq in entries:
        # Every page exists in both trees, so each <url> carries the full
        # alternate set — that is how Google picks the right page per language.
        alternates = "".join(
            f'\n    <xhtml:link rel="alternate" hreflang="{i18n.LANG_TAG[target]}"'
            f' href="{site_url}{site_path(target, path)}"/>'
            for target in LANGS
        )
        alternates += (
            f'\n    <xhtml:link rel="alternate" hreflang="x-default"'
            f' href="{site_url}{site_path("en", path)}"/>'
        )
        for lang in LANGS:
            rows.append(
                f"  <url>\n    <loc>{site_url}{site_path(lang, path)}</loc>{alternates}\n"
                f"    <lastmod>{updated}</lastmod>\n"
                f"    <changefreq>{changefreq}</changefreq>\n"
                f"    <priority>{priority}</priority>\n  </url>"
            )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"\n'
        '        xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
        + "\n".join(rows)
        + "\n</urlset>\n"
    )


def facets_block(lang: str, genre_slugs: dict[str, str], platform_slugs: dict[str, str]) -> str:
    """Static genre/platform link block for the home and library shells."""
    genre_links = "".join(
        f'<a class="chip" href="genre/{genre_slugs[name]}.html">{esc(local(lang, "genres", name, TAXONOMY))}</a>'
        for name in sorted(genre_slugs)
    )
    platform_links = "".join(
        f'<a class="chip" href="platform/{platform_slugs[name]}.html">{esc(local(lang, "platforms", name, TAXONOMY))}</a>'
        for name in PLATFORM_ORDER
        if name in platform_slugs
    )
    return (
        '<div class="tag-block">\n'
        f'  <h2>{esc(T(lang, "facets.genre"))}</h2>\n'
        f'  <div class="tag-block__items">{genre_links}</div>\n'
        "</div>\n"
        '<div class="tag-block">\n'
        f'  <h2>{esc(T(lang, "facets.platform"))}</h2>\n'
        f'  <div class="tag-block__items">{platform_links}</div>\n'
        "</div>"
    )


def inject_facets(path: Path, block: str) -> bool:
    """Replace everything between the build:facets markers, keeping source indentation."""
    if not path.exists():
        return False

    html = path.read_text(encoding="utf-8")
    start_marker, end_marker = "<!-- build:facets:start -->", "<!-- build:facets:end -->"
    start, end = html.find(start_marker), html.find(end_marker)
    if start == -1 or end == -1 or end < start:
        return False

    line_start = html.rfind("\n", 0, start) + 1
    indent = html[line_start:start]
    if indent.strip():
        indent = ""

    indented = "\n".join(indent + line if line.strip() else "" for line in block.split("\n"))
    html = html[: start + len(start_marker)] + "\n" + indented + "\n" + indent + html[end:]
    path.write_text(html, encoding="utf-8")
    return True


def build_facets(games: list[dict]) -> dict[str, dict[str, list[dict]]]:
    genres: dict[str, list[dict]] = {}
    for game in games:
        for genre in game["genres"]:
            genres.setdefault(genre, []).append(game)

    genres = {name: items for name, items in sorted(genres.items()) if len(items) >= MIN_GAMES}
    platforms = {}
    for name in PLATFORM_ORDER:
        items = [game for game in games if name in game["platforms"]]
        if items:
            platforms[name] = items

    return {"genres": genres, "platforms": platforms}


def slug_map(names) -> dict[str, str]:
    mapping: dict[str, str] = {}
    by_slug: dict[str, str] = {}
    for name in names:
        slug = slugify(name)
        if slug in by_slug and by_slug[slug] != name:
            raise SystemExit(f"error: '{name}' and '{by_slug[slug]}' both map to slug '{slug}'")
        by_slug[slug] = name
        mapping[name] = slug
    return mapping


def write_pages(directory: Path, pages: dict[str, str], protect: tuple[str, ...] = ()) -> list[str]:
    """Write every page and delete *.html files this run did not produce.

    `protect` names files that live in the same folder but are not build output
    (the legacy game.html at the site root, for one). They are never deleted —
    the English tree shares its folder with hand-maintained files.
    """
    directory.mkdir(parents=True, exist_ok=True)
    for filename, html in pages.items():
        (directory / filename).write_text(html, encoding="utf-8")
    stale = sorted(
        p.name for p in directory.glob("*.html") if p.name not in pages and p.name not in protect
    )
    for name in stale:
        (directory / name).unlink()
    return stale


def indent(text: str, spaces: int) -> str:
    """Re-indent a generated block so it sits inside its parent container."""
    pad = " " * spaces
    return "\n".join(pad + line if line.strip() else line for line in text.splitlines())


def out_root(lang: str) -> Path:
    """Folder a language's tree lives in, e.g. ROOT or ROOT/zh."""
    sub = i18n.LANG_DIR[lang]
    return ROOT / sub if sub else ROOT


def webmanifest(lang: str) -> str:
    """Per-language PWA manifest, written next to that language's pages.

    Everything inside is relative to the file's own folder, which is what makes
    `start_url: "./"` correct in both trees: from /site.webmanifest it means the
    English home, from /zh/site.webmanifest the Chinese one. That also keeps the
    whole site deployable under a sub-path.
    """
    prefix = "../" if i18n.LANG_DIR[lang] else ""
    data = {
        "name": T(lang, "manifest.name"),
        "short_name": T(lang, "manifest.short"),
        "description": T(lang, "manifest.desc"),
        "lang": i18n.LANG_TAG[lang],
        "dir": "ltr",
        "start_url": "./",
        "scope": "./",
        "display": "standalone",
        "background_color": "#06080b",
        "theme_color": "#06080b",
        "icons": [
            {
                "src": f"{prefix}assets/favicon.svg",
                "sizes": "any",
                "type": "image/svg+xml",
                "purpose": "any",
            }
        ],
    }
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


# --------------------------------------------------------------------------- #
# hand-authored pages (home / library / about / 404)
# --------------------------------------------------------------------------- #

def human_date(stamp: str, lang: str) -> str:
    """'Nov 27, 2026' / '2026年11月27日' from the data file's updatedAt."""
    try:
        moment = date.fromisoformat(str(stamp))
    except ValueError:
        return str(stamp)
    if lang == "zh":
        return f"{moment.year}年{moment.month}月{moment.day}日"
    return moment.strftime("%b ") + str(moment.day) + moment.strftime(", %Y")


def head_block(
    lang: str,
    path: str,
    title: str,
    description: str,
    site_url: str,
    *,
    og_type: str = "website",
    og_title: str = "",
    og_description: str = "",
    robots: str = "",
    canonical: bool = True,
) -> str:
    """Shared <head> for the hand-authored shells. Generated pages build their own."""
    base = lang_base(lang, 0)
    cache_url = (site_url + site_path(lang, path)) if site_url else site_path(lang, path)
    tags = [
        '  <meta charset="UTF-8">',
        '  <meta name="viewport" content="width=device-width, initial-scale=1">',
        f"  <title>{esc(title)}</title>",
        f'  <meta name="description" content="{esc(description)}">',
        '  <meta name="theme-color" content="#06080b">',
    ]
    if robots:
        tags.append(f'  <meta name="robots" content="{robots}">')
    tags += [
        f'  <meta property="og:type" content="{og_type}">',
        f'  <meta property="og:site_name" content="{esc(T(lang, "brand.plain"))}">',
        f'  <meta property="og:locale" content="{i18n.OG_LOCALE[lang]}">',
        f'  <meta property="og:title" content="{esc(og_title or title)}">',
        f'  <meta property="og:description" content="{esc(og_description or description)}">',
    ]
    if canonical:
        tags.append(f'  <meta property="og:url" content="{esc(cache_url)}">')
    tags += [
        '  <meta name="twitter:card" content="summary">',
        f'  <link rel="icon" href="{base}assets/favicon.svg" type="image/svg+xml">',
        f'  <link rel="manifest" href="{manifest_href(lang, base)}">',
        f'  <link rel="stylesheet" href="{base}assets/styles.css">',
    ]
    if canonical:
        tags.append(f'  <link rel="canonical" href="{esc(cache_url)}">')
        tags.append(alternates_html(lang, path, site_url).lstrip("\n"))
    return "\n".join(tags)


def page_open(lang: str, path: str, page_id: str, head: str) -> str:
    """<!DOCTYPE> through the header, ready for <main>."""
    base = lang_base(lang, 0)
    return f"""<!DOCTYPE html>
<html lang="{i18n.LANG_TAG[lang]}">
<head>
{head}
</head>
<body data-page="{page_id}" data-base="{lang_base(lang, 0)}">
  <a class="skip-link" href="#main">{esc(T(lang, 'common.skip'))}</a>

{SPRITE}

{header(lang, base, path, {'home': 'discover', 'library': 'library', 'about': 'about'}.get(page_id, ''))}

"""


def page_scripts(lang: str) -> str:
    base = lang_base(lang, 0)
    return f"""
  <script src="{base}assets/app.js" defer></script>
</body>
</html>
"""


def home_page(lang: str, games: list[dict], facets: dict, genre_slugs: dict[str, str],
              platform_slugs: dict[str, str], site_url: str, updated: str) -> str:
    path = "index.html"
    head = head_block(
        lang,
        path,
        T(lang, "home.title"),
        T(lang, "home.desc"),
        site_url,
        og_title=T(lang, "home.title"),
        og_description=T(lang, "home.desc"),
    )
    updated_label = human_date(updated, lang)
    genres = {g for game in games for g in game["genres"]}
    platforms_tracked = {p for game in games for p in game["platforms"]}
    keep_value = "Free to Keep"

    return page_open(lang, path, "home", head) + f"""  <main id="main">
    <section class="hero">
      <div class="container hero__grid">
        <div class="hero__copy">
          <p class="eyebrow"><span class="pulse-dot" aria-hidden="true"></span> {esc(T(lang, 'home.live'))} <span class="eyebrow__divider">/</span> {esc(T(lang, 'home.updated'))} <span id="heroUpdated">{esc(updated_label)}</span></p>
          <h1>{esc(T(lang, 'home.h1a'))}<br><span class="accent">{esc(T(lang, 'home.h1b'))}</span></h1>
          <p class="hero__lede">{esc(T(lang, 'home.lede'))}</p>

          <form class="hero-search" id="heroSearchForm" role="search">
            <svg class="icon hero-search__icon" aria-hidden="true"><use href="#i-search"></use></svg>
            <label class="sr-only" for="heroSearch">{esc(T(lang, 'home.search_sr'))}</label>
            <input id="heroSearch" name="q" type="search" placeholder="{esc(T(lang, 'home.search_ph'))}" autocomplete="off">
            <button class="btn btn--primary" type="submit">{esc(T(lang, 'home.search_btn'))}</button>
          </form>

          <div class="quick-tags" aria-label="{esc(T(lang, 'home.tags_aria'))}">
            <span class="quick-tags__label">{esc(T(lang, 'home.try'))}</span>
            <button type="button" class="quick-tag" data-quick-search="{esc(T(lang, 'home.tag_coop'))}">{esc(T(lang, 'home.tag_coop'))}</button>
            <button type="button" class="quick-tag" data-quick-search="{esc(T(lang, 'home.tag_shooter'))}">{esc(T(lang, 'home.tag_shooter'))}</button>
            <button type="button" class="quick-tag" data-quick-free="{keep_value}">{esc(T(lang, 'home.tag_keep'))}</button>
            <button type="button" class="quick-tag" data-quick-search="{esc(T(lang, 'home.tag_single'))}">{esc(T(lang, 'home.tag_single'))}</button>
          </div>

          <dl class="hero__stats">
            <div><dt>{esc(T(lang, 'home.stat_games'))}</dt><dd id="statGames">{len(games)}</dd></div>
            <div><dt>{esc(T(lang, 'home.stat_genres'))}</dt><dd id="statGenres">{len(genres)}</dd></div>
            <div><dt>{esc(T(lang, 'home.stat_platforms'))}</dt><dd id="statPlatforms">{len(platforms_tracked)}</dd></div>
            <div><dt>{esc(T(lang, 'home.stat_price'))}</dt><dd>{esc(T(lang, 'home.stat_free'))}</dd></div>
          </dl>
        </div>

        <div class="hero__visual" aria-hidden="true">
          <div class="radar">
            <span class="radar__dial">
              <span class="radar__cross radar__cross--v"></span>
              <span class="radar__cross radar__cross--h"></span>
              <span class="radar__ring radar__ring--1"></span>
              <span class="radar__ring radar__ring--2"></span>
              <span class="radar__ring radar__ring--3"></span>
              <span class="radar__ring radar__ring--4"></span>
              <span class="radar__sweep"></span>
              <span class="radar__blip radar__blip--1"></span>
              <span class="radar__blip radar__blip--2"></span>
              <span class="radar__blip radar__blip--3"></span>
              <span class="radar__blip radar__blip--4"></span>
              <span class="radar__blip radar__blip--5"></span>
              <span class="radar__center"></span>
            </span>
            <span class="radar__tag radar__tag--a">{esc(T(lang, 'home.radar_signals', count=len(games)))}</span>
            <span class="radar__tag radar__tag--b">{esc(T(lang, 'home.radar_free'))}</span>
          </div>
          <div class="hero__visual-note">
            <span class="mono">{esc(T(lang, 'home.scan'))}</span>
            <span>{esc(T(lang, 'home.visual_note'))}</span>
          </div>
        </div>
      </div>
    </section>

    <section class="section" id="rankings">
      <div class="container">
        <div class="section-head">
          <div>
            <p class="eyebrow">01 <span class="eyebrow__divider">/</span> {esc(T(lang, 'home.picks_eyebrow'))}</p>
            <h2>{esc(T(lang, 'home.picks_h2'))}</h2>
          </div>
          <a class="text-link" href="games.html?sort=popular">{esc(T(lang, 'home.picks_more'))} <svg class="icon" aria-hidden="true"><use href="#i-arrow"></use></svg></a>
        </div>

        <div class="picks">
          <div class="spotlight" id="spotlight" aria-live="polite"></div>
          <div class="leaderboard">
            <div class="leaderboard__head">
              <span>{esc(T(lang, 'home.top_signals'))}</span>
              <span>{esc(T(lang, 'home.radar_score'))}</span>
            </div>
            <ol class="leaderboard__list" id="leaderboard"></ol>
          </div>
        </div>
      </div>
    </section>

    <section class="section section--browse" id="library">
      <div class="container">
        <div class="section-head">
          <div>
            <p class="eyebrow">02 <span class="eyebrow__divider">/</span> {esc(T(lang, 'home.lib_eyebrow'))}</p>
            <h2>{esc(T(lang, 'home.lib_h2'))}</h2>
          </div>
          <p class="section-note">{esc(T(lang, 'home.lib_note'))}</p>
        </div>

{filter_panel(lang, compact=False)}

        <div class="results-bar">
          <p id="resultCount" aria-live="polite">{esc(T(lang, 'filter.loading'))}</p>
          <button type="button" class="text-btn" id="resetFilters">{esc(T(lang, 'filter.reset'))}</button>
        </div>

        <div class="game-grid" id="gameGrid"></div>

        <div class="empty-state" id="emptyState" hidden>
          <svg class="empty-state__icon" aria-hidden="true"><use href="#i-radar"></use></svg>
          <h3>{esc(T(lang, 'empty.title'))}</h3>
          <p>{esc(T(lang, 'empty.copy'))}</p>
          <button type="button" class="btn btn--ghost" id="emptyReset">{esc(T(lang, 'empty.reset'))}</button>
        </div>

        <div class="load-more-wrap">
          <button type="button" class="btn btn--ghost" id="loadMore">{esc(T(lang, 'library.more'))}</button>
        </div>
      </div>
    </section>

    <section class="section section--manifesto">
      <div class="container manifesto">
        <div class="manifesto__copy">
          <p class="eyebrow">03 <span class="eyebrow__divider">/</span> {esc(T(lang, 'home.manifesto_eyebrow'))}</p>
          <h2>{esc(T(lang, 'home.manifesto_h2'))}</h2>
          <p>{esc(T(lang, 'home.manifesto_p'))}</p>
        </div>
        <div class="manifesto__points">
          <div class="point">
            <span class="point__num">01</span>
            <h3>{esc(T(lang, 'home.point1_h'))}</h3>
            <p>{esc(T(lang, 'home.point1_p'))}</p>
          </div>
          <div class="point">
            <span class="point__num">02</span>
            <h3>{esc(T(lang, 'home.point2_h'))}</h3>
            <p>{esc(T(lang, 'home.point2_p'))}</p>
          </div>
          <div class="point">
            <span class="point__num">03</span>
            <h3>{esc(T(lang, 'home.point3_h'))}</h3>
            <p>{esc(T(lang, 'home.point3_p'))}</p>
          </div>
        </div>
      </div>
    </section>

    <section class="section section--facets">
      <div class="container collection-links">
{indent(facets_block(lang, genre_slugs, platform_slugs), 8)}
      </div>
    </section>
  </main>

{footer(lang, lang_base(lang, 0))}
""" + page_scripts(lang)


def filter_panel(lang: str, *, compact: bool) -> str:
    """The filter panel shared by the home page and the library page."""
    classes = "filter-panel filter-panel--library" if compact else "filter-panel"
    return f"""        <div class="{classes}" id="filterPanel">
          <div class="filter-panel__top">
            <div class="filter-search">
              <svg class="icon" aria-hidden="true"><use href="#i-search"></use></svg>
              <label class="sr-only" for="librarySearch">{esc(T(lang, 'filter.search_sr'))}</label>
              <input id="librarySearch" type="search" placeholder="{esc(T(lang, 'filter.search_ph'))}" autocomplete="off">
            </div>
            <div class="filter-selects">
              <label class="select-wrap">
                <span>{esc(T(lang, 'filter.popularity'))}</span>
                <select id="popularityFilter">
                  <option value="0">{esc(T(lang, 'filter.any_score'))}</option>
                  <option value="90">{esc(T(lang, 'filter.score_90'))}</option>
                  <option value="80">{esc(T(lang, 'filter.score_80'))}</option>
                  <option value="70">{esc(T(lang, 'filter.score_70'))}</option>
                </select>
              </label>
              <label class="select-wrap">
                <span>{esc(T(lang, 'filter.sort'))}</span>
                <select id="sortFilter">
                  <option value="popular">{esc(T(lang, 'filter.sort_popular'))}</option>
                  <option value="newest">{esc(T(lang, 'filter.sort_newest'))}</option>
                  <option value="release">{esc(T(lang, 'filter.sort_release'))}</option>
                  <option value="az">{esc(T(lang, 'filter.sort_az'))}</option>
                </select>
              </label>
            </div>
          </div>

          <div class="filter-row">
            <span class="filter-row__label">{esc(T(lang, 'filter.access'))}</span>
            <div class="segmented" id="freeTypeFilter" role="group" aria-label="{esc(T(lang, 'filter.access_aria'))}">
              <button type="button" class="is-active" data-free-type="all">{esc(T(lang, 'filter.all'))}</button>
              <button type="button" data-free-type="Free to Play">{esc(T(lang, 'filter.free_play'))}</button>
              <button type="button" data-free-type="Free to Keep">{esc(T(lang, 'filter.free_keep'))}</button>
            </div>
          </div>

          <div class="filter-row">
            <span class="filter-row__label">{esc(T(lang, 'filter.genre'))}</span>
            <div class="chip-row" id="genreChips" role="group" aria-label="{esc(T(lang, 'filter.genre_aria'))}"></div>
          </div>

          <div class="filter-row">
            <span class="filter-row__label">{esc(T(lang, 'filter.platform'))}</span>
            <div class="chip-row" id="platformChips" role="group" aria-label="{esc(T(lang, 'filter.platform_aria'))}"></div>
          </div>
        </div>"""


def library_page(lang: str, games: list[dict], facets: dict, genre_slugs: dict[str, str],
                 platform_slugs: dict[str, str], site_url: str, updated: str) -> str:
    path = "games.html"
    head = head_block(
        lang,
        path,
        T(lang, "library.title"),
        T(lang, "library.desc"),
        site_url,
        og_title=T(lang, "library.title"),
        og_description=T(lang, "library.desc"),
    )
    return page_open(lang, path, "library", head) + f"""  <main id="main">
    <section class="page-hero">
      <div class="container page-hero__inner">
        <div>
          <p class="eyebrow">{esc(T(lang, 'library.eyebrow'))} <span class="eyebrow__divider">/</span> {esc(T(lang, 'home.updated'))} <span id="libraryUpdated">{esc(human_date(updated, lang))}</span></p>
          <h1>{esc(T(lang, 'library.h1a'))}<br><span class="accent">{esc(T(lang, 'library.h1b'))}</span></h1>
          <p class="page-hero__lede">{esc(T(lang, 'library.lede'))}</p>
        </div>
        <div class="page-hero__stat">
          <span id="libraryTotal">{len(games)}</span>
          <p>{esc(T(lang, 'library.stat'))}</p>
        </div>
      </div>
    </section>

    <section class="section section--library">
      <div class="container">
{filter_panel(lang, compact=True)}

        <div class="results-bar">
          <p id="resultCount" aria-live="polite">{esc(T(lang, 'filter.loading'))}</p>
          <button type="button" class="text-btn" id="resetFilters">{esc(T(lang, 'filter.reset'))}</button>
        </div>

        <div class="game-grid game-grid--library" id="gameGrid"></div>

        <div class="empty-state" id="emptyState" hidden>
          <svg class="empty-state__icon" aria-hidden="true"><use href="#i-radar"></use></svg>
          <h3>{esc(T(lang, 'empty.title'))}</h3>
          <p>{esc(T(lang, 'empty.copy'))}</p>
          <button type="button" class="btn btn--ghost" id="emptyReset">{esc(T(lang, 'empty.reset'))}</button>
        </div>

        <div class="load-more-wrap">
          <button type="button" class="btn btn--ghost" id="loadMore">{esc(T(lang, 'library.more'))}</button>
        </div>

        <div class="collection-links">
{indent(facets_block(lang, genre_slugs, platform_slugs), 10)}
        </div>
      </div>
    </section>
  </main>

{footer(lang, lang_base(lang, 0))}
""" + page_scripts(lang)


def about_page(lang: str, site_url: str) -> str:
    path = "about.html"
    head = head_block(
        lang,
        path,
        T(lang, "about.title"),
        T(lang, "about.desc"),
        site_url,
        og_title=T(lang, "about.title"),
        og_description=T(lang, "about.desc"),
    )
    base = lang_base(lang, 0)
    checks = "\n            ".join(
        f'<li><svg class="icon" aria-hidden="true"><use href="#i-check"></use></svg> {esc(T(lang, f"about.check{i}"))}</li>'
        for i in range(1, 5)
    )
    # Optional note under the address. Empty in both trees on launch; keep the
    # slot for a real reader-facing note, never for build-time boilerplate.
    contact_note = i18n.STRINGS[lang].get("about.block4_note", "")
    contact_note_html = (
        f'<p class="muted">{esc(contact_note)}</p>' if contact_note else ""
    )
    return page_open(lang, path, "about", head) + f"""  <main id="main">
    <section class="page-hero page-hero--about">
      <div class="container">
        <p class="eyebrow">{esc(T(lang, 'about.eyebrow'))} <span class="eyebrow__divider">/</span> {esc(T(lang, 'about.eyebrow_tail'))}</p>
        <h1>{esc(T(lang, 'about.h1a'))}<br><span class="accent">{esc(T(lang, 'about.h1b'))}</span></h1>
        <p class="page-hero__lede">{esc(T(lang, 'about.lede'))}</p>
      </div>
    </section>

    <section class="section section--about">
      <div class="container about-grid">
        <article class="about-block">
          <h2>{esc(T(lang, 'about.block1_h'))}</h2>
          <p>{T(lang, 'about.block1_p1_html')}</p>
          <p>{esc(T(lang, 'about.block1_p2'))}</p>
        </article>

        <article class="about-block" id="selection">
          <h2>{esc(T(lang, 'about.block2_h'))}</h2>
          <p>{esc(T(lang, 'about.block2_intro'))}</p>
          <ul class="check-list">
            {checks}
          </ul>
          <p>{esc(T(lang, 'about.block2_p3'))}</p>
        </article>

        <article class="about-block" id="data">
          <h2>{T(lang, 'about.block3_h')}</h2>
          <p>{T(lang, 'about.block3_p1_html')}</p>
          <p>{T(lang, 'about.block3_p2_html')}</p>
          <p>{esc(T(lang, 'about.block3_p3'))}</p>
        </article>

        <article class="about-block" id="contact">
          <h2>{esc(T(lang, 'about.block4_h'))}</h2>
          <p>{T(lang, 'about.block4_p1_html')}</p>
          {contact_note_html}
        </article>
      </div>
    </section>

    <section class="section section--cta">
      <div class="container cta-band">
        <div>
          <p class="eyebrow">{esc(T(lang, 'about.cta_eyebrow'))}</p>
          <h2>{esc(T(lang, 'about.cta_h'))}</h2>
        </div>
        <a class="btn btn--primary" href="{base}games.html">{esc(T(lang, 'about.cta_btn'))} <svg class="icon" aria-hidden="true"><use href="#i-arrow"></use></svg></a>
      </div>
    </section>
  </main>

{footer(lang, base)}
""" + page_scripts(lang)


def notfound_page(lang: str, site_url: str) -> str:
    path = "404.html"
    head = head_block(
        lang,
        path,
        T(lang, "nf.title"),
        T(lang, "nf.desc"),
        site_url,
        og_title=T(lang, "nf.title"),
        og_description=T(lang, "nf.desc"),
        robots="noindex",
        canonical=False,
    )
    base = lang_base(lang, 0)
    return f"""<!DOCTYPE html>
<html lang="{i18n.LANG_TAG[lang]}">
<head>
{head}
</head>
<body data-page="404">
  <a class="skip-link" href="#main">{esc(T(lang, 'common.skip'))}</a>

{SPRITE}

{header(lang, base, path, '', search=False)}

  <main id="main" class="lost-main">
    <div class="container lost">
      <div class="lost__radar" aria-hidden="true">
        <span class="radar__ring radar__ring--1"></span>
        <span class="radar__ring radar__ring--2"></span>
        <span class="radar__ring radar__ring--3"></span>
        <span class="radar__sweep"></span>
        <span class="radar__center"></span>
      </div>
      <p class="eyebrow">{esc(T(lang, 'nf.eyebrow'))}</p>
      <h1>{esc(T(lang, 'nf.h1'))}</h1>
      <p class="lost__copy">{esc(T(lang, 'nf.copy'))}</p>
      <div class="lost__actions">
        <a class="btn btn--primary" href="{base}games.html">{esc(T(lang, 'nf.library'))} <svg class="icon" aria-hidden="true"><use href="#i-arrow"></use></svg></a>
        <a class="btn btn--ghost" href="{base}index.html">{esc(T(lang, 'nf.home'))}</a>
      </div>
    </div>
  </main>

{footer_mini(lang)}
""" + page_scripts(lang)


def main() -> int:
    parser = argparse.ArgumentParser(description="Pre-render Free Game Radar pages in English and Chinese.")
    parser.add_argument("--site-url", default=os.environ.get("SITE_URL", ""), help="Production origin, e.g. https://freegameradar.com")
    parser.add_argument("--check", action="store_true", help="Validate data only; write nothing")
    parser.add_argument("--quiet", action="store_true", help="Only print the summary line")
    parser.add_argument("--lang", choices=("all", "en", "zh"), default="all", help="Which language tree to build")
    args = parser.parse_args()

    if not DATA_FILE.exists():
        print(f"error: {DATA_FILE} not found", file=sys.stderr)
        return 1

    try:
        data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        print(f"error: data/games.json is not valid JSON — {error}", file=sys.stderr)
        return 1

    games = data.get("games")
    if not isinstance(games, list) or not games:
        print("error: data/games.json needs a non-empty 'games' array", file=sys.stderr)
        return 1

    global TAXONOMY, ENRICH, AVAILABILITY, ENRICH_STAMP
    TAXONOMY = data.get("taxonomy") or {}
    ENRICH, ENRICH_STAMP = load_enrich()
    AVAILABILITY = load_availability()

    problems = validate(games)
    if problems:
        print(f"error: {len(problems)} problem(s) in data/games.json", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1

    gaps = zh_gaps(games, TAXONOMY)
    for gap in gaps:
        print(f"warning: {gap} — the Chinese page falls back to English", file=sys.stderr)

    closed = expired_giveaways(games)
    for game in closed:
        ends, _ = claim_window(game)
        print(
            f"warning: {game['id']} giveaway closed on {deadline_absolute(ends, 'en')} — "
            "drop the entry or change its freeType",
            file=sys.stderr,
        )

    facets = build_facets(games)
    genre_slugs = slug_map(facets["genres"])
    platform_slugs = slug_map(facets["platforms"])
    updated = str(data.get("updatedAt") or date.today().isoformat())
    coverage = f"{len(games) - len({g.split(':')[0] for g in gaps if ':' in g and 'taxonomy' not in g})}/{len(games)}"
    # Titles are translated for the games that have a Chinese name worth asserting;
    # the rest legitimately keep the original, so this is reported, never required.
    named = f"{sum(1 for g in games if zh_name(g))}/{len(games)}"

    if args.check:
        # Coverage of the two optional data files: art and player numbers come
        # from enrich.py, China notes from a hand-written table. Neither is
        # required to build, so this is reported rather than enforced.
        art = sum(1 for g in games if (src := cover_src(g, "")) and (ROOT / src).exists())
        player_rows = sum(1 for g in games if player_facts(g, "en"))
        notes = sum(1 for g in games if availability_of(g))
        print(
            f"ok: {len(games)} games, {len(genre_slugs)} genre pages, {len(platform_slugs)} platform pages "
            f"× {len(LANGS)} languages — data file is valid; zh copy {coverage}, zh names {named}"
        )
        print(f"    player data: {art} covers, {player_rows} with facts, {notes} with China notes")
        return 0

    site_url = args.site_url.rstrip("/")
    if site_url and not re.match(r"^https?://", site_url):
        print("error: --site-url must start with http:// or https://", file=sys.stderr)
        return 1

    langs = LANGS if args.lang == "all" else (args.lang,)
    counts: dict[str, int] = {}
    stale: list[str] = []

    for lang in langs:
        root = out_root(lang)
        detail_pages = {
            f"{game['id']}.html": detail_page(game, games, lang, site_url, genre_slugs, platform_slugs)
            for game in games
        }
        stale += [f"{lang}/game/{n}" for n in write_pages(root / "game", detail_pages)]

        genre_pages = {
            f"{genre_slugs[name]}.html": collection_page(lang, "genre", name, items, genre_slugs, platform_slugs, site_url)
            for name, items in facets["genres"].items()
        }
        stale += [f"{lang}/genre/{n}" for n in write_pages(root / "genre", genre_pages)]

        platform_pages = {
            f"{platform_slugs[name]}.html": collection_page(lang, "platform", name, items, genre_slugs, platform_slugs, site_url)
            for name, items in facets["platforms"].items()
        }
        stale += [f"{lang}/platform/{n}" for n in write_pages(root / "platform", platform_pages)]

        shells = {
            "index.html": home_page(lang, games, facets, genre_slugs, platform_slugs, site_url, updated),
            "games.html": library_page(lang, games, facets, genre_slugs, platform_slugs, site_url, updated),
            "about.html": about_page(lang, site_url),
            "404.html": notfound_page(lang, site_url),
        }
        # The English tree shares its folder with hand-maintained files: the
        # legacy ?id= detail page must survive every build.
        protect = ("game.html",) if lang == "en" else ()
        stale += [f"{lang}/{n}" for n in write_pages(root, shells, protect=protect)]

        # The manifest sits with the pages, not with the shared assets: it names
        # the language and owns start_url, so a single shared file cannot serve
        # both trees.
        (root / "site.webmanifest").write_text(webmanifest(lang), encoding="utf-8")

        counts[lang] = len(detail_pages) + len(genre_pages) + len(platform_pages) + len(shells)

    sitemap_note = "sitemap skipped (no --site-url)"
    if site_url:
        (ROOT / "sitemap.xml").write_text(
            sitemap(games, facets, genre_slugs, platform_slugs, site_url, updated), encoding="utf-8"
        )
        (ROOT / "robots.txt").write_text(
            "User-agent: *\nAllow: /\n\nSitemap: " + site_url + "/sitemap.xml\n",
            encoding="utf-8",
        )
        sitemap_note = "sitemap.xml + robots.txt updated"

    total = sum(counts.values())
    if not args.quiet:
        for lang in langs:
            print(f"built {counts[lang]} pages -> {i18n.LANG_DIR[lang] or '.'}/")
        if stale:
            print("removed stale: " + ", ".join(stale))
        print(f"{sitemap_note}; data updatedAt={updated}; zh copy {coverage}, zh names {named}")
    else:
        print(f"built {total} pages ({len(langs)} language{'s' if len(langs) > 1 else ''}); {sitemap_note}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
