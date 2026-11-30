# Free Game Radar / 免费游戏雷达

A zero-dependency, **bilingual** static discovery site for free games. English lives at the site root, Chinese under `/zh/`; both are generated from one JSON file by one Python script. Built to be dropped on Cloudflare Pages (or any static host) and extended by editing `data/games.json`.

## Run locally

```bash
cd free-game-radar
python3 -m http.server 4173
```

Open `http://localhost:4173` for English, `http://localhost:4173/zh/` for Chinese. The home and library pages fetch `data/games.json`, so opening `index.html` directly from disk will not work in most browsers.

## Structure

```
free-game-radar/
├── index.html          # Home (EN): hero, spotlight, leaderboard, filters, grid
├── games.html          # Full library with shareable filter URLs
├── game.html           # Legacy ?id= renderer (noindex fallback, keep as is)
├── about.html          # Editorial policy, data notes, contact
├── 404.html
├── zh/                 # The same five shells + game/ genre/ platform/, in Chinese
├── build.py            # Generates both language trees + sitemap.xml
├── site_i18n.py        # Every user-visible string, both languages — the only place to edit copy
├── fetch_sources.py    # Fetches five upstreams into data/raw/ and prints a review report
├── enrich.py           # Fetches player numbers + cover art into data/enrich.json
├── data/raw/           # Snapshots + report.md + ALERT.md (regenerable, not published)
├── scripts/
│   └── daily-fetch.sh  # Runs the fetch unattended, logs it, fires a notification
├── launchd/
│   └── *.plist         # Daily 09:15 schedule for macOS (copy to ~/Library/LaunchAgents)
├── logs/               # One log per day, last 30 kept (gitignored)
├── game/<id>.html      # Generated: one static page per game
├── genre/<slug>.html   # Generated: one page per genre with 2+ games
├── platform/<slug>.html# Generated: one page per platform
├── data/games.json     # The only place hand-written game records live
├── data/enrich.json    # Generated: player numbers + cover paths (never hand edit)
├── data/steam_appids.json   # Hand-checked title -> Steam app id map
├── data/cover_sources.json  # Hand-pinned art for games with no usable Steam capsule
├── data/availability.json   # Hand-checked China access / accelerator notes
├── assets/
│   ├── styles.css      # Design tokens + responsive layout + CJK typography
│   ├── app.js          # Search, filters, sorting, detail rendering (bilingual)
│   ├── covers/         # Generated: key art, one file per game (jpg / png / webp)
│   └── favicon.svg
├── _headers            # Cloudflare Pages cache/security headers
├── site.webmanifest    # Generated: PWA manifest for the English tree
├── zh/site.webmanifest # Generated: PWA manifest for the Chinese tree
├── sitemap.xml         # Generated when SITE_URL is provided
└── robots.txt
```

## How the two languages fit together

- **English keeps the URLs.** `/`, `/games`, `/game/hades` are the same tree as before, so nothing already indexed moves.
- **Chinese is a mirror at `/zh/`** — `/zh/`, `/zh/games`, `/zh/game/hades`. Both trees are generated from the same records, so a game can never exist in one language and not the other.
- **Files end in `.html`; the URLs a crawler sees do not.** Cloudflare Pages answers `/about.html` with a 308 to `/about` — a platform default, not a setting — so a canonical or sitemap entry that keeps the extension points at a redirect of itself. `page_url()` drops the suffix (and collapses `index.html` to its folder) for canonical, hreflang, `og:url`, JSON-LD and the sitemap; the `href`s in the markup keep it, which is what makes `python3 -m http.server` and `file://` work for local preview. The cost is one 308 per internal click, cached by the browser after the first; every crawler-facing URL answers 200 directly.
- **Every page declares both**, in the markup, not in JavaScript:

  ```html
  <html lang="zh-Hans">
  <link rel="canonical" href="/zh/game/bread-and-fred">
  <link rel="alternate" hreflang="en" href="/game/bread-and-fred">
  <link rel="alternate" hreflang="zh-Hans" href="/zh/game/bread-and-fred">
  <link rel="alternate" hreflang="x-default" href="/game/bread-and-fred">
  ```

  `x-default` points at English, because that is the tree with the stable, oldest URLs. `<html lang>` and `og:locale` follow suit, and `VideoGame`/`CollectionPage` JSON-LD carries `inLanguage`.
