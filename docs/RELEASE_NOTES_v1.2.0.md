# v1.2.0 — Evolution & Discovery (release candidate)

- Filter players by multiple criteria, drill down from Global Analysis and confirm bulk exclusions. Compare current, proposed and effective PA.
- Explore six Player Discovery categories. Review individual contributions, protective balance and available season performance in Evolution Insights.
- Use Simplified Chinese alongside English and Turkish, or add an external JSON locale. Thanks to WhiskyC88525 for the original Simplified Chinese contribution.
- The PA-only algorithm remains `fmde_v2.2` from v1.1.0. The elite PA and synthetic rating audits are documented separately. Historical CA/PA series remain unavailable.

### Candidate scope

Extract the entire Windows x64 folder and run FMAE.exe. Back up the career inside FM27 before applying any changes. Only the confirmed apply step writes PA. CA and player attributes stay untouched.

Epic Games FM27 27.2.0 and 27.2.1 have verified live read and PA write support. Steam and Game Pass 27.2.1 remain experimental. Real write validation is pending on both.

The [research summary](EVOLUTION_COMPATIBILITY_RESEARCH.md) covers two independent careers. Long-term elite PA inflation remains under investigation. No third-party Match Rating mod was tested. Synthetic global shifts left proposals unchanged in the tested career, while changes to rating spread or specific player groups could alter outcomes.

### Rebuilding from matching source

Use Windows x64 and CPython 3.12.0. The candidate uses PyInstaller 6.22.3, pyinstaller-hooks-contrib 2026.11, PySide6 and Shiboken6 6.12.1, backports.zstd 1.9.0 and vendored fmsave 0.18.5. Keep the source tree layout including third_party profiles, notices and fmsave/src. From the source root run `python build_exe.py` in the prepared environment with a clean output directory. The script uses the application version for the portable directory and Windows version fields. ZIP the resulting FMAE folder as a unit.
