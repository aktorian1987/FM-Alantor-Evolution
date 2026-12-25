<p align="center"><img src="docs/images/banner.png" alt="FMDY - Dynamic Ability for Football Manager 27" width="820"></p>

<h1 align="center">FMDY · Dynamic Ability for FM27</h1>

<p align="center"><b>Players grow, or fade, with how they actually play.</b><br>
A mod for Football Manager 27 that turns great seasons into real progress and poor seasons into real decline,<br>
without breaking the balance of your save.</p>

<p align="center">
<a href="../../releases"><b>⬇ Download the latest release</b></a> ·
<a href="#install-drag-and-drop">Install</a> ·
<a href="#how-it-works">How it works</a> ·
<a href="#troubleshooting">Troubleshooting</a> ·
<a href="#faq">FAQ</a>
</p>

<p align="center"><b>Public beta.</b> Long test careers are behind it, but it is new to most PCs:
please <a href="../../issues/new/choose">report problems</a> with your <code>BepInEx\LogOutput.log</code>.</p>

<p align="center"><sub>Windows · FM27 Steam 27.1.1 · single-player · unofficial fan-made mod, not affiliated with Sports Interactive or SEGA</sub></p>

---

## Why FMDY

In Football Manager, how good a player becomes is mostly written in advance by age, training and potential.
A 25-year-old who tears up the league for a whole season usually ends it exactly as good as he started.
A star who plays badly for months stays a star.

**With FMDY**, brilliant seasons are rewarded, poor ones leave a mark, and a single great or terrible match changes nothing.
The game's own development, training and ageing carry on exactly as before; FMDY adds on top.

**Still balanced.** Rises and declines are kept roughly equal. In a four-season test across 14 leagues, league averages,
age-group averages and the number of top players stayed where the game itself put them.

<p align="center"><img src="docs/images/hero-season.png" alt="One season of a fictional winger: his recent form runs above the expected line, and FMDY's growth line steps up at each update" width="900"></p>

### What it looks like in a save

<p align="center"><img src="docs/images/stories.png" alt="Six example stories: the late bloomer, the fading star, the wonderkid at his limit, the bad month, the squad player and the captain who carried them, each with its update signs" width="900"></p>

## Features

- Works in the **leagues you choose** (up to 15), so rivals rise and fall too, not just your squad.
- Updates every second month (Aug, Oct, Dec, Feb, Apr, Jun) **in the background while you play**.
- A **season-end review** in June judges the whole season once more, European matches included.
- Changes are spread over the **attributes that fit the player's role**. Goalkeepers only change goalkeeping attributes.
  Hidden attributes, personality and preferred foot are never touched.
- **In the game:** Ctrl+F9 panel, a Portal FMDY tab with form tables and a season review, and season form on the player profile.
- An optional **companion app** (opened from Ctrl+F9) with overview, leagues, players, season review, settings and a guide.
- **No spoilers:** ability and potential numbers are never shown, in the game or in the app.
- Two strengths: **Standard** (default, the long-tested setting) or **Stronger** (great and poor seasons leave a bigger mark).

## Requirements

| | |
|---|---|
| System | Windows 10 or 11, 64-bit |
| Game | **Football Manager 27 on Steam, version 27.1.1** |
| Game language | English or Turkish |
| Mode | Single-player careers (not online/network games) |
| Disk | About 2 GB free over time (history and save backups) |
| Not supported | Mac, Linux, Steam Deck, Xbox/PC Game Pass, Epic Games |

On any other FM version FMDY pauses itself and changes nothing until a compatible FMDY release is out.

## Install (drag and drop)

1. **Download** `FMDY-<version>.zip` from the [latest release](../../releases) and unzip it.
2. **Close** Football Manager 27.
3. In Steam: right-click **Football Manager 27 › Manage › Browse local files**. A folder opens that contains `fm.exe`.
4. **Drag everything** from the zip into that folder, next to `fm.exe`. If Windows asks to replace files, choose *Replace*.
   You should now see next to `fm.exe`:
   ```
   BepInEx\            (folder)
   dotnet\             (folder)
   winhttp.dll
   doorstop_config.ini
   .doorstop_version
   ```
5. **Start FM.** The first start with mods takes **2–5 minutes** on the loading screen while BepInEx prepares itself. It needs an internet connection that one time.
   This is normal; don't close the game. Later starts are normal speed.
6. Load your career and press **Ctrl+F9 › Start in this career**, pick the leagues to follow and confirm.
   Your save is backed up before anything is changed.

That's it. You never have to open anything outside the game.
**Ctrl+F9 › Open FMDY app** opens the optional companion app.

