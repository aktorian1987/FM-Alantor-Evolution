# FM27: tactics and transfer value

Research for a scouting tab that suggests players for the human manager's tactic. Read on the Windows Steam build
26340721 (save of 15 August 2027, human club AC Monza, UID 1149), against what the game's screens showed.

## Transfer value

A player's transfer value is the `i32` at **`player +0x234`**, in pounds, next to the asking price (`+0x238`, `-1`
when not set). The game shows it in euros, at about 1.166 euros a pound, and as a range when the club's scouts do not
know the player fully: the range starts at the stored value.

| Player | Stored | Game |
| --- | --- | --- |
| Erling Haaland | 226,496,256 | €264M – €287M |
| Arda Güler | 148,461,582 | €173M – €213M |
| Rafael Pinto Pedrosa | 21,647,602 | €25M – €30M |
| Gustavo Varela | 7,428,563 | €8.6M – €11M |
| Ricardo Mangas | 3,562,563 | €2.5M – €5.4M |
| Andrea Colpani | 4,416,109 | €4.1M |
| Dany Mota | 3,367,850 | €3.1M |
| Semuel Pizzignacco | 6,355 | €2.5K – €12K |
| Lionel Messi | 300,000,000 | "Not for Sale" |

300,000,000 marks a player who is not for sale (Messi; Saka and Mbappé read it too). Colpani's and Mota's single
values sit below the conversion (0.80 of it): how the game rounds a fully known value is not worked out.

Read again for #316 on the Game Pass save of June 2032 (0.9.2562.0, the save's rate 1.1641 euros a pound), against the
Transfer Value of the human manager's scout reports and one of his own players' profile, the range does not always
start at the stored value: it holds it, but where depends on what the scouts know.

