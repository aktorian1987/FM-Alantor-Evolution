# Changelog

## 0.9.0-beta - first public beta

For **Football Manager 27 Steam 27.1.1** (Windows).

This is a beta: it has been played through long test careers, but not yet on many different PCs.
Please report problems in the GitHub issues with your `BepInEx\LogOutput.log`.

- Players rise or decline every second month based on form against expectation, in up to 15 leagues you choose.
- Season-end review in June; young players' potential can be raised or lowered after repeated strong or weak seasons.
- Form impact setting: **Standard** (default) or **Stronger**.
- In-game Ctrl+F9 panel with "Start in this career", league choice and manual update; Portal FMDY tab; season form on the player profile.
- Optional companion app, opened from Ctrl+F9 (no separate .NET install needed).
- Automatic save backup before the first change, verified writes, rollback when an older save is loaded,
  and a safe pause on unsupported FM versions.
- Drag-and-drop zip with BepInEx 6.0.0-be.793 included.

Known: the app is not code-signed, so Windows SmartScreen may warn the first time it is opened.
