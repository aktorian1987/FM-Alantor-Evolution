"""FM Alantor Compatibility Diagnostics — Strictly Read-Only FM27 Build Inspector."""
from __future__ import annotations

DIAG_APP_NAME = "FM Alantor Compatibility Diagnostics"
DIAG_SHORT = "FMAE_Diagnostics"
DIAG_VERSION = "0.1.1"
DIAG_DEVELOPER = "Cem Alantor"
try:
    from fmde_desktop import APP_VERSION as FMAE_TARGET_VERSION
except Exception:
    FMAE_TARGET_VERSION = "1.1.0-beta.3"
