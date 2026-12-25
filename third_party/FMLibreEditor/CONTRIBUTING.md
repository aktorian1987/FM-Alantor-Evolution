# Contributing

Thanks for helping with FMLibreEditor! Everyone is welcome, whatever you know about Rust, React or
Football Manager's insides. If something here is unclear, that is a bug in this file: ask in
[Discussions](https://github.com/tozmoz/FMLibreEditor/discussions) and it gets fixed.

Please follow the [code of conduct](CODE_OF_CONDUCT.md).

## Ways to help

- **Report a bug or ask for a feature:** open an
  [issue](https://github.com/tozmoz/FMLibreEditor/issues/new/choose). For a bug, say which version
  of the app you use and where you run FM27 (Game Pass, Steam or macOS). If the app connects to
  the game, paste what Copy diagnostics, at the foot of its window, copies (versions later than
  0.5.0 have it). A screenshot helps a lot.
- **Ask a question or share an idea:**
  [Discussions](https://github.com/tozmoz/FMLibreEditor/discussions).
- **Test:** run the latest release on your storefront and say what works and what does not. A
  check on a platform the maintainer does not have is as useful as code.
- **Research:** where FM27 keeps a value, what a field means, how it changes in game. Open an
  issue with what you found and how you checked it (the build of the game, the save, what the
  game's screen shows). [docs/recon](docs/recon) holds what is known so far.
- **Code, translations and docs:** below.

## Your first pull request

1. Find an issue labelled
   [help wanted](https://github.com/tozmoz/FMLibreEditor/issues?q=is%3Aissue+is%3Aopen+label%3A%22help+wanted%22),
   or any open issue you would like to work on, and comment that you would like to take it. The maintainer assigns it to you, so nobody else
   starts the same work. For something without an issue, open one first when it is more than a
   small fix, so we can agree on the approach before you spend time on it.
2. Fork the repository and make a branch.
3. Build and run it: [docs/DEVELOPING.md](docs/DEVELOPING.md#building). For work on the interface
   you do not need the game: `npm install` and `npm run dev` in `app/` open the interface in a
   browser with made-up players (`app/src/dev/mock.ts`).
4. Open a pull request and keep its description short. Three things matter most:
   - what it changes, in a sentence or two;
   - the platform and game build you tried it on (macOS Steam 26797085, Apple silicon). Having
     only one platform is fine;
   - a screenshot, for anything you can see in the app.

   Anything longer (research, notes per build) goes at the end, in a `<details>` block if you
   like. A draft is fine if you want early feedback or are stuck: say what you are unsure about.

CI runs the checks on every pull request, on Windows and macOS. To run them yourself first:

```sh
cargo fmt --all
cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace
cd app && npm run build
```

The project moves quickly. If `main` changes under your pull request, the maintainer can help
with the merge; do not let that stop you.

## Translating

The interface's text lives in `app/src/i18n/`: `en.ts` is English, with a comment on what each
string is for; `tr.ts`, `es.ts`, `de.ts`, `fr.ts`, `id.ts`, `it.ts`, `ja.ts`, `ko.ts`, `pt-BR.ts`,
`pt-PT.ts`, `ru.ts` and `zh-CN.ts` are Turkish, Spanish, German, French, Indonesian, Italian,
Japanese, Korean, Brazilian Portuguese, European Portuguese, Russian and Simplified Chinese. The
reasons a player is unhappy, worded as the game words them, have a file per language in
`app/src/i18n/reasons/`. To add a language (Dutch, `nl`, in the examples):

1. Copy `en.ts` to a file named after the language's code (`nl.ts`) and translate the
   strings. Make its head and foot like those of `pt-BR.ts`: the dictionary named after the
   language and typed `Strings` (`export const nl: Strings = {`), `Strings` and `ErrorTexts`
   imported from `./en` instead of defined. Change the `en` the file uses for itself
   (`fieldName(en, …)`, `en.checks`) to the new name, and its `"en-GB"` number and date formats
   to the language's tag.
2. Copy `reasons/en.ts` to `reasons/nl.ts`, rename `REASONS_EN` to `REASONS_NL` and
   translate the sentences, keeping their keys. In `nl.ts`, import it instead of `REASONS_EN`
   and pass it to `reasonText` in `concernMotive`. If names take endings in the language, also
   write a name placer next to the sentences and pass it to `reasonText`, as `reasons/tr.ts`
   does with `placeNameTR`.
3. In `app/src/i18n/index.ts`, import the dictionary and add it to `LANGUAGES`, with the tag its
   dates and numbers are formatted by (`nl-NL`). `systemLocale` there picks the language from
   the system's: `nl-BE` finds `nl` by itself, but a language kept per region needs lines of its
   own, as Portuguese has (`pt` and `pt-BR` go to Brazilian Portuguese, the other `pt-…` to
   European Portuguese).
4. In `app/src/SettingsMenu.tsx`, add the language's flag to `FLAGS` and its name, in that
   language, to `LANGUAGES`.
5. In `app/src/ExportDialog.tsx`, add the language to the list that starts the CSV export on
   commas if it writes decimals with a point. The others start on semicolons.

The build checks that the dictionary has every key of `en.ts` and no others, and that the
language has a flag. It does not check:

- the lists `en.ts` types `Record<…>` or `Partial<…>` (error messages, squad statuses, the
  scouting reasons, what's new and others), or the sentences in `reasons/`: a missing one still
  builds;
- English left in the copy, such as `REASONS_EN` or an `"en-GB"` format;
- `systemLocale` in `index.ts` and the CSV list in `ExportDialog.tsx`.

`npm run dev` shows it in the browser; pick it from the settings menu. Fixing a word in an
existing translation is welcome too.

## Code that writes to the game

Every write to the game goes through the guarded patches described in
[docs/DEVELOPING.md](docs/DEVELOPING.md). A change that writes somewhere new should say how the
offset was found; a field needs two independent confirmations before it becomes writable.
Test such changes on an offline save you have backed up.

## License

By contributing you agree that your work is published under the project's
[GPL-3.0-or-later](LICENSE) license.
