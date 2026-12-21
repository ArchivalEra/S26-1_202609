#!/usr/bin/env python3
"""Compatibility shim: canonical validation lives in `reflect-local/repo_hook_lib.py` (Einfacht-pinned)."""
import sys
from pathlib import Path

_LOCAL = Path(__file__).resolve().parent.parent / 'reflect-local'
if str(_LOCAL) not in sys.path:
    sys.path.insert(0, str(_LOCAL))

import repo_hook_lib as _impl  # noqa: E402, I001

for _name in dir(_impl):
    if _name not in ('__name__', '__doc__', '__package__', '__loader__', '__spec__', '__file__', '__cached__'):
        globals()[_name] = getattr(_impl, _name)

if __name__ == '__main__':
    _impl.main()