- **The flag pill in the header links to the same page in the other tree**, not to the other home page, so switching language mid-article keeps the reader where they were. It shows the flag of the *destination* (CN on the English tree, US on the Chinese one), drawn as inline SVG in `build.py`'s sprite rather than an emoji — Windows renders flag emoji as `CN` / `US` letters. No language word appears anywhere in the switcher; `aria-label` and `title` carry "Switch to Chinese / English" for screen readers and hover.
- **`sitemap.xml` is one bilingual file** with `xhtml:link` alternates, 110 URLs (55 per language — `404` is excluded). Each entry lists its `en` / `zh-Hans` / `x-default` siblings, which is what tells Google the two are translations rather than duplicates.
- **Each tree ships its own `site.webmanifest`** (root and `zh/`). It carries the app name, `lang` and `start_url`, so one shared file would send an installed Chinese app to the English home. Every path inside is relative to the file's own folder — `start_url: "./"` means `/` from the root manifest and `/zh/` from the other — and each page links its own with `<link rel="manifest" href="{its own folder}/site.webmanifest">`.
- **Relative paths stay relative.** Pages declare their depth on `<body data-base="../../">`, and `app.js` fetches `${data-base}data/games.json`. That is why the whole site works from a subdirectory and from `file://`, and why `/zh/` needs no changes in `_headers` — it reuses `../assets/`.

## Add a game

Append an object to `games` in `data/games.json`:

```json
{
  "id": "my-game",
  "title": "My Game",
  "developer": "Studio Name",
  "releaseYear": 2026,
  "genres": ["Shooter"],
  "platforms": ["PC"],
  "freeType": "Free to Play",
  "claimEnds": "2026-12-03T16:00:00Z",
  "radarScore": 75,
  "tagline": "One line that sells the loop.",
  "description": "Two or three sentences. Keep it editorial, not copied from the store page.",
  "highlights": ["One reason to play", "Another reason", "A third reason"],
  "monetization": "Cosmetics only",
  "modes": ["Online PvP"],
  "officialUrl": "https://example.com/",
  "colors": ["#1f2937", "#0ea5e9"],
  "featured": false,
  "addedAt": "2026-11-27",
  "i18n": {
    "zh": {
      "title": "我的游戏",
      "tagline": "一句话说清这游戏好在哪。",
      "description": "两三句话，编辑口吻，不要照抄商店页。",
      "highlights": ["一个值得玩的理由", "另一个理由", "第三个理由"],
      "monetization": "只有外观付费"
    }
  }
}
```

Rules that keep the UI consistent:

- `id` is unique and URL-safe (lowercase letters, digits, single hyphens); it becomes `game/<id>.html` **and** `zh/game/<id>.html`.
- `freeType` is either `Free to Play` or `Free to Keep`.
- `claimEnds` is optional and only for a running giveaway: ISO-8601 UTC, e.g. `2026-12-03T16:00:00Z`. It shows up four ways — an `Ends 3 Dec` / `12月3日截止` flag on every card, leaderboard row and the homepage spotlight hero (`ends-flag`), a `Free until 3 Dec` badge plus an `Ends` row on the detail page, and a live countdown in the browser. Once the date passes the flag and badge flip to `Ended` / `Giveaway ended` and the build prints a warning telling you to delist the entry — remove the game, or switch it to `Free to Play` if it stays free forever. The static HTML only ever contains the absolute date; relative time is computed client-side, so a stale build cannot claim "5 days left" a week later.
- `platforms` use `PC`, `PlayStation`, `Xbox`, `Switch`, `Mobile` so the filter chips stay in order.
- `genres` are free-form, but reuse existing labels to avoid near-duplicate chips, and add each new one to `taxonomy` (below) or the Chinese page will show it in English.
- `colors` drive the generated cover art when no real art is available; `data/cover_sources.json` is the place to add a real one.
- `radarScore` is an editorial 0–100 popularity signal, not a live player count.
- `featured: true` enters the home-page spotlight pool; the newest featured game wins.

After adding a record, run `python3 enrich.py --probe` to get its Steam id, pin it in `data/steam_appids.json`, and — if the `cover 404` line complains — pin an image in `data/cover_sources.json`. A new game with neither shows the gradient cover and the China-only rows.

### Translating a record

Two additions in the JSON, nothing in the code:

1. **`taxonomy`** (root level) maps the English data values to Chinese display names. Genres, platforms and modes each have their own map:

   ```json
   "taxonomy": {
     "genres":    {"Action RPG": "动作角色扮演", "Shooter": "射击"},
     "platforms": {"PC": "PC", "Mobile": "手机"},
     "modes":     {"Online PvP": "在线对战"}
   }
   ```

   The data value stays English — it is the key every filter, slug and `filter?genre=` URL is built from — and only the label changes. This is why you never edit `genres: ["Shooter"]` to Chinese.

