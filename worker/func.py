"""Run one maintenance FUNCTION kind in its own process: `python -m worker.func <kind>`. The kind must be an enum value whose spec has a func."""
from __future__ import annotations

import importlib
import sys


def main(argv: list[str]) -> int:
    from portfolio_agent.services.job_kinds import spec_for
    if len(argv) != 1:
        print("usage: python -m worker.func <kind>", file=sys.stderr)
        return 2
    try:
        spec = spec_for(argv[0])
    except ValueError:
        print("unknown job kind", file=sys.stderr)
        return 2
    if not spec.func:
        print("not a function job", file=sys.stderr)
        return 2
    mod, _, fn = spec.func.partition(":")
    result = getattr(importlib.import_module(mod), fn)()
    print(f"{spec.kind.value} finished: {result}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
