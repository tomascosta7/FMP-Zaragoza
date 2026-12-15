"""Shared helpers for the Studio backend."""
from __future__ import annotations

import os
from pathlib import Path


def map_path(p: str) -> Path:
    """Optional prefix rewrite for file paths (ZGZ_PATH_MAP="from=>to"), e.g. when running in a VM."""
    rule = os.environ.get("ZGZ_PATH_MAP")
    if rule and "=>" in rule:
        a, b = rule.split("=>", 1)
        if p.startswith(a):
            p = b + p[len(a):]
    return Path(p)
