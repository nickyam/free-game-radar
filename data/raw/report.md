# Free Game Radar — source review

Generated 2026-11-29T14:10:16Z · country `US`

This file is a **review queue**, not an import. Edit `data/games.json` by hand, then run `python3 build.py`.

## What came back

| source | seen | free-to-keep | free-to-play | skipped | fetched |
|---|---|---|---|---|---|
| epic | 13 | 1 | 1 | 11 | 2026-11-29T14:07:14Z (cached) |
| steam | 20 | — | 19 | 1 | 2026-11-27T17:38:01Z (cached) |
| gog | 144 | 1 | 144 | 0 | 2026-11-29T14:08:16Z (cached) |


GOG: 144 permanently free titles kept for matching, 12 of them (most-reviewed) printable as candidates.


## Needs a human

| bucket | count | what to do |
|---|---|---|
| new | 23 | write a score + one honest sentence, then add to games.json |
| expiring ≤72h | 0 | confirm deadline, or drop the Free to Keep badge |
| free weekend | 0 | play-now, not keep — needs a third freeType before import |
| status changed | 0 | upstream disagrees with games.json — check by hand |
| free to keep, unconfirmed | 5 | permanent freeware or dead giveaway — verify |
| not in any source | 23 | fine for hand-curated entries; check the link still works |
| announcements | 10 | publisher blog lineups — read them, they are not importable as-is |


## Live and upcoming giveaways (Epic)

| title | was | ends | left | site |
|---|---|---|---|---|
| Bread and Fred | 14.99 USD | 2026-12-03 16:00 UTC | 4d 1h | tracked |


### Probably next week (low confidence)

Epic shows a pending 0%-off promotion but not the future price. Verify on the store before publishing.

| title | starts | ends |
|---|---|---|
| Strange Antiquities | 2026-12-03 | 2026-12-10 |


## GOG giveaway

GOG 只在商品页写一句 `Now on giveaway`，截止时间留在客户端状态里，任何接口都不返回。去商店页读倒计时，再把真实时间填进 `claimEnds`。

| title | was | deadline | link |
|---|---|---|---|
| Dead Age 2 | 17.99 USD | not published | https://www.gog.com/en/game/dead_age_2 |


## Announcements — read, do not import

These are the publishers' own blog posts, and the lineups in them are real. But no feed publishes the claim window, and every one of these sits behind a membership — which is why they stay out of the candidate list above. The site publishes what a reader can go and keep.

| feed | matched posts | games listed | newest post | source |
|---|---|---|---|---|
| Prime Gaming monthly | 7 | 12 | 2025-10-02 | https://primegaming.blog/feed/ |
| PS Plus monthly | 2 | 6 | 2026-11-25 | https://blog.playstation.com/tag/playstation-plus/feed/ |
| Xbox free play days | 1 | 2 | 2026-11-26 | https://news.xbox.com/en-us/feed/ |


### Prime Gaming monthly

**这个源已经 422 天没有新公告了。** 大概率是换了发布渠道，不是本月没有内容——先确认这个 feed 还该不该继续用，别把它当成「这个月没有免费游戏」。

需要 Amazon Prime 会员；领取后永久保留，但要逐个手领。