| Player | Stored, in euros | Game |
| --- | --- | --- |
| Alessandro Renzi | €1.84M | €1.8M – €3.7M |
| Aleksandar Aćimović | €0.66M | €650K – €1.4M |
| Stiven Shpendi (the human manager's own) | €3.13M | €1.7M – €3.6M |
| Claudio Valli | €0.34M | €95K – €950K |
| Stephen Shehu | €3.17M | €240K – €6M |
| Alex Matos | €2.66M | €275K – €2.7M |
| Antoine Hainaut | €1.60M | €2.8M |

So the pages show the scouts' estimate, a range that holds the stored value for six of the seven, and one figure that
can be off (Hainaut, no asking price set). The stored value is the game's own; the player list's Value column (#316)
shows it.

`-1` is a player the game has never valued (#117): in two of RootTourist's saves only players with no club and no
contract hold it, all of 15 to 18 (453 of 32,794 players, and 38 of 125,533), and the game shows such a player's value
as £0 (Lora Ngoma, 15, a free agent). Other free agents mostly hold 0. heval99's save has 4,257 of them among 169,023
players, 16.2 years old on average; the Game Pass save of 12 January 2028 has 429 among 10,798, 16.4 on average, the
three looked up without a club. The editor takes a negative value as not known. When a transfer is agreed the game
sets the value to what the buyer pays (see `fm27-transfer-offers.md`).

**On the Mac** (Steam build 26340721, Apple silicon) the value sits 8 bytes earlier, at **`player +0x22C`**, like the
player's other own fields, right before the asking price (`+0x230`). On a save of 4 July 2027, 1,017 players
read 300,000,000 (Lamine Yamal, Alexia Putellas), Phil Foden 144,244,816, Cole Palmer 154,739,659 and Florian Wirtz
122,385,266. 335 players read `-1`, nearly all from that summer's youth intake (16 on average): the game has not
valued them yet.

## Where a club's tactic is

The match engine's selections (`simatch::PREPARED_TACTICS_CREATOR_ARRAY`, see `fm27-transfers.md`) keep a list at
`+0x08` whose entry points at the **tactic block**. When the manager leaves the tactics screen after a change, the
game writes the block, or builds a new one and points the selection at it; until then the tactics screen works on
its own copy, which it frees afterwards. Monza's two selections each pointed at an up-to-date block; a block an
older selection had pointed at stayed in memory with the old roles.

The same block layout holds every club's tactic: the game's ready-made "Positive 4-3-3 DM Wide - Control Possession"
was in memory 39 times with Monza's exact eleven slots.

| Offset | Field |
| --- | --- |
| `+0x000` | 11 records of 16 bytes, one per slot, and a 12th at `+0xB0`: they follow the style template, not the roles (team and player instruction settings, not decoded) |
| `+0x0E0` | 10 bytes of flags that change with the template |
| `+0x100` | `u32` style tag, as text backwards: `CONT` (Control Possession), `TIKI` (Tiki-Taka), `DIRE` (Direct) |
| `+0x148` | 11 in-possession slot entries, `0x48` bytes each (their role masks at `+0x158`, `+0x1A0`, …) |
| `+0x468` | 11 out-of-possession slot entries, `0x48` bytes each (role masks from `+0x478`) |
| `+0x798` | `1b`, then at `+0x79C` the pairing: eleven bytes, for each in-possession slot the out-of-possession slot of the same place |
| `+0x7D0` | a second copy of the records and entries (its slot entries changed with the first) |

A slot entry: `+0x00` and `+0x08` zero, **`+0x10` `u64` role mask**, `+0x18` a `u64` mask that changes with the
template (not the position), `+0x20` a list `(begin, end, capacity)` of 24-byte items that changes with the role (its
instruction options), `+0x38` `1`. The last slot's entry stops after its role mask. The slots are in the order of
the selection's person ids and of the game's tactic table (goalkeeper first).

### Role masks

Every role mask holds two bits: one of bits 21, 22 and 23, and one other that names the role. The in-possession and
out-of-possession roles are numbered apart. Read on Monza's tactic in three rounds (4-3-3 twice, then 5-2-2-1); the
names are the game's English abbreviations.

In possession (bit / bit 21–23):

| Bit | Role | Bit | Role | Bit | Role | Bit | Role |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 / 21 | CB | 11 / 23 | CFD | 27 / 23 | IF | 46 / 22 | BBP |
| 2 / 22 | FB | 12 / 22 | BGK | 29 / 21 | NCB | 48 / 22 | WCM |
| 3 / 22 | WB | 14 / 21 | ACB | 35 / 21 | HB | 52 / 21 | IFB |
| 4 / 21 | DM | 16 / 22 | BBM | 38 / 23 | AWB | 53 / 21 | NGK |
| 7 / 22 | W | 17 / 23 | AP | 43 / 22 | PW | 54 / 23 | OCB |
| 9 / 23 | AM | 19 / 23 | P | 44 / 21 | IWB | 55 / 22 | PWB |
| 10 / 23 | DLF | 24 / 21 | BCB | 45 / 23 | WFD | 56 / 23 | CHM |

Out of possession:

| Bit | Role | Bit | Role | Bit | Role | Bit | Role |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 / 23 | SK | 9 / 21 | FB | 16 / 21 | DDM | 32 / 23 | OAM |
| 2 / 21 | LHK | 10 / 22 | PFB | 17 / 22 | PDM | 38 / 22 | W |
| 3 / 21 | CB | 11 / 21 | HFB | 20 / 22 | CM | 39 / 21 | TW |
| 4 / 21 | SCB | 12 / 21 | WB | 27 / 23 | PCM | 40 / 23 | IOW |
| 5 / 21 | CCB | 14 / 21 | HWB | 28 / 21 | SCM | 42 / 22 | CFD |
| 6 / 21 | WCB | 15 / 21 | DM | | | 43 / 21 | TCF |
| | | | | | | 44 / 23 | OCF |

The out-of-possession roles run in pitch order (goalkeepers, centre-backs, full-backs, wing-backs, defensive
midfielders, midfielders, attacking midfielders, wingers, forwards), which leaves the gaps for the roles not seen
yet. A role seen in two slots or moved between slots kept its mask (PFB, PCM, TW, OAM, CB).

**On Game Pass** (0.9.2409.0, save of 17 September 2026, human club Manchester United) the block reads the same:
three selections pointed at copies of one Gegenpress block (`GEGE`), whose eleven slots came out as BGK / SK, WB / FB,
BCB / CB, CB / CB, FB / FB, AM / ?, DM / DM, ? / PDM, ? / ?, IF / ?, CFD / CFD with Lammens, Dalot, Yoro, Martínez,
Shaw, Güler, Tielemans, Baleba, Mbeumo, Rashford and Šeško in them. Four masks there were not named:
in possession `0x408000` (bit 15 / 22) and `0x2000000400000` (bit 49 / 22), out of possession `0x40400000`
(bit 30 / 22) and `0x800400000` (bit 35 / 22, in two slots), the last since read as WM (see below).

**Five more roles** (Steam Windows build 26797085, read by RootTourist on the tactics screen, see the pull request
#268), two of them among the four above:

| Phase | Mask | Bit | Role | Screen |
| --- | --- | --- | --- | --- |
| In possession | `0x408000` | 15 / 22 | Deep-Lying Playmaker | DLP |
| In possession | `0x2000000400000` | 49 / 22 | Inside Winger | IW |
| In possession | `0x80800000` | 31 / 23 | Channel Forward | CHF |
| Out of possession | `0x280000` | 19 / 21 | Wide Covering Defensive Midfielder | WDM |
| Out of possession | `0x20000800000` | 41 / 23 | Wide Outlet Winger | WOW |

The names are the game's own, and so are the ones the interface shows in its other languages (from `languages.fmf`).
Their attribute weights are the editor's, as for the other roles.

**Seventeen more roles** (Steam Windows build 26797085, read by RootTourist: roles set on the tactics screen, the screen
left, then the probe's `scout --tactics` run, see the issue #265). With them every role the game offers has a mask, 78 in
all, 40 with the ball and 38 without it. The same mask can name a role in each phase (`0x20000800000` is Second Striker
with the ball and Wide Outlet Winger without it), so the phases are asked apart. None of the 17 clashes with another
mask of its phase.

| Phase | Mask | Bit | Role | Key |
| --- | --- | --- | --- | --- |
| In possession | `0x400040` | 6 / 22 | Wide Midfielder | `wm` |
| In possession | `0x840000` | 18 / 23 | Target Forward | `tf` |
| In possession | `0x10000800000` | 40 / 23 | False Nine | `fn` |
| In possession | `0x20000800000` | 41 / 23 | Second Striker | `ss` |
| In possession | `0x100800000` | 32 / 23 | Free Role | `fr` |
| In possession | `0x200000000400000` | 57 / 22 | Midfield Playmaker | `mp` |
| In possession | `0x8000000200000` | 51 / 21 | Wide Centre-Back (back three) | `wcb` |
| Out of possession | `0x1000200000` | 36 / 21 | Tracking Wide Midfielder | `twm` |
| Out of possession | `0x2000800000` | 37 / 23 | Wide Outlet Wide Midfielder | `wowm` |
| Out of possession | `0x20400000` | 29 / 22 | Wide Covering Central Midfielder | `wccm` |
| Out of possession | `0x240000` | 18 / 21 | Screening Defensive Midfielder | `sdm` |
| Out of possession | `0x200000800000` | 45 / 23 | Splitting Outlet Centre Forward (new in FM27) | `socf` |
| Out of possession | `0x40400000` | 30 / 22 | Attacking Midfielder | `am` |
| Out of possession | `0x80200000` | 31 / 21 | Tracking Attacking Midfielder | `tam` |
| Out of possession | `0x402000` | 13 / 22 | Pressing Wing-Back | `prwb` |
| Out of possession | `0x200080` | 7 / 21 | Stopping Wide Centre-Back | `swcb` |
| Out of possession | `0x200100` | 8 / 21 | Covering Wide Centre-Back | `cwcb` |

The keys of these roles are the editor's own; the game's abbreviations are not known. Their attribute lists are the
key attributes the game shows for the role in the role picker, with no others.

**On the Mac** (Steam build 26340721, Apple silicon, a save of 4 July 2027) the block is laid out alike up
to the style tag (`+0x100`, `VERT` here), but the slot entries sit 8 bytes later: the in-possession role masks from
`+0x160`, the out-of-possession ones from `+0x480`, `0x48` apart. Each of the manager's three selections pointed at
two blocks of `0x800` bytes, one after the other (`+0x104` read `03 04` in the first and `03 05` in the second). The
second matched the eleven of the selection: BGK Raya, NCB Konsa, BCB Saliba and Gabriel, CFD Haaland, DM Guimarães,
PW Saka, AM Ødegaard, W Musiala, DLF Kane. The first held other roles (IWB, IFB, AP, WFD). Which block the game plays
was not checked against the tactics screen, so the Mac layout got no `[tactic]` section then.

**On the Mac** (Steam build 26797085, Apple silicon) the manager's selections gave seven copies of one 4-3-3 DM Wide
(`VERT`). The block a selection plays is the one indexed by the byte after its list, and
`profiles/fm27/layout-macos.toml` now has the `[tactic]` offsets that read it. Two masks were named on the tactics
screen: in possession `0x400020` (bit 5 / 22) is CM, out of possession `0x800400000` (bit 35 / 22) is WM. The plain
GK was the one selected on the screen in both phases (bit 0 / 21 in possession, 0 / 22 out of it). The goalkeeper's
list there has three roles a phase: GK, ball-playing and no-nonsense in possession; GK, sweeper and line-holding out
of it. The whole tactic read matched the tactics screen: the eleven places, both roles of each and the players in ten of
them. The eleventh is held by a player away on loan, whom the screen still names, faded: he is not in the club's squad
as the editor reads it, so the place comes out with no player. On the Mac the probe's `scout --tactics` reads the
tactics; the Scouting tab does not use them yet.

**Positions and pairing on Windows** (Steam build 26797085, read by RootTourist, see the pull request #268). The
records are laid out as on the Mac, 8 bytes earlier: they start at `+0x118` and `+0x438`, with the position's mask at
`+0x00` and the role's at `+0x40`, which is the byte read before. The pairing is at `+0x79C`. With a 4-2-3-1 and a
4-3-3 both matched the tactics screen in both phases; slot for slot, the 4-3-3's defensive midfielder came out with the
role of a centre forward without the ball. With the 4-3-3 in use, reading the first block of the list still gave the
4-2-3-1. Not read on Game Pass or Epic.

### Not found yet

- The meaning of bits 21–23 and of the second mask.

## How it was found

The probe gained `dump --out FILE` (raw bytes) and `pages OUT [--against OLD]`, which hashes every 4 KiB page of the
game's memory (5.4 GB in 2.5 s) and saves the pages that changed. Hashing every five seconds while the manager changed
one role back and forth (in-possession full-back to inverted full-back and back, leaving the screen each time) gave
the moments of the edits, and the ready-made tactic's copies gave the block layout. Each witness round then changed
the roles of one phase, left the screen and read the block.
