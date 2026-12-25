# FM27's own pictures

Observed on 28 November 2026 with the Steam install on macOS (build 26797085, 27.1.1), from the files alone: the
game was not touched. The editor reads these pictures where the user's graphics packs have none (`game_pictures.rs`,
`unity.rs`, `addressables.rs`; `fmlibre-probe game-pictures` makes every one of them and counts what fails).

The pictures are content the game licenses: the editor reads them from the game's folder when it shows one and keeps
them in memory only. It never writes them to disk, and the probe does not either.

## Where they are

- `fm.app/Contents/Resources/Data/StreamingAssets/AddrData/` on macOS. On Windows, Unity keeps the same folder in
  `fm_Data\StreamingAssets\AddrData\` beside `fm.exe` (Steam and Game Pass; not checked yet).
- 230 UnityFS bundles, 1.7 GB in all: Unity `6000.3.18f1`, format version 8, blocks of LZ4HC, the block information at
  the start and LZ4 too, the blocks padded to 16 bytes (flags `0x243`).
- `catalog_info.bin` (5.6 MB): the Addressables 2.7.0 content catalog of these bundles, in its binary form. The game's
  other bundles (`aa/StandaloneOSX`, 3D models, stadiums, scenes) have a catalog of their own (`aa/catalog.bin`).

## The catalog

One buffer that everything points into by offset:

- Header: magic `0x0DE38942`, version 2, then the offsets of the keys, the catalog's id, the two providers, the
  objects to set up first and the build hash.
- A block of data (an array, a string) has its size in bytes in the four bytes before it.
- A string offset with bit 31 set is UTF-16, otherwise ASCII. One with bit 30 set is a list of parts: each node is
  (part, previous node), the last part first, so that strings with the same start share their nodes. The parts are
  joined by `_` for keys (the separator is stored with the key), `/` for internal ids and `.` for type names.
- Keys: pairs (key, its locations). A key is (type, value); a `System.String` value is (string, separator).
- A location is seven words: primary key, internal id, provider, dependencies, their hash, extra data, type. For a
  picture, the internal id is the asset's GUID and the first dependency is the bundle, e.g.
  `{E3C4B39D6D5013477C98CD58236FED45}\club-eng_pl_assets_all.bundle` (the braces stand for a path the game fills
  in). The GUID is the asset's name in the bundle's `AssetBundle` object (`m_Container`).

38,620 keys. The ones with pictures are named by the UIDs the editor already reads:

| Key | Count | Bundles | What it is |
|---|---|---|---|
| `club_<uid>` | 900 | `club-<league>` | Texture2D, 512×512 BC7 with 10 mipmap levels, named after the club (`spurs`); Tottenham is `club_728` |
| `person_<uid>` | 16,049 | `players-<league>` | Texture2D, 256×256 BC7, 9 levels, and a Sprite on it that keeps 250×250: photos of real players, cut out |
| `nation_logo_<uid>` | 237 | `flag-<continent>` | Sprite in a SpriteAtlas (DXT5, one level), 256×160 or 128×80: the rounded flag the game shows beside a name |
| `nation_flag_<uid>` | 237 | `pitchflags-<continent>` | Sprite, 512×320, in an atlas: the plain flag for the pitch |
| `comp_<uid>` | 75 | `comp-<league>` | Texture2D, 512×512 BC7; the Champions League is `comp_1301394` |
| `kit2d_<uid>_home`, `_away`, `_third` | 2,051 | `kits2d-<league>` | 1024×1024 DXT5Crunched; sponsors and makers are separate (`liverpool/adidas`) |
| `portrait_<male/female>-a-b-c-d-e` | 14,956 | `portraits` | 128×128 DXT5Crunched faces, picked for the other people by their looks |

Bundles of pictures come per league: `arg`, `aus` (and `aus_w`), `bel`, `can`, `cro`, `cze`, `den` (`den_w`),
`eng_pl`, `eng_efl`, `eng_nl`, `eng_w`, `fra` (`fra_w`), `ger_bl`, `ger_3.l`, `ger_w`, `ita_a` (logos only),
`ita_b`, `ita_w`, `jpn` (`jpn_w`), `kor`, `ksa`, `lat`, `lit`, `mex` (`mex_w`), `ned_e`, `ned_kk`, `nir`, `pol`, `por`,
`sco`, `swe_w`, `uae`, `usa` (`usa_w`), `wal` (`wal_w`). There is none for Spain or Turkey.

The badges of other clubs (`club-default`, 23) and their kits (`kits2d-default`, 58) are masks whose red, green and
blue the game replaces with the club's colours.

## The serialized files

- Version 22, little-endian, with type trees: the editor reads every object through its tree, so a change of layout
  in a later Unity does not break it. Their nodes name types and fields by Unity's common strings, all of which
  `unity.rs` knows.
- Texture2D in this Unity has neither `m_ForcedFallbackFormat` nor `m_DownscaleFallback`: `m_Name`,
  `m_IsAlphaChannelOptional`, `m_Width`, `m_Height`, `m_CompleteImageSize`, `m_MipsStripped`, `m_TextureFormat`
  (25 BC7, 12 DXT5, 29 DXT5Crunched), … The pixels are in the `.resS` file next to it (`m_StreamData`), the bottom
  row first.
- A sprite in an atlas has `m_SpriteAtlas` set and its `m_RenderDataKey` finds its place in the atlas's
  `m_RenderDataMap` (texture and `textureRect`). The flags' `settingsRaw` is 1: packed, not turned.

## What it costs

On an Apple silicon Mac, the catalog reads in about 20 ms. Making every picture once (17,261) took 5.8 s, a third of
a millisecond each, bundles opened along the way included. The editor makes them at 120 to 128 pixels (a mipmap level,
or a flag halved), 2 to 30 KB as PNG, and keeps the last 512 it made.

## Not used

- Kits: crunched textures, with the sponsor's and the maker's logos laid on, and nowhere in the editor to show one.
- The look-alike portraits: the game picks one by the person's looks, by a rule not looked into.
- The badges and kits of clubs without a licence, which need the club's template and colours.