2. **`i18n.zh`** on the record holds the five human-written fields: `title`, `tagline`, `description`, `highlights`, `monetization`. Anything missing falls back to the English field rather than rendering blank, so a half-translated record still publishes — but `python3 build.py --check` reports the gap, and `zh copy 33/33` in the summary line is the number that should match the game count.

**About `title`.** It is the *display* name only. The English title stays the record's canonical name: it derives the `id`, the URL, the slug and the `VideoGame` entity. A Chinese page shows the Chinese name wherever the game is named — card, leaderboard row, spotlight, detail `h1`, breadcrumb, `<title>`, `og:title`, JSON-LD — and prints the English original in small mono type directly under the `h1`, marked `lang="en"`:

```html
<h1>堡垒之夜</h1>
<p class="detail-title-alt" lang="en">FORTNITE</p>
<title>堡垒之夜（Fortnite）— 免费游戏雷达</title>
```

JSON-LD carries both, so a search engine can pair 「堡垒之夜」with "Fortnite" instead of treating them as two games: `"name": "堡垒之夜"` + `"alternateName": "Fortnite"` on the Chinese page, and the reverse on the English one. The cover monogram uses the first Han character (堡), because the initials rule would turn "Apex 英雄" into the mixed pair "A英".

**In body copy the name is quoted.** When a `description` names the game inside a sentence it uses 书名号 — `《反恐精英2》用 Source 2 重做了这套老公式` — because without it `反恐精英2用` collides into one run-on token, and the 《》 also separates the title's own numeral from a following version number. Most records never name the game in prose at all: the `h1` is directly above the paragraph, so repeating it would be padding.

**When there is no Chinese name, leave it out.** 28 of the 33 current records have one — the official mainland or widely used Chinese title. The other five (`THE FINALS`, `0 A.D.`, `OpenTTD`, `Astro's Playroom`, `Bread & Fred`) have no Chinese name worth asserting, so they render exactly as in English, with no `alternateName` and no second line. A made-up transliteration is worse than an English name: the reader cannot match it against the store page, and it invents a name the publisher never used. `zh names 28/33` in the summary line tracks the coverage; it is reported, never required.

Developer names and `officialUrl` are still not translated — a studio name is a company, not a title.

## Editing the interface copy

Every user-visible string — nav, buttons, empty states, facet headings, the footer, the manifesto — lives in `site_i18n.py` as one `STRINGS[lang][key]` table. Both trees render from it, so the two languages cannot drift structurally.

```python
STRINGS["zh"]["home.h1b"]          # "只是不要钱。"
STRINGS["en"]["detail.free_until"] # "Free until {day}"
STRINGS["zh"]["detail.free_until"] # "{day}前免费"  — same placeholder, different word order
```

- Lookup goes through `t(lang, key, **fields)`, which **raises `KeyError` on a missing key**. A missing string is a build error, never a silently blank label.
- Keys ending in `_html` deliberately carry inline markup (`<em>`, `<strong>`) and are inserted unescaped; everything else is escaped at the call site.
- Placeholders are named (`{count}`, `{day}`, `{value}`), so word order can differ per language.

`assets/app.js` keeps a much smaller table (`I18N.en` / `I18N.zh`) for strings assembled **at runtime** — result counts, the countdown, error states, `12月3日`-style dates. It picks the language from `document.documentElement.lang`, and localized genre/platform names from the same `taxonomy` block, which is why Chinese search queries match Chinese labels.

### Chinese typography

`styles.css` ends with a `html[lang="zh-Hans"]` block, because the Latin design language does not survive translation:

- a CJK font stack, `line-height: 1.72` on the body and `1.85` on prose;
- the tight negative `letter-spacing` used on `h1`–`h3` and the brand reset to `0` (it crams Chinese glyphs together);
- the `0.04em` tracking on eyebrows, filter labels and the ends flag reduced — Chinese characters already fill their em box;
- `white-space: nowrap` on a highlighted phrase such as **免费拥有**, which otherwise breaks across two lines and reads as two separate words;
- `.detail-title-alt` — the English original under a Chinese `h1` — set in 12 px mono, uppercase and faint, so it reads as a store label rather than a second heading.

Sentence-level spacing is handled in `build.py`, not in the templates. `zh_spacing()` pads CJK↔Latin boundaries and collapses gaps between two Han characters, because the same sentence receives both kinds of value:

