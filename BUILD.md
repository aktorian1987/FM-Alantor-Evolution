# FMAE v1.1.0-rc.2 · 790ce69

Use Windows x64 and Python 3.12.0. The application and third-party source files used in this build are included. Run from the extracted source folder with an empty dist folder.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install PySide6==6.12.1 PyInstaller==6.22.3 pyinstaller-hooks-contrib==2026.11 backports.zstd==1.9.0
.\.venv\Scripts\python.exe build_exe.py
```

The reference PyInstaller build uses fmsave 4a3e4707034dc65c113091ce4409a560b8bd2018, FMLibreEditor profiles 932f58e06396da47fd15835684dd990982424caf and the FMDY license from ed0f38690be38e23136f8e44e6c60d917c97edde.