> **Already using BepInEx for other mods?** FMDY ships BepInEx 6.0.0-be.793 (IL2CPP). If you already have this version,
> copy only `BepInEx\plugins\DynamicAbility\`. With a different BepInEx version, back up your FM folder first.

## In the game

<p align="center"><img src="docs/images/in-game-and-app.png" alt="Where to follow FMDY: Portal FMDY tab, player profile, Ctrl+F9 panel, notifications and the FMDY app overview with form, rating and expected rating" width="900"></p>

| Where | What |
|---|---|
| **Ctrl+F9** | FMDY panel: on/off, start in this career, leagues, update now, open the app |
| **Ctrl+F6** | Update now (manual) |
| **Portal › FMDY tab** | Form tables, players, clubs, season review |
| **Player profile** | Season form under the preferred foot |
| **App › Settings › Form impact** | Standard (default) or Stronger |

## How it works

<p align="center"><img src="docs/images/how-it-works.png" alt="Five steps every second month: read, compare, build up, change, close the season" width="900"></p>

<details><summary>The five steps as text</summary>

1. **Read**: the players of the leagues you follow (matches, minutes, ratings, injuries).
2. **Compare**: recent form (about the last 10 matches, newer ones weigh more) against what's expected for the player's
   level, position, league and minutes. Each league is measured on its own; cups count a little lighter than league games.
3. **Build up**: close to expectation means no change. Clearly above or below fills a bar. Consistency fills it faster;
   a strong player's bar fills slower.
4. **Change**: a full bar becomes a real step up or down, spread over the attributes that fit his role.
5. **Close the season**: in June the whole season is judged once more and small corrections make the season total match the season played.

</details>

### The rules

<p align="center"><img src="docs/images/rules.png" alt="The twelve rules FMDY follows" width="900"></p>

<details><summary>The rules as text</summary>

| Rule | In plain words |
|---|---|
| One match changes nothing | Only form over several matches counts. About four full matches in a period are needed to be judged. |
| Close to expected means no change | Players inside the margin aren't touched, and older build-up fades away. |
| Consistency is rewarded | Periods in a row in the same direction make each step a little bigger. |
| The better he is, the harder it gets | Rising is harder for a league's best players and the world's elite. At the very top, players can still fall but no longer rise. |
| A season limit | However extreme the season, the total change is capped. |
| The season is judged as a whole | A player who clearly outplayed expectations can't end the season with a net loss (and the reverse). |
| Minutes are fair | Substitutes are compared with substitutes. Barely playing means FMDY leaves the player alone. |
| Injuries are not punished | A period spent mostly injured isn't judged. |
| Young players and potential | A young player who keeps outplaying his ceiling can see it raised; one who keeps falling well short can see it lowered a little. |
| Ageing stays the game's job | FMDY doesn't speed up physical decline or take pace from youngsters. |
| Holidays are caught up | Missed updates are applied when you're back, weighted by matches played. |
| Big tournaments count | Standing out at a World Cup or EURO earns a small extra reward. |

</details>

### Standard or Stronger

<p align="center"><img src="docs/images/standard-vs-stronger.png" alt="Players with a big total change over three seasons. Standard: 88 at +10 or more, 340 at +6 to +9, 251 at -6 to -9, 37 at -10 or less. Stronger: 133, 407, 320 and 67" width="900"></p>

The setting is in the app under *Settings › Form impact* and applies from the next update.

## Safe by design

<p align="center"><img src="docs/images/safe-by-design.png" alt="Safe by design: only where you start it, backup first, every change checked, safe after updates, going back in time, separate careers, saves stay normal, no spoilers" width="900"></p>

Save backups are kept in `BepInEx\DynamicAbility\save-backups\` and listed in the app under *Settings › Save backups*.

## Troubleshooting

<details><summary><b>FM starts normally but there is no FMDY (Ctrl+F9 does nothing)</b></summary>

The files are probably in the wrong folder. `winhttp.dll` must be directly next to `fm.exe`, not inside a sub-folder.
If `BepInEx\LogOutput.log` doesn't exist, BepInEx did not start (see the next two items).
</details>

<details><summary><b>Windows Smart App Control blocks the mod</b></summary>

Smart App Control blocks mod loaders. *Windows Security › App & browser control › Smart App Control › Off.*
(Windows can't turn it back on without a reset; this is Windows' rule.)
</details>

<details><summary><b>Antivirus deletes or quarantines winhttp.dll</b></summary>

`winhttp.dll` is BepInEx's entry point (Doorstop), the same file every BepInEx mod uses. Some antivirus programs flag it
because it loads code into a game. Add the FM folder as an exception and copy the file again.
</details>

<details><summary><b>"Windows protected your PC" when opening the FMDY app</b></summary>

The app is not code-signed yet. Click *More info › Run anyway*. The app is optional.
</details>

<details><summary><b>The first start takes very long</b></summary>

Up to 5 minutes once, after installing and after every FM update. Wait for the main menu.
It needs an internet connection that time (BepInEx downloads a few Unity files once). If it never gets past the loading screen, check that your firewall or antivirus isn't blocking FM, then start it again.
</details>

<details><summary><b>"FMDY is paused: unsupported FM version"</b></summary>

FM received an update. FMDY stops itself so it can't harm the game. Your career plays normally without FMDY;
install the new FMDY release when it is out.
</details>

<details><summary><b>Player positions can't be recognised</b></summary>

Set the game language to English (or Turkish) in FM Preferences.
</details>

<details><summary><b>A league was not updated</b></summary>

The league must be playable (loaded with full detail) in your save. Leagues that aren't are marked
*NOT PLAYABLE in your save* in Ctrl+F9 › Leagues.
</details>

**Reporting a bug:** open an [issue](../../issues/new/choose) and attach `BepInEx\LogOutput.log`.

## Uninstall

- **One career:** Ctrl+F9 › turn FMDY off.
- **Completely (FM closed):** delete `BepInEx\plugins\DynamicAbility\`, `BepInEx\config\local.dynamicability.fm27.cfg` and the
  `FMDY-*.txt` files next to `fm.exe`. If FMDY was your only BepInEx mod, also delete `BepInEx\`, `dotnet\`, `winhttp.dll`,
  `doorstop_config.ini` and `.doorstop_version`. Steam's *Verify integrity* does **not** remove mods; it only repairs FM's own files.
- The app keeps its settings and watchlist in `%AppData%\FMDY` (delete it if you like).
- Saves keep working without the mod. Removing FMDY does not undo player changes already made; to get the original values back,
  load a save backup from before you started FMDY.
- FMDY's history and save backups are in `BepInEx\DynamicAbility\`. Copy `save-backups\` somewhere else first if you want to keep
  them (uninstalling FM through Steam may delete this folder).

## Updating

1. Close FM and the FMDY app.
2. Copy `BepInEx\plugins\DynamicAbility\` from the new zip into your FM folder and choose *Replace*. Copy the other files
   (BepInEx core, `dotnet\`, `winhttp.dll`) only if the release notes say BepInEx changed.
3. Start FM. Your careers, history and settings carry over.

**Turned off "Open FM with mods" in the app?** FM then starts without mods, so Ctrl+F9 isn't there. Open the app directly from
`BepInEx\plugins\DynamicAbility\FMDY.exe` in your FM folder and switch it back on under Settings.

## FAQ

<details><summary><b>Does it change my own players only?</b></summary>

No. It changes every player with enough minutes in the leagues you follow (up to 15), so rivals rise and fall too.
Your own league is always followed.
</details>

<details><summary><b>Will it ruin the balance of my save?</b></summary>

It is designed not to. Rises and declines are kept roughly equal, and long test careers showed the same league and age
averages with and without FMDY. What changes is the story of individual players.
</details>

<details><summary><b>Do I have to use the FMDY app?</b></summary>

No. Everything you need is in the game: Ctrl+F9 starts FMDY, picks leagues and updates; the Portal FMDY tab shows the tables.
The app is an extra view, opened from Ctrl+F9.
</details>

<details><summary><b>Can I turn it off later?</b></summary>

Yes, any time, with Ctrl+F9 or in the app. Changes already made stay, because they are normal player values.
</details>

<details><summary><b>Does it work with skins?</b></summary>

Yes. If your skin hides the in-game parts, turn off *In-game display* in Settings and use the FMDY app.
</details>

<details><summary><b>Why can't I see ability numbers?</b></summary>

On purpose. FMDY shows form, ratings and ▲▼ signs so the game keeps its mystery. Judge players the way a manager would.
</details>

## Building from source

Requires the .NET 8 SDK and an FM27 install with BepInEx 6.0.0-be.793 that has been started once (for the interop assemblies).

```powershell
# formula simulation, no game needed
dotnet run --project tests\Sim -c Release