```
信号最强的是 堡垒之夜   →  信号最强的是堡垒之夜     (stray gap, collapsed)
信号最强的是The Finals →  信号最强的是 The Finals   (needs a gap, added)
PC上有 29 款游戏        →  PC 上有 29 款游戏        (Latin→Han boundary)
反恐精英2               →  反恐精英2                 (digits are never spaced)
```

It runs on the generated collection lede/meta and the detail meta description — the strings that interpolate names, counts and platform lists. Digits are deliberately excluded: 「反恐精英2」and 「守望先锋2」are the official names and must not become 「反恐精英 2」. `join_list()` cooperates by dropping the 和 past three items (a plain 顿号 run reads better) and padding it when either side is Latin, so "Switch 和 手机" does not collapse into one word.

The Chinese meta description says 支持 rather than 平台 — `免费游玩，支持手机` — because eleven records ship on exactly one platform, and `平台手机` reads as a compound noun rather than a phrase.

If you add UI, check it in both trees at 390 px. Chinese labels are usually *shorter* than English ones, but the fixed-width `EN` pill plus the brand plus the menu button is the tight case, and it does fit on one line at 390 px today.

## Where the data comes from

`data/games.json` is written by hand. `fetch_sources.py` is a **review tool, not an importer**: it pulls upstream facts, writes snapshots to `data/raw/`, and prints what changed. It never touches `games.json`, so machine output can't overwrite editorial copy.

```bash
python3 fetch_sources.py                                # all five sources, 2-3 minutes
python3 fetch_sources.py --epic                         # one source, about a second
python3 fetch_sources.py --steam --steam-limit 60       # deeper Steam sweep
python3 fetch_sources.py --gog --gog-limit 240          # more GOG freeware in the matching set
python3 fetch_sources.py --blogs                        # only the three announcement feeds
python3 fetch_sources.py --no-blogs --no-gog            # Epic + Steam, the original two
python3 fetch_sources.py --report-only                  # offline: rebuild report from data/raw/
python3 fetch_sources.py --country CN --locale zh-CN    # China storefront
python3 fetch_sources.py --alert                        # one ALERT line + ALERT.md when a human is needed
```

Two kinds of source, and the distinction is the whole point:

| Kind | Sources | What it can honestly assert |
|---|---|---|
| **fact** | `epic`, `steam`, `gog` | a price, a window or a licence state that is true right now |
| **announcement** | `psplus`, `xbox`, `prime` | an official blog post naming this month's lineup — authoritative for *what*, silent on *when*, and always behind a membership |

Announcements never reach the candidate list. They get their own report section, because they cannot be imported as-is and because one fake "free" entry costs more trust than ten missing ones.

| Source | Endpoint | What it gives | Catches |
|---|---|---|---|
| Epic | `store-site-backend-static.ak.epicgames.com/freeGamesPromotions` | current giveaway, original price, claim window, next week's hint | undocumented frontend endpoint; shape has changed before, so the last good snapshot is kept on failure |
| Steam | `store.steampowered.com/search/results` → `/api/appdetails` | free-to-play library with developer, genres, release year, IAP flag | one appid per request (`appids=1,2` returns 400), roughly 200 requests per 5 minutes |
| Steam free weekends | same `appdetails`, watching for a subscription with `is_free_license: true` | play-for-free-this-weekend promotions | **no listing endpoint exists** — Steamworks says the free package only appears on the game's own store page, so this is a probe of ~40 appids |
| GOG freeware | `catalog.gog.com/v1/catalog?price=between:0,0` | 440 permanently free titles with developer, release year and genres | GOG files demos, soundtracks and artbooks under `productType: game`; they stay in the matching set but are never printed as candidates |
| GOG giveaway | homepage `id="giveaway"` block → the product page it links to | whether the advertised giveaway is actually live | the banner outlives the giveaway, so the product page's `Now on giveaway` is the evidence. No end date is exposed anywhere — it lives in client-side Angular state |
| PS Plus | `blog.playstation.com/tag/playstation-plus/feed/` | this month's lineup, straight out of the post title | the storefront APIs are closed: the chihiro container returns 403 to every header combination tried |
| Xbox | `news.xbox.com/en-us/feed/` | `Free Play Days – A and B` posts | Games with Gold is gone — `/live/gold` 301s and `/games/games-with-gold` is 404 |
| Prime Gaming | `primegaming.blog/feed/` | `Prime Gaming <Month> Content Update: A, B` posts | the feed went quiet after Oct 2025 (content moved to the Luna blog), which is why the report flags it instead of presenting last year's lineup as this month's |

Rules baked into the script, because getting them wrong is how a "free games" site loses trust:

