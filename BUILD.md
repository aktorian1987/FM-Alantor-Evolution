# Building FMAE v1.2.0 on Windows x64

Start with CPython 3.12.0 x64 from python.org including LICENSE.txt. In the extracted source root use PowerShell.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe build_exe.py
```

Use a fresh output directory. The result is dist/FMAE_v1.2.0/FMAE. The accepted Windows package predates the source gallery and guide refresh. For a new distribution with the expanded README, copy the full docs/screenshots directory into the output docs/screenshots directory after building. The application and build script are unchanged. No game installation or save is required to build.

The build collects the included fmsave 0.18.5 source directly via its src directory. It requires Python 3.12 or newer and backports.zstd on Python below 3.14. Optional dataframe packages are unused. The profile directory is bundled as a unit. See [component notices](THIRD_PARTY_NOTICES.md) and [release notes](docs/RELEASE_NOTES_v1.2.0.md).

## Matching shared library sources

Keep these equivalent sources accessible alongside the binary. Checksums are from Qt's published SHA-256 files. PySide and Shiboken share the pyside-setup archive.

- [qtbase-everywhere-src-6.12.1.tar.xz](https://download.qt.io/archive/qt/6.12/6.12.1/submodules/qtbase-everywhere-src-6.12.1.tar.xz) SHA-256 `cd837bb9fd631e20439a04eaa0c2f252f19ad92fdf5adf10229d0fbc2fab2d53`
- [qtsvg-everywhere-src-6.12.1.tar.xz](https://download.qt.io/archive/qt/6.12/6.12.1/submodules/qtsvg-everywhere-src-6.12.1.tar.xz) SHA-256 `6a7157a9a0556a129ae6582c7fbe57a0d6c0b83083cfcbd38d5d4a93b30c46e1`
- [qtimageformats-everywhere-src-6.12.1.tar.xz](https://download.qt.io/archive/qt/6.12/6.12.1/submodules/qtimageformats-everywhere-src-6.12.1.tar.xz) SHA-256 `20a40732228cf0734c5b2335d4a816c1cab97dcdcc6d13073c0b1065e1c6c608`
- [qttranslations-everywhere-src-6.12.1.tar.xz](https://download.qt.io/archive/qt/6.12/6.12.1/submodules/qttranslations-everywhere-src-6.12.1.tar.xz) SHA-256 `5d537a0b849df9a0586fb20435ce232bc3e21e95025134f6ea8f5cc19622158a`
- [pyside-setup-everywhere-src-6.12.1.tar.xz](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.1-src/pyside-setup-everywhere-src-6.12.1.tar.xz) SHA-256 `0aa1cc6fccad1a3d326c01a793597d2c7cc9c81a9da2c2dd37e5d0bab04f2300`
