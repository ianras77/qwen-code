#!/usr/bin/env python3
"""Read one simple KEY=value entry without evaluating the env file."""

from __future__ import annotations

import argparse
import re
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    parser.add_argument("key", help="Environment variable name")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", args.key):
        return 2
    try:
        lines = args.path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return 1
    for line in lines:
        match = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$", line)
        if not match or match.group(1) != args.key:
            continue
        value = match.group(2).strip()
        if value.startswith(("'", '"')):
            if len(value) < 2 or value[-1] != value[0]:
                return 2
            value = value[1:-1]
        if not value:
            return 1
        print(value)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