- **A giveaway is "was X, now 0" with an active window.** "Now 0, was 0" is a free-to-play game, not a giveaway. "Was 19.99, now 3.99" is a discount and gets skipped. Epic tags *every* item in the programme with the `freegames` category, so that flag is useless — price is the only reliable signal.
- **Upcoming giveaways are a hint, never a fact.** Epic publishes a pending 0%-off promotion but not the future price. Those land in a separate "low confidence" list.
- **Steam appdetails is called one appid at a time**, with a 12-hour on-disk cache and a 1.5s gap, so repeated runs stay polite.
- **Expired giveaways are filtered out** of the "live" table even when the snapshot is old.
- **A blog lineup is not a record.** It says what is coming, not until when, and a PS Plus game needs the subscription. Reading it as a `data/games.json` row is how a site ends up claiming something nobody can claim.
- **A source that stops updating is an alert, not an empty month.** If the newest matching post is older than 45 days the report says so out loud. A dead feed and a quiet month look identical in a table, and only one of them is good news.
- **GOG's homepage banner is a lead, not evidence.** It points at a product; the product page's `Now on giveaway` decides. When the banner points at something that is merely on sale, the item lands in `skipped` with the current price as the reason.
- **A free weekend is "paid game, free package".** `is_free` stays `false` and a subscription with `is_free_license: true` appears; a permanently free game sets `is_free: true` instead. The end time is *derived* from Steamworks' documented Thursday 10:00 → Monday 10:00 PT window and marked `claimEndsEstimated`, because no endpoint publishes it.

### What no machine can fill in

`radarScore`, `tagline`, `highlights` and `monetization` are judgement calls — and so is `i18n.zh`, which has to be *written*, not machine-translated. A store listing pasted verbatim is exactly the "replicated content" that AdSense rejects, so the report ends with an import template containing `FILL IN` markers — the fields a scraper can't invent.

### Reading the report

`data/raw/report.md` splits findings into six buckets: **new** (not in `games.json`), **expiring ≤72h**, **free weekend**, **status changed** (upstream disagrees), **free to keep, unconfirmed** (published as a giveaway but absent upstream — permanent freeware like Cave Story legitimately never appears there), **not in any source** (normal for hand-curated entries), plus **announcements** for the blog lineups.

Below the tables: `## GOG giveaway`, and `## Announcements — read, do not import`, which prints the newest two posts per feed with the game names and a link. If a feed's pattern stopped matching, the section says "0 条匹配" instead of staying empty — silence and a broken regex look the same otherwise.

### Known gaps

- **The three storefronts are closed, not ignored.** PlayStation's chihiro container returns 403 to every header combination tried; `gaming.amazon.com` redirects to an empty Luna SPA that needs a login and JS; Games with Gold no longer exists. What is covered instead is each publisher's blog, which announces the lineup before the store does.
- **Nintendo is not covered at all.** No comparable announcement feed, and its trials are region-gated (JP/HK).
- **Console entries would need a third `freeType`.** A PS Plus game is not free — it needs a subscription — so today nothing from those feeds should be imported as `Free to Play`, and the report says so.
- Free weekends can only be found by probing appids we already care about (titles in `games.json`, previous hits, front-page shelves). A weekend for a game none of those cover will be missed.
- **Steam's storefront is unreachable from this network at times** (`SSL: UNEXPECTED_EOF_WHILE_READING` on `store.steampowered.com`, while `api.steampowered.com` answers fine). The run falls back to the previous snapshot, marks the row `(cached)`, and puts the failure in the alert — a silent fallback is how a stale snapshot becomes "news".
- `python3 fetch_sources.py` connects **directly** and ignores `HTTP_PROXY` by default; pass `--use-env-proxy` if you actually need the system proxy.

## Player data and cover art

`enrich.py` adds what a store page leaves out: how a game was actually received, how many people still play it, whether it ships a Chinese translation, and what it looks like. It writes `data/enrich.json` and `assets/covers/<id>.{jpg,png,webp}` — **never** `data/games.json`.

```bash
python3 enrich.py --probe        # title -> app id candidates, writes nothing
python3 enrich.py                # fetch what is stale (24h cache), write enrich.json
python3 enrich.py --refresh      # ignore the cache, re-download art
python3 enrich.py --only dota-2  # one game
```

| Source | Gives | Notes |
|---|---|---|
| Steam `SearchApps` | app id for a title | Only fills gaps; `data/steam_appids.json` is the authority |
| SteamSpy `appdetails` | review counts, owners, concurrent players, average hours, language list | One call per game, 1.1s apart |
| ProtonDB `summaries` | Steam Deck rating | Missing for the newest titles |
| Steam CDN | capsule art, 616×353 | Downloaded once, served from the site |
| `data/cover_sources.json` | art for games with no usable Steam capsule | 17 pinned URLs, see below |

