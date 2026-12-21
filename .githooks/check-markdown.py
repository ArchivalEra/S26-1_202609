#!/usr/bin/env python3
"""Compatibility shim: canonical Markdown checker lives in `reflect-local/check_markdown.py` (Einfacht-pinned)."""
import sys
from pathlib import Path

_LOCAL = Path(__file__).resolve().parent.parent / 'reflect-local'
if str(_LOCAL) not in sys.path:
    sys.path.insert(0, str(_LOCAL))

from check_markdown import main  # noqa: E402

if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