- **October** · Thu, 02 Oct 2025 · DragonStrike, XCOM® 2 — [原文](https://primegaming.blog/prime-gaming-october-content-update-dragonstrike-xcom-2-and-more-f5195e1c0235?source=rss----7be39e914f2b---4)
- **September** · Thu, 04 Sep 2025 · Dungeons & Dragons: Ravenloft Series — [原文](https://primegaming.blog/prime-gaming-september-content-update-dungeons-dragons-ravenloft-series-sid-meiers-151cadf44304?source=rss----7be39e914f2b---4)

_另有 5 篇更早的公告，完整列表在 `data/raw/prime.json`。_


### PS Plus monthly

需要 PS Plus 会员才能领取，且只在订阅期内可玩；领取窗口到月底。

- **December** · Wed, 25 Nov 2026 · Tony Hawk’s Pro Skater 3+4, Dragon Ball Xenoverse 2, Amnesia: The Bunker — [原文](https://blog.playstation.com/2026/11/25/playstation-plus-monthly-games-for-december-tony-hawks-pro-skater-34-dragon-ball-xenoverse-2-amnesia-the-bunker/)
- **October** · Wed, 30 Sep 2026 · F1 25, Hunt: Showdown 1896, Earth Defense Force: World Brothers 2 — [原文](https://blog.playstation.com/2026/09/30/playstation-plus-monthly-games-for-october-f1-25-hunt-showdown-1896-earth-defense-force-world-brothers-2/)


### Xbox free play days

限时免费试玩，不是永久拥有；通常周四到周日。

- **?** · Thu, 26 Nov 2026 · Warhammer 40,000: Mechanicus, Little Rocket Lab — [原文](https://news.xbox.com/en-us/2026/11/26/free-play-days-11-26-2026/)


## Steam free weekends

Free weekends are not listed by any Steam endpoint — the free package only appears on the game's own store page — so this is a probe of 27 appids (watchlist: titles already tracked, previous hits, front-page shelves). **End times are derived** from Steamworks' documented Thursday 10:00 → Monday 10:00 PT window, not scraped, so confirm before publishing a countdown.

_No free weekend detected in this probe. That is a normal result, not an error._


## New candidates

| src | title | developer | year | genres | was | iap | link |
|---|---|---|---|---|---|---|---|
| epic | Firestone – Idle Clicker Online RPG | — | — | — | — |  | https://store.epicgames.com/en-US/p/firestone-online-idle-rpg-bfd04b |
| steam | AION 2 | NC | 2026 | Action, Adventure, Massively Multiplayer, RPG | — | yes | https://store.steampowered.com/app/3393110 |
| steam | Aniimo | Pawprint Studio | 2026 | Action, Adventure, Massively Multiplayer, RPG, Simulation, Strategy | — | yes | https://store.steampowered.com/app/4126040 |
| gog | Bloody Hell | Pun Intended | 2023 | Action, Adventure, Comedy | 0.00 |  | https://www.gog.com/en/game/bloody_hell |
| gog | Call of the Void | Rest in Pixels | 2025 | Shooter, Action, Horror | 0.00 |  | https://www.gog.com/en/game/call_of_the_void |
| gog | Cats Hidden in Paris | Travellin Cats | 2023 | Adventure, Puzzle, Hidden Object | 0.00 |  | https://www.gog.com/en/game/cats_hidden_in_paris |
| gog | Citadel Remonstered | Virtual Design | 2026 | Shooter, FPP, Sci-fi | 0.00 |  | https://www.gog.com/en/game/citadel_remonstered |
| gog | Fallout: London | Team FOLON® | 2024 | Role-playing, Action, Open World | 0.00 |  | https://www.gog.com/en/game/fallout_london |
| gog | Flashout 3D: Enhanced Edition | Jujubee S.A. | 2022 | Racing, Combat, Sci-fi | 0.00 |  | https://www.gog.com/en/game/flashout_3d_enhanced_edition |
| gog | Golden Gate 2: Goddess Heart | Golden Gate Team | 2025 | Role-playing, Adventure, Fantasy | 0.00 |  | https://www.gog.com/en/game/golden_gate_2_goddess_heart |
| steam | Limbus Company | ProjectMoon | 2023 | — | — | yes | https://store.steampowered.com/app/1973530 |
| steam | MapleStory | NEXON Korea Corporation | 2012 | Action, Adventure, Casual, Massively Multiplayer, RPG | — |  | https://store.steampowered.com/app/216150 |
| gog | Painkiller RTX | Merry Pencil Studios | 2026 | Shooter, FPP, Horror | 0.00 |  | https://www.gog.com/en/game/painkiller_rtx |
| gog | Powers in the Basement | Illiterate Code Games | 2022 | Adventure, Point-and-click, Narrative | 0.00 |  | https://www.gog.com/en/game/powers_in_the_basement |
| steam | ROB RUN | Kefir | 2026 | Action, Massively Multiplayer, RPG, Simulation, Early Access | — | yes | https://store.steampowered.com/app/4262460 |
| gog | S.T.A.L.K.E.R. G.A.M.M.A. | Grok | 2025 | Shooter, FPP, Survival | 0.00 |  | https://www.gog.com/en/game/stalker_gamma |
| gog | South Scrimshaw, Part One | Nathan O. Marsh | 2023 | Sci-fi, Adventure, Visual Novel | 0.00 |  | https://www.gog.com/en/game/south_scrimshaw_part_one |
| steam | The Sims™ 4 | Maxis | 2020 | Adventure, Casual, Simulation | — | yes | https://store.steampowered.com/app/1222670 |
| gog | The Witcher 3 REDkit | CD PROJEKT RED, Yigsoft | 2024 | Role-playing, Action, Fantasy | 0.00 |  | https://www.gog.com/en/game/the_witcher_3_redkit |
| steam | Tom Clancy's Rainbow Six Siege | Ubisoft Montreal | 2015 | Action | — | yes | https://store.steampowered.com/app/359550 |
| steam | VRChat | VRChat Inc. | 2017 | Adventure, Casual, Massively Multiplayer, Simulation, Sports, Early Access | — | yes | https://store.steampowered.com/app/438100 |
| steam | Where Winds Meet | Everstone Studio | 2025 | Action, Adventure, Casual, Indie, Massively Multiplayer, Racing, RPG, Simulation, Strategy | — | yes | https://store.steampowered.com/app/3564740 |
| steam | Yu-Gi-Oh! Master Duel | KONAMI | 2022 | Simulation, Strategy | — | yes | https://store.steampowered.com/app/1449850 |


Do not paste these in as-is. Each needs a `radarScore`, a `tagline` and a `highlights` list written for a reader, otherwise the page is just a store listing.


## Published as Free to Keep, upstream cannot confirm

Permanent freeware never appears in these feeds, so absence is not proof of expiry.

| title | addedAt | officialUrl |
|---|---|---|
| 0 A.D. | 2026-08-12 | https://play0ad.com/ |
| OpenTTD | 2026-08-07 | https://www.openttd.org/ |
| Cave Story | 2026-08-02 | https://www.cavestory.org/ |
| Doki Doki Literature Club! | 2026-07-28 | https://ddlc.moe/ |
| Astro's Playroom | 2026-11-10 | https://www.playstation.com/en-us/games/astros-playroom/ |


## Import template

Copy this into the `games` array, replace every `FILL IN`, double-check `releaseYear` and `genres` (upstream metadata is coarse), then run `python3 build.py --check`.

```json
{
  "id": "firestone-idle-clicker-online-rpg",
  "title": "Firestone – Idle Clicker Online RPG",
  "developer": "FILL IN",
  "releaseYear": 2026,
  "genres": [
    "FILL IN"
  ],
  "platforms": [
    "PC"
  ],
  "freeType": "Free to Play",
  "radarScore": 0,
  "tagline": "one line, your voice, no marketing speak",
  "description": "two sentences: what it is, and who should bother.",
  "highlights": [
    "...",
    "...",
    "..."
  ],
  "monetization": "FILL IN — how it makes money",
  "modes": [
    "Single-player"
  ],
  "officialUrl": "https://store.epicgames.com/en-US/p/firestone-online-idle-rpg-bfd04b",
  "colors": [
    "#1f2937",
    "#93c5fd"
  ],
  "featured": false,
  "addedAt": "2026-11-29"
}
```


## Skipped upstream items

| src | item | reason |
|---|---|---|
| epic | Them's Fightin' Herds | full price |
| epic | Model Builder: Complete Edition | full price |
| epic | Eternal Threads | discount |
| epic | Ghostrunner 2 | full price |
| epic | Lost Castle: The Old Ones Awaken | full price |
| epic | LISA: The Definitive Edition | full price |
| epic | Castlevania Anniversary Collection | full price |
| epic | Monument Valley | full price |
| epic | Strange Antiquities | full price |
| epic | Luftrausers | discount |
| epic | TerraScape | discount |
| steam | 2807960 | not free at fetch time |
