# FM27: registering players for a competition at any date

Notes for #312, which asks for a way to register a player in a competition's squad outside the registration period (a
player signed after the deadline who cannot play until the next window). Read on the Windows Game Pass build
0.9.2562.0 (FM 27.1.1) with the probe; nothing here is in the editor yet.

## What the game has

The game itself has an action that allows a team container (a club, or a nation's container of national teams) to
register its squad at any time, beside one for squad numbers and one for licensed kits. Their classes, as `fmlibre-probe
types ANYTIME` and `types TEAM_CONTAINER_ALLOW` list them:

| Class | |
| --- | --- |
| `TEAM_CONTAINER_ALLOW_SQUAD_REGISTRATION_ANYTIME_ACTION` | vtable `game_plugin.dll+0x4a4bce8` on this build |
| `TEAM_CONTAINER_ALLOW_SQUAD_NUMBERS_ANYTIME_ACTION` | |
| `TEAM_CONTAINER_ALLOW_LICENSED_KITS_ACTION` | |
| `game_plugin::action_ui_handler_helper::…_ACTION_UI_HANDLER` (and `_SERVER`) | the screens' side of each |

They look like the game's editing actions: a function the registration action shares with others
(`game_plugin.dll+0xfd5630`) tests bit 0 of the byte at `+0x3FD` of an object it is given, perhaps the human manager's
block, where the editor finds No Sacking at `+0x3FC` (`unsackable` in `[staff]`). The switch itself most likely sits in
the club's (or container's) object as a flag that the game reads when a squad is registered. Where, is not
known: the action's code was not followed, as there is no disassembler in the toolchain here.

Related classes: `db::REGISTERED_PLAYERS_LIST_INFO`, `db::PLAYERS_ALLOWED_TO_BE_REGISTERED_INFO`,
`db::PLAYERS_NOT_ALLOWED_TO_BE_REREGISTERED_INFO`, `game_plugin::SQUAD_REGISTRATION_EDIT_SESSION_UI_HANDLER` (the
Registration screen), `PLAYER_IS_REGISTERED_TO_PLAY`, `PLAYER_REQUIRES_SQUAD_REGISTRATION`. The days UEFA's competitions
register squads by, and how many players by each, are in their set of fixture rules (`fm27-league-rules.md`,
"Competitions of no nation").

The action's type is 0x576D5235 (its vtable's second function returns it); the game's factories of actions and of
their screens test for it among other types at `+0x1ca82b`, `+0x1ccd42` and `+0x1d08e2` (read with `dumpbin` from the
running game's memory, as in `fm27-transfer-windows.md`). Its own functions at `+0x37e4520` and `+0x37e4760` build
what its screen shows (a text by key 0x9F8F2 and two values); the write it makes was not found in them.

Looked at again on 8 June 2032: the action's virtual functions are its destructor, its type (0x576D5235), `+0x37e4520`,
which only makes the confirmation text (key 0x9F8F2, with the two objects it names each written by their virtual
function at `+0xB0`), `+0x37e4760`, which returns an empty list kept in a static, and stubs that return 0 or -1. The
factory at `+0x1d2048` makes the action's `..._UI_HANDLER_SERVER` (vtable `+0x488d7e8`), whose functions are the
generic ones every action's handler shares. So the action does not write the flag itself: something generic runs it,
by its type, against the club or the national team's container. The rule `PLAYER_REQUIRES_SQUAD_REGISTRATION` (its
test at `+0x3a247a0`) reaches the competition through dynamic casts and virtual functions, not a field of the club, so
it does not show the flag's place either.

## Status: blocked (#312, 8 December 2026)

Registering players for a competition on any day is not built, and is blocked until the flag the game's own action
sets is found. What was tried: the action's code (its functions only make its confirmation text; the handler
that runs it is generic), the rule `PLAYER_REQUIRES_SQUAD_REGISTRATION` (it reaches the competition through dynamic
casts, not a field of the club) and `db::REGISTERED_PLAYERS_LIST_INFO` (18 objects, whose lists hold small internal
numbers, not players' UIDs). What would unblock it: a save where the game's in-game editor (the paid one, on Steam) set "allow squad
registration anytime" for a club, compared with the same save without it.

## How the flag could be found

- With a game in which the action can be used (it seems to need the game's own editing switched on for the manager): use
  it on one club, and compare that club's object, and the record it points at as a team container (`+0xB0`, see
  `fm27-club-details.md`), before and after (`fmlibre-probe dump <address> --len 0x200 --out before.bin`, the same
  after, and compare). A byte that changes there and nowhere else for another club is the flag.
- Or follow the action's code from its vtable to the write it makes into the container.

## What a feature would take

Once the flag is known: a switch in the club's profile (Allow registration at any time), written for the club only, as
the game's own action does, held by the app if the game does not keep it in the save. Tests in the game: a player signed
after the deadline registered on the club's Registration screen, and playing a match of that competition; a save and a
load. The squad numbers switch would come the same way.

The other route, writing a player into a competition's list of registered players directly, was not looked into: it
needs the lists found, and the game's checks on the day of a match would likely undo or refuse a player it did not
register itself.
