"""Opensky Bridge (ULTRON v0.6.0).

Original ULTRON code that detects / downloads (with SHA-256
verification) / installs / opens the separate Opensky app
(saadkamal/opensky, MIT, by Saad Kamal) and switches between it and
ULTRON. No Opensky code is copied or bundled; Opensky stays its own
signed installer from its own GitHub releases, launched only after
Sir confirms.
"""
from .manager import OpenskyError, OpenskyManager

__all__ = ["OpenskyError", "OpenskyManager"]
