# FM27: transfer windows

Notes for #313, which asks for an option to open the transfer window at any time, so that players can be bought and sold
in the game itself all year (the editor's Transfer dialog already moves, arranges and loans players on any day). Read on
the Windows Game Pass build 0.9.2562.0 (FM 27.1.1), on a save of June 2032 whose human manager runs Empoli, with the
probe and a few research commands (`nation-rules <competition> --key trwi`, a raw write with undo); nothing here is in
the editor yet.

## In short

The windows are data: each nation's rules list them, as a day and month to open and to close, for a range of its
division levels. From those the game makes a calendar of the days each window opens and closes, two seasons ahead. The
game shows whether the human manager's club is in a window on the Recruitment overview ("Transfer Window: Closed / Open").
Changing the dates in either place did not open Italy's window in the running game, so where the game keeps the state
"open" is not known yet, and nothing was built.

## The windows in a nation's rules

The record all the rule files of a nation make together (the container of its men's teams `+0x570`, see
`fm27-league-rules.md`) holds `trwi` (`transfer_windows`), a list of records, one per window:

| Key | What it holds |
| --- | --- |
| `stdt`, `endt` | the first and last day, each a record of `dyom` (day of the month), `mont` and `year` (2000 or 2001, the season's first or second year), `dyow` empty |
| `hidl`, `lwdl` | the highest and lowest division level the window is for (0 is the top division) |
| `wnty` | the kind of window: 1 (or missing) a window for transfers, 9 one for players without a club |
| `sdfd`, `edfd` | where a window takes its first and last day from a competition's own fixture dates instead: the competition, and the date's two keys (England's summer window: the Premier League's `summ` `open` and `summ` `clos`) |
| `wnCT` | the time it closes, 2000 to 2300 |
| `snst`, `snen`, `snrd`, `Ufss`, `WdDa`, `WbDl`, `WcSu` | flags, not looked into |
| `desc`, `id`, `styr` | a name ("EFL Summer Window", `summ`, `wint`, `free`, `Win1`) and the first year it is good for |

England has four: the summer window (15 June to 1 September, levels 0 to 3, from the Premier League's dates), two
January windows (1 January to 1 February, level 0, and levels 1 to 3) and one for its non-league levels 4 and 5 (14
June to 29 March). Italy has four: summer (29 June to 1 September), winter (28 December to 1 February) and two for
players without a club (29 June to 13 December, 2 January to 24 February). A competition's own record (`ACTUAL_COMP
+0x38`) keeps its named dates in `fxds`: the Premier League's `summ open` is 15 June, `summ clos` 1 September at 23:00,
`tran wind` 31 August.

## The calendar the game makes of them

The game keeps the days the windows open and close as entries of 16 bytes, near one another in one block of memory
(559 entries for 55 rule groups on this save):

| Offset | Type | What it holds |
| --- | --- | --- |
| `+0x00` | `u16`, `u16` | the day of the year and the year, as the game keeps a date |
| `+0x04` | `u16` | the time, 1700 to 2400 |
| `+0x06` | `u8` | 0 the window opens, 1 it closes (2 and 3 at a few rule groups, not looked into) |
| `+0x07` | `u8` | the window: its place in the nation's `trwi` plus a base that differs between rule groups (England's are 6 to 9, Italy's 4 to 7) |
| `+0x08` | pointer | the rule group of the competitions the window is for (`ACTUAL_COMP +0x370`, `fm27-league-rules.md`; a list of 90 of them is kept by `GAME_RULE_GROUP_MANAGER`) |

Each window has its days for this season and the next: Italy's summer window opens on 29 June 2032 at 23:00 and closes on
1 September 2032 at 20:00, then 29 June and 1 September 2033. The entries stay after their day has passed. A rule group
keeps a `u32` at `+0x46C` that changed (`0x402` to `0x4402`) on the day Northern Ireland's window for players without a
club opened, but it did not follow the other windows that opened or were open on the same days, so it is not the state.

## What was tried

On the Game Pass save above, with the Recruitment overview of the human manager's club (Empoli, in Italy) as the
witness, which read "Closed" throughout, and each change written back afterwards:

1. Italy's summer window opening in the calendar moved from 29 June to the day before the game's date: no change, the
   page opened again.
2. The same opening moved to the game's date at 23:00, then a day of the game played (Continue): no change, and the rule
   group's `+0x46C` stayed as it was.
3. The first day of Italy's summer window in the nation's record (`stdt`, `dyom` 29 to 1): no change on the page, nor
   after a day of the game.

4. A comparison around a real opening, England's summer window on 15 June 2032 (17:00), of the rule group of the
   Premier League, its 19 competitions, England's nation and container and Arsenal's club and info records, from 14 to
   17 June: the nation's `u32` at `+0xE0` went from 2 to 4 (Italy's, closed, 1; Spain's 10), competitions'
   `+0x4C8`/`+0x4CC` changed (counters or amounts), one competition's `+0xB8` got a date, the container grew a list.
   Italy's `+0xE0` written from 1 to 4 did not open its page either, so it is not the state, or not alone.

## How the game asks

The code was read from the running game's memory (game_plugin.dll, Game Pass 0.9.2562.0) and disassembled with
`dumpbin /disasm`, the bytes wrapped in a small COFF object. The rule `CLUB_IS_IN_TRANSFER_WINDOW` (vtable
`+0x4a7c428`, its test at `+0x3a0b500`) takes the club's first team (the club's `teams` list, `+0x18`):

- a team whose byte `+0x2F` is not 0 counts as in a window, at once: that byte is 1 at national teams (Italy's,
  England's, France's senior teams) and 0 at clubs' teams, so a national team is always in a window;
- otherwise the team's club (`+0x30`) and its league (`+0x50`, a `db::COMP`; one whose `+0xB0` is null, not played,
  counts as in a window too) go to `+0x10a4f90`, which takes the league's nation (`db::COMP +0x60`), that nation's
  container (`+0x108`, or `+0x110` for a women's league by the competition's byte `+0xF9`), and through a manager
  of the game's (a static at `+0x5400690`) the object the container's `+0x170` leads to: `+0x120`, then a pointer by
  the container's byte `+0xB9` at `+0x38`, then `+0x1E0` (the nation's rules as played, as for squad rules) and its
  `+0x78`. `+0x1664db0` works the window out from that, the club, the league and the day (`+0x165bc30` finds the
  window and its days), and writes a byte that says whether the club is out of a window.

So the state is worked out each time it is asked, from the nation's rules as played (their `+0x78`, not looked into
yet), and not kept. That is why changing the calendar or the rule files' records changed nothing: the rules as played
are made from the records when a save is loaded. A test that wrote 1 into a team's `+0x2F` (Empoli's senior team)
**stopped the game** ("Application Error") at the next page it built: it made a club's team pass for a national team,
and must never be written.

`+0x165bc30` returns "in a window" at once in one more case: when a game-wide rule is off, a byte among the game
plugin's statics (`+0x53f67d4`, 1 on the save, read by the virtual function at `+0xD0` of the game's rules object that
the static at `+0x5400690` points at). Written to 0 (through the editor's guarded write of statics) on 14 June 2032,
the Recruitment overview's **Transfer Window** tile still read "Closed" for Empoli after the page was built again (the
game keeps what it built for a page during the day). Written to 0 again on 24 June and the game moved on a day, the tile
read "Restricted, -100 days left", with no deal: the window is worked out as open, but with the defaults it starts from
(1 January 1900) as its days. The byte was put back. So it is a switch the game asks, not one that opens a window as a
club's own window opens. The object the rules as
played point at from `+0x78` holds only lists of pointers (at its `+0x78`, `+0x90`, `+0xA8`, `+0xC0` and `+0xF0`), and
`+0x165bc30` is several kilobytes long: where a window's days sit in it was not read.

## Status: blocked (#313, 8 December 2026)

Opening a club's transfer window on any day is not built, and is blocked until the game's own state of a window is
found. What was tried, above: the window dates in the nation's rules and the calendar made from them (no effect in a
running game), the code that answers whether a club is in a window (read from the game), a team's `+0x2F` (the national
team flag: writing it stopped the game) and the game-wide rule the window code asks (the Recruitment overview then
read "Restricted, -100 days left", no window of the club's own). What would unblock it: the window's days in the lists
the nation's rules as played hold from `+0x78` (decoding `+0x165bc30`), or pages of a save compared just before and
after a nation's window opens. Meanwhile the editor's Transfer dialog moves a player on any day, now or for the next
day, which the game makes out of a window too: moves to Real Madrid and Bayern between 15 and 28 June 2032, before
Spain's and Germany's summer windows opened on 1 July (their `trwi`, and LaLiga's own `Win1` dates, read on the save).

## Not known yet

- Where the game keeps whether a nation's window is open today, or how it works it out (classes such as
  `CLUB_IS_IN_TRANSFER_WINDOW` and `PLAYERS_CLUB_IN_A_TRANSFER_WINDOW` ask it). A comparison of memory before and after a
  real opening (Italy's, on 29 June) would show what the game writes on that day.
- Whether the game makes its calendar again from the records at a load, or at the turn of a season, so that changed
  records would open the windows after a save and a load (the third try above with the file's own record, at
  `+0x588`, was not made).
- What the game does with a nation that has no window at all, which is what removing them for every nation would do.

## What a feature would take

"Remove transfer windows (all nations)", as #313 asks, would need the state found first, then a way to keep every
nation's window open that lasts: likely the records changed and the calendar made again, or the state held by the app
the way it holds a renamed stadium. It would also let the AI clubs trade all year, which #313 expects. Tests in the game:
a transfer agreed in the game on a day outside the window going through at once, the AI's transfers on such days, and a
save and a load.