# build the release zip into dist\ (pass -GameDir if FM27 is not in the default Steam folder)
.\scripts\package.ps1 -Version 0.9.0-beta
```

| Folder | Contents |
|---|---|
| `src\DynamicAbility.Core` | The formula and data model (no game dependency) |
| `src\DynamicAbility` | BepInEx plugin: reading, writing, in-game panels |
| `src\DynamicAbility.Loader` | Small loader that hot-reloads the plugin code |
| `src\DynamicAbility.App` | The companion app (WPF) |
| `tests\Sim` | Simulation checks and backtests |
| `packaging`, `scripts` | Install guide, licences, build and package scripts |

Code comments and plugin log messages are in Turkish.

## Credits and licence

- Reading game data and the in-game panel are adapted from **Season Review** (fk4pl, MIT) - [licence](THIRD-PARTY-SeasonReview-LICENSE.txt).
- Writing player data is based on **True v1 : In-game Live Editor** (Eishilive, GPL-3.0) and **FMLibreEditor** (tozmoz and contributors, GPL-3.0).
- [BepInEx](https://github.com/BepInEx/BepInEx) is included unmodified in the release zip under LGPL-2.1.
- FMDY is licensed under **GPL-3.0** - [LICENSE-GPL-3.0.txt](LICENSE-GPL-3.0.txt).

Football Manager is a trademark of Sports Interactive / SEGA. FMDY is an unofficial fan-made mod.