Both `build.py` and `assets/app.js` read `enrich.json` — the pre-rendered detail pages and the JavaScript-rendered home / library grids show the same art, because the art path is attached to the game record in memory on both sides.

The file extension follows the bytes: several publishers only serve WebP or PNG, so the cover is written as `<id>.webp` when that is what came back, and the path in `enrich.json` says so. Renaming a WebP to `.jpg` is the kind of thing that works on one machine and breaks in one browser.

### Cover art for games without a Steam page

15 of 33 games have no Steam page at all. `data/cover_sources.json` pins one URL per game, and `enrich.py` downloads it into `assets/covers/` the same way it handles a capsule. A pinned URL beats a capsule when both exist, which is how Wuthering Waves and Zenless Zone Zero get art despite having an app id.

The URLs are pinned by hand rather than scraped from each publisher's `og:image` at run time, because scraping silently picks the wrong picture:

- `zenless.hoyoverse.com` serves a **Honkai: Star Rail** banner as its `og:image`. That is not a hypothetical — it is the image that ended up on the Zenless page before this file existed.
- `store.epicgames.com` answers non-browser clients with a Cloudflare challenge, so the store page's own tags are unreadable from a script.
- `wutheringwaves.kurogames.com` renders the whole site client-side and ships `og:image: /favicon.ico`.
- The PlayStation Store has no wide art for these titles, only 1024×1024 pack tiles.

A rotted pin cannot take a picture off the site. When a refetch fails, `resolve_cover` and `steam_cover` fall back to the file already in `assets/covers/`, and the run ends with a `refetch failed, kept stored art` line naming the game. That path is normal rather than exotic: two pins carry a publisher build hash, so they will rot on the next redeploy. When the art itself should change: open the game's official page, copy the `og:image`, replace the `url`, then rerun `python3 enrich.py --only <id> --refresh`. A pin that fails with no file on disk is the only case that reaches the `no cover art` line.

### The app id map is hand-checked, on purpose

`data/steam_appids.json` holds every id. It exists because Steam's search will happily answer with the wrong game:

- Cave Story matches **Cave Story+**, the paid remake. The free original is not on Steam at all.
- Call of Duty: Mobile matches **Call of Duty: WWII** at 0.78 similarity.

A `null` there is a decision, not a gap: the game has no usable Steam page and must not receive Steam data. Rocket League, Fall Guys and Overwatch 2 are pinned to `null` despite having app ids — their Steam listings were delisted after the games moved to Epic, so SteamSpy's counts describe a remnant audience and would understate them badly.

After adding a game, run `python3 enrich.py --probe`, read the candidates, and write the id down. Never let the script guess in production.

### What a missing Steam page costs

15 of 33 games have no Steam data. Those pages carry cover art from `cover_sources.json` but omit the player strip's Steam rows, keeping only the hand-checked China and accelerator lines — so the footnote reads `国区与加速器为人工核对` rather than claiming a Steam pull that never happened.

Four games do have an app id that SteamSpy has not indexed yet (The Finals, Once Human, Wuthering Waves, Zenless Zone Zero). SteamSpy answers those with a placeholder row — zero reviews, `0 .. 20,000` owners, zero players — so `enrich.py` only writes numbers that come with a review sample. A game with no sample shows no numbers rather than zeros, which is the difference between "we don't know" and "nobody plays it".

### China access is judgement, not measurement

`data/availability.json` is the only hand-written file besides `games.json`:

```json
"apex-legends": { "cn": "direct", "accel": "needed", "note": "Steam 国区可下，连的是国际服", "reviewedAt": "2026-11-29" }
```

- `cn`: `direct` 国内有官方渠道 / `store` 国区拿不到，走官网或外区账号 / `blocked` 玩不了
- `accel`: `none` / `optional` / `needed`

It is kept out of `enrich.json` on purpose: a scraped measurement and a judgement should not share a file, because only one of them can be regenerated. The note is Chinese and is not printed on the English page — inventing an English translation of a China-only judgement would dress it up as a fact.

These go stale without warning (版号、代理权、停服). Delete an entry rather than leave a guess in it; a game with no entry simply shows no China row.

## Daily run

`scripts/daily-fetch.sh` runs the full fetch, then `enrich.py`, appends to `logs/fetch-YYYY-MM-DD.log` (last 30 kept), and when `--alert` reports something it fires a macOS notification and, if `FGR_WEBHOOK` is set, POSTs a one-line message to it.

