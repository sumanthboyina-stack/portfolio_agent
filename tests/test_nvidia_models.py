"""NVIDIA NIM models: placed by reasoning level, only when the key is set, always AFTER the existing models."""
from __future__ import annotations

import litellm

from portfolio_agent import _models as m
from portfolio_agent.tools import apex_dual_run as adr

LOW = {"NV-Nemotron-Super-VL-120B", "NV-Nemotron-Lightning-30B"}
HIGH = {"NV-Nemotron-Ultra-550B", "NV-Kimi-K3.1-Pro"}


def _labels(chain):
    return [e[2] for e in chain]


def test_without_the_key_no_chain_contains_an_nvidia_model():
    """The test environment has no key (conftest pins it empty): existing behaviour is unchanged."""
    assert m._NVIDIA_READY is False
    for chain in m.FAILOVER_CHAINS.values():
        assert not (set(_labels(chain)) & (LOW | HIGH))
    assert m._nvidia_entries(False) == ([], [])


def test_with_the_key_the_low_models_are_low_chain_only_and_the_high_models_high_chain_only():
    low, high = m._nvidia_entries(True)
    assert set(_labels(low)) == LOW and set(_labels(high)) == HIGH
    # the chains are built from exactly these lists: every low chain splices _NV_LOW, every high chain _NV_HIGH, nothing else
    import inspect
    src = inspect.getsource(m)
    for tier in ("triage", "flash", "fast"):
        block = src.split(f'    "{tier}": [')[1].split("\n    ],")[0]
        assert "*_NV_LOW" in block and "*_NV_HIGH" not in block, tier
    for tier in ("analyst", "reasoning"):
        block = src.split(f'    "{tier}": [')[1].split("\n    ],")[0]
        assert "*_NV_HIGH" in block and "*_NV_LOW" not in block, tier


def test_nvidia_models_never_come_before_an_existing_model_in_the_chains(monkeypatch):
    """Extra failover capacity, not a new first choice: the first model of every tier is unchanged when the key is set."""
    import importlib
    monkeypatch.setenv("NVIDIA_NIM_API_KEY", "nvapi-test-not-a-real-key")
    before = {k: _labels(v)[0] for k, v in m.FAILOVER_CHAINS.items()}
    try:
        importlib.reload(m)
        assert m._NVIDIA_READY is True
        after = m.FAILOVER_CHAINS
        assert {k: _labels(v)[0] for k, v in after.items()} == before
        for tier, wanted in (("triage", LOW), ("flash", LOW), ("fast", LOW), ("analyst", HIGH), ("reasoning", HIGH)):
            assert wanted <= set(_labels(after[tier])), tier
        assert not (HIGH & set(_labels(after["triage"]))) and not (LOW & set(_labels(after["analyst"])))
        # the last-resort models stay last
        assert _labels(after["triage"])[-2:] == ["GPT-4o-mini", "GPT-4o"]
        assert _labels(after["analyst"])[-2:] == ["Mistral-Large", "Magistral-Medium"]
    finally:
        monkeypatch.delenv("NVIDIA_NIM_API_KEY", raising=False)
        monkeypatch.setenv("NVIDIA_NIM_API_KEY", "")
        importlib.reload(m)


def test_litellm_routes_every_model_to_the_nvidia_nim_provider():
    for model_id, provider, _label in m.NVIDIA_MODELS:
        assert provider == "nvidia_nim" and model_id.startswith("nvidia_nim/")
        assert litellm.get_llm_provider(model_id)[1] == "nvidia_nim"


def test_only_the_high_reasoning_models_can_be_an_apex_champion_fallback_or_challenger():
    registry = {label for _id, _p, label in adr.APEX_MODELS}
    assert HIGH <= registry and not (LOW & registry)
    assert len({label for _i, _p, label in m.NVIDIA_MODELS}) == 4


def test_a_rate_limit_from_the_nvidia_endpoint_fails_over_to_the_next_model():
    err = Exception("429 Client Error: Too Many Requests for url: https://integrate.api.nvidia.com/v1/chat/completions")
    assert m._is_failover_error(err) is True


def test_retired_openai_models_are_in_no_chain_and_the_defaults_avoid_them():
    from portfolio_agent import _models as m
    from portfolio_agent.tools import apex_dual_run as adr
    in_chains = {mid for chain in m.FAILOVER_CHAINS.values() for mid, _p, _l in chain}
    assert m._GPT_5 not in in_chains and m._O3 not in in_chains and m._GPT_54 in in_chains
    for label in (*adr.DEFAULT_FALLBACKS, *adr.DEFAULT_RANDOM_POOL):
        assert label not in ("GPT-5", "o3")
    assert "GPT-5.4" in adr.known_model_labels()
