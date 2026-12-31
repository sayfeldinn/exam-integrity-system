"""Assert shared Python enums stay equal to services/api/models/enums.py.

Usage (from repo root):
    python packages/shared/check_enums.py
"""

from __future__ import annotations

import sys

# Running this file directly puts packages/shared on sys.path; its local
# `types/` subpackage would shadow the standard library `types` module.
sys.path = [
    entry
    for entry in sys.path
    if not (entry and entry.replace("\\", "/").endswith("packages/shared"))
]

from enum import Enum  # noqa: E402
from pathlib import Path  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
API_ROOT = ROOT / "services" / "api"
for path in (str(ROOT), str(API_ROOT)):
    if path not in sys.path:
        sys.path.insert(0, path)

from models import enums as api_enums  # noqa: E402
from packages.shared import violation as shared_enums  # noqa: E402


def _collect(module) -> dict[str, list[str]]:
    collected: dict[str, list[str]] = {}
    for name, value in vars(module).items():
        if (
            isinstance(value, type)
            and issubclass(value, Enum)
            and value is not Enum
            and value.__module__ == module.__name__
        ):
            collected[name] = [member.value for member in value]
    return collected


def main() -> int:
    api = _collect(api_enums)
    shared = _collect(shared_enums)
    if api != shared:
        print("Enum mismatch between packages/shared/violation.py and models/enums.py")
        for name in sorted(set(api) | set(shared)):
            if api.get(name) != shared.get(name):
                print(f"  {name}: api={api.get(name)} shared={shared.get(name)}")
        return 1
    print(f"OK: {len(api)} enums match")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
