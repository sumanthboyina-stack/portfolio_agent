"""Seed data for the dev stack / Playwright flows. Every seed_*.py module in this package that defines seed(owners) is run, in name order,
against the throw-away dev database. `owners` maps a role to its owner id: {"member": "dev-alice", "admin": "dev-admin"}.
Keep seeds deterministic and idempotent: the dev database is recreated on each start."""

from __future__ import annotations

import importlib
import pkgutil


def seed_all(owners: dict[str, str]) -> None:
    for mod in sorted(m.name for m in pkgutil.iter_modules(__path__) if m.name.startswith("seed_")):
        fn = getattr(importlib.import_module(f"{__name__}.{mod}"), "seed", None)
        if fn:
            fn(owners)
            print(f"seeded {mod}")