It does not build or deploy. After a run, `python3 build.py` is what moves the new player numbers onto the pages.

```bash
bash scripts/daily-fetch.sh          # what the scheduler runs; safe to run by hand
cat data/raw/ALERT.md                # what needs you today (deleted when nothing does)
tail -40 logs/fetch-$(date +%F).log
```

The schedule is a launchd agent at 09:15, one copy per machine:

```bash
cp launchd/com.thurn.free-game-radar.plist ~/Library/LaunchAgents/
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.thurn.free-game-radar.plist
launchctl print gui/$(id -u)/com.thurn.free-game-radar | head -20   # verify
launchctl kickstart -k gui/$(id -u)/com.thurn.free-game-radar       # run now
launchctl bootout gui/$(id -u)/com.thurn.free-game-radar            # remove
```

A file dropped into `~/Library/LaunchAgents/` is loaded at the next login even without the `bootstrap` call, and a missed 09:15 run starts when the Mac wakes rather than being skipped. If `bootstrap` answers `Bootstrap failed: 5: Input/output error`, the shell is not in a GUI session — an ssh login or a sandboxed agent shell — so run it from Terminal.app; the plist is already in place and a login loads it either way. The script always exits 0 on a network failure — otherwise launchd reports a failed job for a source that merely timed out, and that noise is what makes people stop reading the log.

## Build the static pages

`build.py` reads `data/games.json` plus, when they exist, `data/enrich.json` and `data/availability.json`, and writes the same three families of complete HTML files **twice**, once per language:

| Output | What it is | Structured data |
|---|---|---|
| `game/<id>.html` | One page per game: cover, score, description, highlights, monetisation, three related games | `VideoGame` + `BreadcrumbList` |
| `genre/<slug>.html` | Genre landing page: intro copy generated from the data, every game in that genre, links to other genres and platforms | `CollectionPage` + `ItemList` |
| `platform/<slug>.html` | Same shape, scoped to PC / PlayStation / Xbox / Switch / Mobile | `CollectionPage` + `ItemList` |

56 pages per language (4 shells + 33 games + 14 genres + 5 platforms) plus a manifest, 112 pages + 2 manifests on disk. Every page ships a real title, meta description, canonical URL, `hreflang` alternates and Open Graph tags in the markup, so crawlers and ad reviewers see content instead of an empty JavaScript shell.

```bash
python3 build.py                                    # both languages, no sitemap
python3 build.py --lang zh                          # Chinese tree only
python3 build.py --check                            # validate the JSON, write nothing
python3 build.py --quiet                            # summary line only
python3 build.py --site-url https://your-domain.com # pages + sitemap.xml + robots.txt
SITE_URL=https://your-domain.com python3 build.py   # same, via env var
```

Notes:

- **Run it after every data edit.** Home and library read the JSON at runtime, but everything under `game/`, `genre/` and `platform/` is generated output — in both trees.
- `--check` prints `ok: 33 games, 14 genre pages, 5 platform pages × 2 languages` plus `zh copy 33/33, zh names 28/33`. The first number counts records with a complete `i18n.zh` prose block; a lower number means a Chinese page is silently falling back to English. The second counts Chinese titles, which are optional by design (see above).
- **Genres need 2+ games** (`MIN_GAMES` in `build.py`) to get a landing page. A one-game page is thin content, which is exactly what ad reviewers penalise; those titles stay reachable through the library filters and through the games that share the genre. The rule applies identically in both trees.
- The script is idempotent: it rewrites every page and deletes stale files whose game, genre or platform no longer exists, so nothing is orphaned. The English pass protects `game.html` (the legacy `?id=` renderer) from being pruned. It also writes each tree's `site.webmanifest`, so that file is build output now, not something to hand-edit.
- Slugs are derived from the **English** label (`Action RPG` → `action-rpg`), so a URL identifies a game in both languages and `/genre/shooter.html` ↔ `/zh/genre/shooter.html` stay pairable.
- Validation fails the build (exit code 1) on unknown `freeType`, duplicate ids, bad `colors`, unknown platforms, out-of-range scores, or malformed dates (`addedAt`, `claimEnds`). Missing **Chinese copy** — either prose or a `taxonomy` name — is a warning, not a failure: it is a translation backlog, not a broken build.
- Without `--site-url` the canonical tag falls back to a root-relative path (`/genre/shooter.html`, `/zh/genre/shooter.html`), which is still valid on any domain; `sitemap.xml` and the `Sitemap:` line in `robots.txt` are only written when a domain is supplied.
- `game.html?id=<id>` still works as a legacy renderer but is marked `noindex, follow`; all internal links point at the static pages.

