"""Check the NVIDIA NIM (build.nvidia.com) models APEX is configured to use.

    .venv/bin/python -m scripts.check_nvidia_models           # lists which configured model ids the endpoint serves
    .venv/bin/python -m scripts.check_nvidia_models --call    # also makes ONE tiny completion per model (uses a little of your quota)

The key is read from NVIDIA_NIM_API_KEY (your .env or the environment) and is never printed. It is the secret that starts with "nvapi-",
NOT the key's UUID shown on the key page. Model ids come from portfolio_agent._models, so this checks exactly what the chains will call.
"""
from __future__ import annotations

import os
import sys
import time

BASE = "https://integrate.api.nvidia.com/v1"


def main(argv: list[str]) -> int:
    from dotenv import load_dotenv
    load_dotenv()
    key = os.environ.get("NVIDIA_NIM_API_KEY", "").strip()
    if not key:
        print("NVIDIA_NIM_API_KEY is not set (put the nvapi-... secret in .env). Nothing to check.")
        return 2
    if not key.startswith("nvapi-"):
        print("NVIDIA_NIM_API_KEY does not start with 'nvapi-': that looks like a key ID, not the secret.")
        return 2

    from portfolio_agent._models import NVIDIA_MODELS   # (litellm id, provider, label)
    import requests

    r = requests.get(f"{BASE}/models", headers={"Authorization": f"Bearer {key}"}, timeout=30)
    if r.status_code in (401, 403):
        print(f"The endpoint rejected the key (HTTP {r.status_code}): expired, revoked or mistyped.")
        return 1
    r.raise_for_status()
    served = {m["id"] for m in r.json().get("data", [])}
    print(f"{len(served)} models served by {BASE}")
    bad = 0
    for model_id, _prov, label in NVIDIA_MODELS:
        nim_id = model_id.removeprefix("nvidia_nim/")
        ok = nim_id in served
        bad += not ok
        print(f"  {'ok     ' if ok else 'MISSING'} {label:22s} {nim_id}")
        if not ok:
            near = sorted(m for m in served if nim_id.split("/")[-1].split("-")[0] in m)[:5]
            if near:
                print(f"          similar ids on this endpoint: {', '.join(near)}")

    if "--call" in argv:
        import litellm
        for model_id, _prov, label in NVIDIA_MODELS:
            t = time.time()
            try:
                litellm.completion(model=model_id, messages=[{"role": "user", "content": "Reply with the single word: ok"}],
                                   max_tokens=16, temperature=0.0, timeout=60, drop_params=True)
                print(f"  call ok   {label:22s} {time.time() - t:5.1f}s")
            except Exception as exc:
                bad += 1
                print(f"  call FAIL {label:22s} {type(exc).__name__}: {str(exc)[:140]}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
