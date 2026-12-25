# FM27: a club's attendance, rivals and income and expenditure by item

Notes behind the club profile's attendance, rivals and income and expenditure (#294, #295, #297). RootTourist found all
three on the Windows Steam build 26797085 (FM 27.1.1) with a memory dump and the in-game editor; they were read again
on the Windows Game Pass build 0.9.2562.0 (the same FM 27.1.1), on a save of June 2032, against the game's own pages.
The offsets are in `profiles/fm27/layout.toml` (`[club]` and `[club_finance]`), the code in
`crates/fmlibre-core/src/clubs.rs`.

## Attendance

The club points at a record as a team container does (`[club] attendance_record`, `+0xB0`), the same record a national
team's container points at (`[national] container_record`): its `u32` attendance, least and most attendance at `+0x68`,
`+0x6C` and `+0x70`, the three fields the in-game editor shows under Club Details (0 to 1,000,000 each).

| Club | Attendance | Least | Most |
| --- | --- | --- | --- |
| Arsenal | 63,219 | 45,000 | 95,000 |
| Empoli | 10,614 | 7,300 | 16,210 |
| Bradford City | 15,682 | 3,000 | 25,555 |

RootTourist saw the game change them itself only around the end of a season and in the summer, and the most attendance
weigh more than the stadium's capacity on the gate receipts. Arsenal's most attendance written from 95,000 to 120,000
held through a day of the game (13 to 14 June 2032) and was put back. The editor takes the record only where it starts
as the game's own do, a list of pointers or three zeros, as it does a national team's.

## Rivals

On Game Pass the list is in the club object itself: `+0x48`, a `(begin, end, capacity)` of 16-byte entries laid out as a
person's relations (`[relation]`), to clubs, people and competitions. (RootTourist read it through `club + 0x170` and
`+ 0x1B8`; a club object is 0x170 bytes long, so that path leads to the same kind of list in the next club's object.) Its
rivals are the entries for a club (kind 1) of relation 5, whose value (`+0x0C`) is the strength of the rivalry, 1 to
100. The lists are not symmetric: Leeds lists Bradford City at 50, Bradford City lists Leeds at 90.

| Club | Its rivals, by strength |
| --- | --- |
| Bradford City | Huddersfield Town 100, Leeds United 90, Doncaster Rovers 75, Rotherham United 60, Barnsley 50, Sheffield Wednesday 50, Sheffield United 45, Burnley 40, Harrogate Town 35, Carlisle United 35, Bradford (Park Avenue) 15 |
| Arsenal | Tottenham Hotspur 100, Chelsea 85, Manchester United 80, Liverpool 80, West Ham United 60 |
| Empoli | Fiorentina 75, Brescia, Lucchese, Pisa, Siena 50, nine more at 45, Livorno 15 |

The game's Club Info page lists them under Rivalries: Arsenal's Rivalries are Tottenham and Chelsea ("Fierce"), its Other
Rivals Manchester United, West Ham and Liverpool ("Other"); Empoli has no Rivalries, and Fiorentina, Lucchese, Pisa,
Siena and Brescia as Other Rivals. So the page shows 50 and up, and calls 85 and up fierce (the strengths are multiples
of 5, so between 80 and 85 nothing is in doubt). Its Derbies (Arsenal against Tottenham, "North London"; Empoli against
Fiorentina, "Arno") come from elsewhere.

Not known: `+0x08` holds 1 or 2 (1 for Empoli's Tuscan rivals and Bradford's Yorkshire ones, 2 for the others: perhaps
local against national), `+0x0D` 79 or 0. The same list holds people (kind 3, relations 1 and 2) and competitions (kind
4, relation 29). For a player's favoured club (relation 3), RootTourist reads the byte after the value as the reason
the Personal tab gives (78 "As a fan", 0 "As a player"); the editor does not show favoured clubs.

## Income and expenditure by item

The full finance record (`db::CLUB_FINANCE`) keeps four blocks of `0x118` bytes, for this month (`+0x278`), last month
(`+0x390`), this season (`+0x4A8`) and last season (`+0x5C0`), every value an `i32` in pounds. In a block the
expenditure is `+0x00` to `+0x98` and the income `+0x9C` to `+0xE0`; each sums to the total of the game's Finances >
Expenditure or Income page. The rows are those of RootTourist's table, as `FINANCE_ITEMS` in `clubs.rs` lists them
(tax is the sum of `+0x34`, `+0x38`, `+0x40` and `+0x64`). The blocks of this month and this season carry three lists
after `+0xE4`.

Empoli's income this month on Game Pass, 3,102,423 pounds in memory, is the 3,611,534 euros of its Income page at the
save's rate (1.1641), row by row: TV revenue 504,175 (586,911 euros), merchandising 16,109 (18,753), interest 5,076
(5,909), players sold 736 (857, which the page leaves out of its turnover).

The places no row is known for yet hold amounts at some clubs: `+0x04` among the expenditure (Arsenal, Bradford), `+0xAC`
and `+0xC0` among the income (Arsenal). The game's unnamed rows are League Fines, Dividends, Loan Repayments and Interest
and Affiliate Club under expenditure, Investments, Fund Raising and Affiliate Club under income; the editor shows what is
at those places as one "other items" row, so each side still adds up to the page's total.

## On the Mac

The three are laid out as on Windows. Read on Steam build 26797085 (Apple silicon, the Arsenal save of 18 July 2027),
with nothing written:

- Arsenal's attendance record reads 62,473, the least 45,000 and the most 95,000.
- Its relations list holds 38 entries, five of them rivals: Tottenham Hotspur 100, Manchester United 90, Chelsea 85,
  Liverpool 75 and West Ham United 60.
- Its four blocks hold what a season and its months make: this season's season tickets, 68,114,928 pounds, are this
  month's 171,677 and last month's 67,943,251 together, and its sponsorship is last month's; last season's TV revenue
  is 125,574,245 and its prize money 147,116,458.

## Not done

- A rivalry's strength and a club's derbies are read only.