### Gaps the build warns about

Everything structural is either correct or a hard error. Two things are warned about and left alone, because guessing would be worse:

- a record without a full `i18n.zh` prose block (the Chinese page shows the English prose — visible, not broken);
- a genre/platform/mode value with no `taxonomy` entry (the Chinese page shows the English label — ditto).

Both print as `warning: … — the Chinese page falls back to English` and do not fail the build. Nothing warns about the reverse (a `taxonomy` entry no game uses); it is harmless and easy to spot by eye.

A missing Chinese `title` is **not** warned about. Five records legitimately have no Chinese name, so a warning would be permanent noise; `zh names 28/33` in the summary line is the signal instead, and it should only move when you add a real name.

## Filter URLs

The library keeps its state in the query string, so views can be shared:

```
games.html?q=co-op
games.html?free=Free%20to%20Keep
games.html?genre=Action%20RPG&platform=PC
games.html?pop=90&sort=newest
```

Supported params: `q`, `free`, `genre` (repeatable), `platform` (repeatable), `pop` (`70`/`80`/`90`), `sort` (`popular`/`newest`/`release`/`az`). Parameter **values** stay English in both trees — `zh/games.html?genre=Action%20RPG` — because they are keys into the data, not labels. `q` searches the whole record in either language: both titles, the prose, and the localized genre/platform/mode names. So a Chinese page answers "Fortnite" and an English page answers "堡垒之夜".

Single-facet views also exist as static pages — prefer linking to these from anywhere public, since the query-string versions render client-side only:

```
genre/shooter.html          zh/genre/shooter.html
genre/action-rpg.html       zh/genre/action-rpg.html
platform/pc.html            zh/platform/pc.html
```

## Deploy to Cloudflare Pages

Live at <https://free-game-radar.pages.dev> — project `free-game-radar` on the
`renning1989@gmail.com` Cloudflare account, connected to
`github.com/nickyam/free-game-radar` (production branch `main`, preview
deployments off). Build command is empty and the output directory is the
repository root, so the committed pages are what ships.

```
Framework preset     None
Build command        (empty)
Output directory     /            (repository root)
Production branch    main
Non-production       no preview deploys
```

The Git link was created through the API (`POST /accounts/:id/pages/projects`
with `source.type: github`), not the dashboard — the dashboard's "Connect to
Git" flow hands off to a GitHub OAuth screen whose Authorize button stays
disabled while the app has a pending permission update. For reference, that
project body is:

```json
{
  "name": "free-game-radar",
  "production_branch": "main",
  "source": {
    "type": "github",
    "config": {
      "owner": "nickyam", "owner_id": "10184247",
      "repo_name": "free-game-radar", "repo_id": "1476826763",
      "production_branch": "main",
      "deployments_enabled": true,
      "production_deployments_enabled": true,
      "preview_deployment_setting": "none",
      "pr_comments_enabled": false
    }
  },
  "build_config": {
    "build_command": "", "destination_dir": "", "root_dir": "", "build_caching": false
  }
}
```

Swap `source` for `null` if the site is ever moved off Git integration.

### Two workable setups

1. **Commit the generated pages** (simplest, what this repo does). Run `python3 build.py` locally, commit `game/`, `genre/`, `platform/` **and `zh/`** along with `data/games.json`, leave the build command empty.
2. **Build on Pages.** Set the build command to `python3 build.py` and keep the generated folders out of git; Cloudflare's build image ships Python 3. Pass the domain with a `SITE_URL` environment variable so the sitemap is absolute.

`data/games.json` is fetched at runtime, so it is cached separately via `_headers`; the generated pages get default HTML caching. `_headers` needs no `/zh/` rule — the Chinese tree loads the same `assets/`.

## Before launch

Done before the first production deploy:

- Contact address is `me@nickyam.com` in both languages (it was a
  `hello@freegame-radar.example` placeholder in the template).
- `sitemap.xml` covers 110 URLs with 330 `xhtml:link` alternates, and
  `robots.txt` points at it — both built with
  `python3 build.py --site-url https://free-game-radar.pages.dev`.

Still open:

- Submit `https://free-game-radar.pages.dev/sitemap.xml` in Google Search
  Console. Submit the bilingual sitemap once — do not submit the two trees
  separately.
- Add analytics only if you need it; the site ships with no trackers.

**Whenever the domain or build flags change, rebuild before pushing** — the
committed pages carry absolute canonical, `hreflang` and `og:url`, so a stale
build will keep advertising the old address.
