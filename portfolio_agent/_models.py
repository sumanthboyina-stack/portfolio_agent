"""
LLM model registry — task-aware routing with multi-provider failover.

Hierarchy principle:
  Low-reasoning tasks  (triage, flash, fast):   free/cheap Groq, Mistral and Cloudflare models first;
                                                 GPT-4o-mini -> GPT-4o as a paid last resort.
  High-reasoning tasks (analyst, reasoning):     paid quality-first (GPT-5.4 / GPT-4o, Claude-Sonnet for interactive
                                                 chat), then OpenRouter and Mistral high-reasoning models.
  No chain contains a Gemini model. FAILOVER_CHAINS below is the source of truth; this summary and the README
  ("Batch pipeline phases") must be updated together with it.

Task -> model mapping (in priority order, as built in FAILOVER_CHAINS):

  triage    Groq GPT-OSS-120B -> Groq GPT-OSS-20B -> Mistral-Small -> Ministral-8B
            -> CF-Llama-3.3-70B -> CF-Mistral-Small-3.1 -> OR-Nemotron-Nano
            -> GPT-4o-mini -> GPT-4o  (paid last resort)
            Bulk news batch classification.

  flash     same chain as triage.
            Fundamentals / research batch LLM.

  fast      same as triage without OR-Nemotron-Nano.
            Clearance, technical. Uses ADK tools.

  analyst   GPT-5.4 -> GPT-4o -> OR-Claude-Opus-4.8 -> OR-Qwen3.7-Max -> OR-Grok-4.3
            -> NVIDIA Nemotron-Ultra / Kimi (key set) -> Mistral-Large -> Magistral-Medium
            Macro regime, risk synthesis (morning/daily batch). Uses ADK tools.

  reasoning Claude-Sonnet -> GPT-5.4 -> GPT-4o -> OR-Claude-Opus-4.8 -> OR-Qwen3.7-Max
            -> OR-Grok-4.3 -> NVIDIA Nemotron-Ultra / Kimi (key set) -> Mistral-Large -> Magistral-Medium
            Interactive APEX chat (single-ticker). Daily batch APEX uses a separate,
            deterministic plan: one champion model plus an ordered fallback list from
            {Claude-Sonnet, GPT-4o, GPT-5.4, DeepSeek-Chat, NVIDIA, ...}, configured in engine_settings
            (see apex_dual_run.py and the README "Model providers" section).
            (GPT-5 and o3 were retired by OpenAI on 20261214 and left every chain.)

NVIDIA NIM (NV-, only when NVIDIA_NIM_API_KEY is set; extra failover capacity AFTER the existing models):
  triage / flash / fast    ... -> CF-* -> NV-Nemotron-Super-VL-120B -> NV-Nemotron-Lightning-30B -> (OR-Nemotron-Nano) -> GPT-4o-mini -> GPT-4o
  analyst / reasoning      ... -> OR-Grok-4.3 -> NV-Nemotron-Ultra-550B -> NV-Kimi-K3.1-Pro -> Mistral-Large -> Magistral-Medium
  The two high-reasoning NV models are also in the APEX registry (apex_dual_run.APEX_MODELS) for champion / fallback / challenger / pool.

OpenRouter (OR): gateway to 300+ models via single key (OPENROUTER_API_KEY).
  High-reasoning (analyst/reasoning): OR-Claude-Opus-4.8, OR-Qwen3.7-Max, OR-Grok-4.3
  Free/cheap (triage/flash):           OR-Nemotron-Nano (free)
  Removed (no longer on OpenRouter, 20261029): OR-Granite-8B, OR-Ring-1T, OR-Mistral-Med-3.5

ModelSession: tracks the working model index across a batch of same-agent calls.
Once a model fails within a batch, all subsequent tickers in that batch start at
the next model — no re-discovering the same rate limit on every ticker.

Groq (openai/gpt-oss-120b) supports structured tool
calling via LiteLLM 1.83+ and works correctly with ADK's tool-call JSON format.

Failover triggers: credit exhaustion, 429 rate limit, quota exceeded,
context-length exceeded, 529 overloaded, provider outage, model not found (404).
"""

from __future__ import annotations

import os
import threading
from datetime import date

# Suppress noisy LiteLLM "use Gemini directly" warnings
os.environ.setdefault("ADK_SUPPRESS_GEMINI_LITELLM_WARNINGS", "true")

import litellm
# OpenAI's o-series reasoning models (o3 in the analyst/reasoning chains and
# APEX_MODELS below) reject temperature != 1 outright — every other call site
# in this codebase passes temperature=0.0 for determinism. Rather than special-
# case every call site (the direct litellm.acompletion in apex_dual_run.py, and
# every ADK LiteLlm-wrapped specialist call routed through this module's model
# objects/chains), drop unsupported params globally: litellm silently strips
# temperature (and anything else a given model doesn't support) instead of
# raising UnsupportedParamsError. Safe for every other model already in these
# chains — they all accept temperature=0.0 today, so nothing is actually dropped
# for them.
litellm.drop_params = True

from google.adk.models.lite_llm import LiteLlm
from portfolio_agent.log import get_logger as _get_logger
_log = _get_logger("models")

# The keys live in .env. main.py / web/app.py load it, but chains are built at import time, so make sure it is read first
# (never overrides a variable that is already set).
try:
    from dotenv import load_dotenv as _load_dotenv
    _load_dotenv()
except Exception:
    pass

# ── Provider model IDs ─────────────────────────────────────────────────────────

_GROQ_20B          = "groq/openai/gpt-oss-20b"    # free-plan key (8K TPM per model); separate quota from 120B
_GROQ_70B          = "groq/openai/gpt-oss-120b"   # llama-3.3-70b-versatile is not available to this key (model_not_found, 20261112)
_GEMINI_FLASH      = "gemini/gemini-2.5-flash"
_GEMINI_FLASH_LITE = "gemini/gemini-2.5-flash-lite"   # primary triage — higher daily quota
_HAIKU             = "anthropic/claude-haiku-4-5-20251001"
_SONNET            = "anthropic/claude-sonnet-4-6"
_GPT_MINI          = "openai/gpt-4o-mini"   # cheap — same tier as Haiku / Groq-70B
_GPT_4O            = "openai/gpt-4o"        # capable — same tier as Claude Sonnet
_GPT_5             = "openai/gpt-5"         # RETIRED by OpenAI (20261214: "has been deprecated"): kept only so old predictions' labels resolve; in no chain
_GPT_54            = "openai/gpt-5.4"       # high-reasoning — analyst/reasoning (APEX) tier only; replaces GPT-5 / o3 (works with temperature 0 + JSON mode, 20261216)
_DEEPSEEK_CHAT     = "deepseek/deepseek-flash"   # DeepSeek API (DEEPSEEK_API_KEY): APEX prediction model only, JSON mode + temperature supported
# Mistral (MISTRAL_API_KEY). Lower-reasoning: pipeline triage / flash / fast chains. Higher-reasoning: APEX (analyst / reasoning chains
# and the APEX model registry). ⚠ The current key is a restricted tier: Large is "not available in your subscription tier" and
# Medium / Magistral / Small answer "rate limit exceeded" (20261030); only Ministral-8B, Nemo and Codestral worked.
_MISTRAL_LARGE     = "mistral/mistral-large-latest"          # higher reasoning — APEX tier only
_MAGISTRAL_MEDIUM  = "mistral/magistral-medium-latest"       # higher reasoning (thinking model) — APEX tier only
_MISTRAL_SMALL     = "mistral/mistral-small-latest"          # lower reasoning — pipeline tiers
_MINISTRAL_8B      = "mistral/ministral-8b-latest"           # lower reasoning — pipeline tiers
_O3                = "openai/o3"            # RETIRED by OpenAI (20261214): kept only so old predictions' labels resolve; in no chain;
                                             # o-series doesn't support temperature != 1 — the
                                             # dual-run/reasoning call sites pass drop_params=True

# Cloudflare Workers AI (CLOUDFLARE_API_KEY + CLOUDFLARE_ACCOUNT_ID). Lower-reasoning models for the pipeline tiers ONLY, never APEX.
# They join the chains only when BOTH variables are set, so a missing account id cannot make every call fail first.
_CF_LLAMA_70B      = "cloudflare/@cf/meta/llama-3.3-70b-instruct-fp8-fast"
_CF_MISTRAL_SMALL  = "cloudflare/@cf/mistralai/mistral-small-3.1-24b-instruct"
_CLOUDFLARE_READY  = bool(os.environ.get("CLOUDFLARE_API_KEY") and os.environ.get("CLOUDFLARE_ACCOUNT_ID"))
_CF_LOW: list[tuple[str, str, str]] = ([
    (_CF_LLAMA_70B,     "cloudflare", "CF-Llama-3.3-70B"),
    (_CF_MISTRAL_SMALL, "cloudflare", "CF-Mistral-Small-3.1"),
] if _CLOUDFLARE_READY else [])

# NVIDIA NIM (build.nvidia.com; NVIDIA_NIM_API_KEY, the secret that starts "nvapi-"). litellm provider prefix: nvidia_nim/<org>/<model>.
# Additional models alongside the existing ones, placed by reasoning level:
#   higher reasoning -> analyst / reasoning chains and the APEX registry (apex_dual_run.APEX_MODELS): Nemotron Ultra, Kimi K3.1 Pro
#   lower reasoning  -> triage / flash / fast chains only, never APEX: Nemotron Super VL (12B active, the GPT-OSS-120B class), Lightning
# They join the chains only when the key is set (like Cloudflare), AFTER the existing models: extra failover capacity, not the first choice.
# ⚠ The build.nvidia.com key is a trial/testing key (rate-limited, expires 2027-06-13). `python -m scripts.check_nvidia_models` verifies the ids.
_NV_NEMOTRON_ULTRA     = "nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b"
_NV_KIMI_K31_PRO       = "nvidia_nim/moonshotai/kimi-k3.1-pro"
_NV_NEMOTRON_SUPER_VL  = "nvidia_nim/nvidia/nemotron-3.5-super-vl-120b-a12b"
_NV_NEMOTRON_LIGHTNING = "nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b"
NVIDIA_HIGH_MODELS: list[tuple[str, str, str]] = [
    (_NV_NEMOTRON_ULTRA, "nvidia_nim", "NV-Nemotron-Ultra-550B"),
    (_NV_KIMI_K31_PRO,   "nvidia_nim", "NV-Kimi-K3.1-Pro"),
]
NVIDIA_LOW_MODELS: list[tuple[str, str, str]] = [
    (_NV_NEMOTRON_SUPER_VL,  "nvidia_nim", "NV-Nemotron-Super-VL-120B"),
    (_NV_NEMOTRON_LIGHTNING, "nvidia_nim", "NV-Nemotron-Lightning-30B"),
]
NVIDIA_MODELS = NVIDIA_HIGH_MODELS + NVIDIA_LOW_MODELS


def _nvidia_entries(ready: bool) -> tuple[list[tuple[str, str, str]], list[tuple[str, str, str]]]:
    """(low-reasoning entries, high-reasoning entries) for the failover chains: both empty unless the NVIDIA key is set."""
    return (list(NVIDIA_LOW_MODELS), list(NVIDIA_HIGH_MODELS)) if ready else ([], [])


_NVIDIA_READY = bool(os.environ.get("NVIDIA_NIM_API_KEY", "").strip())
_NV_LOW, _NV_HIGH = _nvidia_entries(_NVIDIA_READY)

# ── OpenRouter model IDs (prefix: openrouter/<provider>/<model>) ──────────────
# High-reasoning — for analyst / reasoning (APEX) chains
_OR_CLAUDE_OPUS48  = "openrouter/anthropic/claude-opus-4.8"          # $5/$25/M; most capable Claude
_OR_QWEN37_MAX     = "openrouter/qwen/qwen3.7-max"                    # $1.25/$3.75/M; strong agentic
_OR_GROK43         = "openrouter/x-ai/grok-4.3"                       # $1.25/$2.5/M; reasoning
_OR_MISTRAL_MED35  = "openrouter/mistralai/mistral-medium-3.5"        # $1.5/$7.5/M; 128B dense

# Free / ultra-cheap — for triage / flash / fast chains
_OR_LAGUNA_M1      = "openrouter/poolside/laguna-m.1:free"            # FREE; 262K ctx; tools
_OR_NEMOTRON_FREE  = "openrouter/nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"  # FREE; 256K
_OR_RING_1T        = "openrouter/inclusionai/ring-2.6-1t"             # $0.075/$0.625/M; 262K; tools
_OR_QWEN36_FLASH   = "openrouter/qwen/qwen3.6-flash"                  # $0.19/$1.13/M; fast; tools
_OR_GRANITE_8B     = "openrouter/ibm-granite/granite-4.1-8b"          # $0.05/$0.1/M; 131K; tools

# ── Gemini daily call counter ──────────────────────────────────────────────────

class _GeminiCallCounter:
    """Thread-safe per-day counter for Gemini API calls, keyed by model name."""

    def __init__(self) -> None:
        self._lock   = threading.Lock()
        self._counts: dict[str, int] = {}
        self._date   = date.today().isoformat()

    def record(self, model_id: str) -> None:
        key = model_id.split("/")[-1]   # "gemini-2.5-flash" from "gemini/gemini-2.5-flash"
        with self._lock:
            today = date.today().isoformat()
            if today != self._date:     # new day — reset
                self._counts = {}
                self._date   = today
            self._counts[key] = self._counts.get(key, 0) + 1

    def stats(self) -> dict[str, int]:
        with self._lock:
            return dict(self._counts)

    def print_stats(self, prefix: str = "") -> None:
        with self._lock:
            if not self._counts:
                _log.info(f"  [gemini/calls]{prefix} no Gemini calls recorded today",
                          event_type="summary", total=0)
                return
            total     = sum(self._counts.values())
            breakdown = "  ".join(f"{k}={v}" for k, v in sorted(self._counts.items()))
            _log.info(f"  [gemini/calls]{prefix} today={total}  {breakdown}",
                      event_type="summary", total=total, breakdown=dict(self._counts))


GEMINI_COUNTER = _GeminiCallCounter()

# ── Failover chains ────────────────────────────────────────────────────────────
# Each entry: (litellm_model_id, provider_label, display_name)

FAILOVER_CHAINS: dict[str, list[tuple[str, str, str]]] = {
    # Low-reasoning: free Groq/Mistral/Cloudflare first, then OpenRouter free (Nemotron), then paid GPT-4o-mini/GPT-4o.
    # OR-Owl-Alpha and Groq-8B removed from all chains:
    # OR-Owl-Alpha produced 20% directional accuracy (n=9) in validation — below random.
    # Groq-8B produced 0% directional accuracy (n=1) — removed on principle.
    # Neither should appear in model_name of any pipeline output.
    "triage": [
        (_GROQ_70B,          "groq",        "Groq GPT-OSS-120B"),
        (_GROQ_20B,          "groq",        "Groq GPT-OSS-20B"),
        (_MISTRAL_SMALL,     "mistral",     "Mistral-Small"),
        (_MINISTRAL_8B,      "mistral",     "Ministral-8B"),
        *_CF_LOW,
        *_NV_LOW,
        (_OR_NEMOTRON_FREE,  "openrouter",  "OR-Nemotron-Nano"),
        # OR-Granite-4.1-8B removed: 404, no provider serves it any more on OpenRouter (20261029)
        # OR-Laguna-M.1 removed: 5–10 min stalls (20260622)
        # OR-Ring-2.6-1T removed: 402 out-of-credits (20260624) — also stuck ModelSession
        # ── Paid last resort (only reached when all free/cheap models are exhausted) ──
        (_GPT_MINI,          "openai",      "GPT-4o-mini"),
        (_GPT_4O,            "openai",      "GPT-4o"),
    ],
    "flash": [
        (_GROQ_70B,          "groq",        "Groq GPT-OSS-120B"),
        (_GROQ_20B,          "groq",        "Groq GPT-OSS-20B"),
        (_MISTRAL_SMALL,     "mistral",     "Mistral-Small"),
        (_MINISTRAL_8B,      "mistral",     "Ministral-8B"),
        *_CF_LOW,
        *_NV_LOW,
        (_OR_NEMOTRON_FREE,  "openrouter",  "OR-Nemotron-Nano"),
        # OR-Granite-4.1-8B removed: 404, no longer on OpenRouter (20261029)
        # OR-Laguna-M.1 removed: 5–10 min stalls.
        # OR-Qwen3.6-Flash removed: 402 out-of-credits (20260622).
        # OR-Ring-2.6-1T removed: same 402 error (20260623).
        # ── Paid last resort (only reached when all free/cheap models are exhausted) ──
        (_GPT_MINI,          "openai",      "GPT-4o-mini"),
        (_GPT_4O,            "openai",      "GPT-4o"),
    ],
    "fast": [
        (_GROQ_70B,          "groq",        "Groq GPT-OSS-120B"),
        (_GROQ_20B,          "groq",        "Groq GPT-OSS-20B"),
        (_MISTRAL_SMALL,     "mistral",     "Mistral-Small"),
        (_MINISTRAL_8B,      "mistral",     "Ministral-8B"),
        *_CF_LOW,
        *_NV_LOW,
        # OR-Ring-2.6-1T removed: no longer listed on OpenRouter (20261029)
        # OR-Laguna-M.1 removed: caused multi-minute stalls in batch runs
        # ── Paid last resort (only reached when all free/cheap models are exhausted) ──
        (_GPT_MINI,          "openai",      "GPT-4o-mini"),
        (_GPT_4O,            "openai",      "GPT-4o"),
    ],
    # High-reasoning: paid direct providers first, then OR high-reasoning fallbacks only.
    # Haiku, Flash, Flash-Lite, GPT-4o-mini, Groq-70B intentionally excluded —
    # APEX predictions must never fall back to lower-end models.
    "analyst": [
        (_GPT_54,            "openai",      "GPT-5.4"),
        (_GPT_4O,            "openai",      "GPT-4o"),
        (_OR_CLAUDE_OPUS48,  "openrouter",  "OR-Claude-Opus-4.8"),
        (_OR_QWEN37_MAX,     "openrouter",  "OR-Qwen3.7-Max"),
        (_OR_GROK43,         "openrouter",  "OR-Grok-4.3"),
        *_NV_HIGH,           # NVIDIA NIM Ultra / Kimi K3.1 Pro (only when NVIDIA_NIM_API_KEY is set)
        # OR-Mistral-Med-3.5 removed: no longer listed on OpenRouter (20261029)
        (_MISTRAL_LARGE,     "mistral",     "Mistral-Large"),         # last: the current key's tier does not include it (20261030)
        (_MAGISTRAL_MEDIUM,  "mistral",     "Magistral-Medium"),
    ],
    "reasoning": [
        # Used by the interactive APEX chat path (single-ticker linear failover).
        # Daily batch APEX uses a separate, deterministic champion + ordered-fallback
        # plan over {Claude-Sonnet, GPT-4o, GPT-5.4, NVIDIA} (engine_settings; see
        # apex_dual_run.py); OR high-reasoning models are mid-tier fallbacks here
        # in the linear chain.
        # Lower-end models (Haiku, Flash, Groq) intentionally excluded.
        (_SONNET,           "anthropic",   "Claude-Sonnet"),
        (_GPT_54,           "openai",      "GPT-5.4"),
        (_GPT_4O,           "openai",      "GPT-4o"),
        (_OR_CLAUDE_OPUS48, "openrouter",  "OR-Claude-Opus-4.8"),
        (_OR_QWEN37_MAX,    "openrouter",  "OR-Qwen3.7-Max"),
        (_OR_GROK43,        "openrouter",  "OR-Grok-4.3"),
        *_NV_HIGH,          # NVIDIA NIM Ultra / Kimi K3.1 Pro (only when NVIDIA_NIM_API_KEY is set)
        # OR-Mistral-Med-3.5 removed: no longer listed on OpenRouter (20261029)
        (_MISTRAL_LARGE,    "mistral",     "Mistral-Large"),
        (_MAGISTRAL_MEDIUM, "mistral",     "Magistral-Medium"),
    ],
}

# Specialist name → task tier
AGENT_TASK_TYPE: dict[str, str] = {
    "news":         "triage",
    "fundamentals": "flash",
    "research":     "flash",
    "macro":        "analyst",
    "risk":         "analyst",
    "reasoning":    "reasoning",
    "synthesis":    "reasoning",
    "clearance":    "fast",
    "technical":    "fast",
}

# ── Failover error detection ───────────────────────────────────────────────────

_PROVIDER_DOMAINS = (
    "api.anthropic.com",
    "generativelanguage.googleapis.com",
    "api.groq.com",
    "api.openai.com",
    "openai.azure.com",
    "openrouter.ai",
    "api.deepseek.com",
    "api.mistral.ai",
    "api.cloudflare.com",
    "integrate.api.nvidia.com",
)


def _is_failover_error(exc: BaseException) -> bool:
    """Return True for any transient error that warrants trying the next model.

    Explicitly excludes requests-library HTTP errors against external data APIs
    (SEC.gov, FRED, etc.). Those are tool-execution failures — switching to a
    different model won't help and shouldn't burn the session's model index.
    """
    msg = str(exc).lower()

    # requests.HTTPError format: "NNN Client/Server Error: ... for url: https://..."
    # Only treat as failover if the URL is a model-provider endpoint.
    if "client error" in msg and "for url:" in msg:
        if not any(d in msg for d in _PROVIDER_DOMAINS):
            return False
    if "server error" in msg and "for url:" in msg:
        if not any(d in msg for d in _PROVIDER_DOMAINS):
            return False

    # Anthropic wraps credit-exhaustion and model-not-found under the generic
    # "invalid_request_error" type (HTTP 400). It is a provider-level block, not a
    # malformed-request bug, so we failover to the next provider rather than crash.
    # The actual reason (credits, model not found, etc.) is in the "message" field of
    # the JSON body — visible in logs now that error truncation is 300 chars.
    if "anthropicexception" in msg and "invalid_request_error" in msg:
        return True

    return any(k in msg for k in [
        "credit balance is too low",    # Anthropic credits
        "insufficient_quota",           # Google quota
        "resource_exhausted",           # Google 429
        "rate_limit_exceeded",          # Groq / generic
        "rate limit",                   # generic
        "429",                          # HTTP Too Many Requests
        "503",                          # Service Unavailable — Gemini high demand, retry on next model
        "529",                          # Anthropic overloaded
        "overloaded_error",
        "service_unavailable",          # Gemini status=UNAVAILABLE
        "unavailable",                  # Gemini "currently experiencing high demand"
        "high demand",                  # Gemini demand spike message
        "context_length_exceeded",      # token limit
        "maximum context length",
        "tokens exceed",
        "token limit",
        "quota exceeded",
        "payment required",             # 402 — standard HTTP phrasing
        "insufficient balance",         # 402 — DeepSeek: account has no credit
        "insufficient_balance",         # DeepSeek error type
        "requires more credits",        # 402 — OpenRouter phrasing
        "can only afford",              # 402 — OpenRouter token budget message
        "insufficient credits",
        "tier_not_allowed",             # Mistral: model not in this key's subscription tier
        "subscription tier",
        "billing",
        "not_found",                    # 404 — model deprecated / not available
        "notfounderror",
        "is not found for api",         # Gemini model not found message
        "model not found",
        "model_not_found",              # Groq/OpenAI: model not available to this key
        "does not exist or you do not have access",
        # Auth failures (bad/revoked key) are provider-level blocks: fail over, never crash the batch
        "authentication_error",         # Anthropic
        "authenticationerror",          # litellm exception class name
        "invalid x-api-key",
        "invalid api key",
        "incorrect api key",
        "401 unauthorized",
        "daily free allocation",        # Cloudflare: free neurons used up
        "expected string or buffer",    # litellm Cloudflare transform on an empty/errored body
    ])


# ── Session-level sticky model selection ──────────────────────────────────────

class ModelSession:
    """
    Tracks the working model index across a batch of same-agent calls.

    Once a model fails within a batch, all subsequent tickers start at the
    next model in the chain instead of re-discovering the same rate limit.

    Usage:
        session = ModelSession("fundamentals")
        for ticker in tickers:
            state = await run_analysis_with_failover(ticker, session=session)
    """

    def __init__(self, agent_name: str) -> None:
        task = AGENT_TASK_TYPE.get(agent_name, "fast")
        self._chain = FAILOVER_CHAINS.get(task, FAILOVER_CHAINS["fast"])
        self._agent_name = agent_name
        self._idx = 0   # next call starts here

    @property
    def agent_name(self) -> str:
        return self._agent_name

    @property
    def start_idx(self) -> int:
        return self._idx

    @property
    def chain(self) -> list[tuple[str, str, str]]:
        return self._chain

    @property
    def exhausted(self) -> bool:
        return self._idx >= len(self._chain)

    def on_failure(self, failed_idx: int) -> None:
        """Advance the session pointer past the given chain index."""
        if failed_idx >= self._idx:
            self._idx = failed_idx + 1

    def print_remaining(self) -> None:
        """Log the remaining models this session will try."""
        remaining = self._chain[self._idx:]
        labels = " → ".join(f"{label} ({prov})" for _, prov, label in remaining)
        prefix = f"  [chain/{self._agent_name}]"
        if self._idx > 0:
            skipped = self._chain[:self._idx]
            skip_labels = ", ".join(label for _, _, label in skipped)
            _log.info(f"{prefix} (skipping {skip_labels}) → {labels}",
                      event_type="info", agent=self._agent_name,
                      skipped=[label for _, _, label in skipped],
                      remaining=[label for _, _, label in remaining])
        else:
            _log.info(f"{prefix} {labels}",
                      event_type="info", agent=self._agent_name,
                      remaining=[label for _, _, label in remaining])


# ── Convenience model objects (primary for each tier) ─────────────────────────

def _lite(model_id: str) -> LiteLlm:
    return LiteLlm(model=model_id)


TRIAGE_MODEL    = _lite(_GROQ_70B)            # news bulk triage (free tier; no paid Gemini/Claude)
FLASH_MODEL     = _lite(_GROQ_70B)            # fundamentals, research
ANALYST_MODEL   = _lite(_GPT_54)              # macro, risk, APEX reasoning (Claude only in "reasoning" chain)
FAST_MODEL      = _lite(_GROQ_70B)            # clearance, technical (free first)
SYNTHESIS_MODEL = ANALYST_MODEL               # backward-compat alias


def get_primary_model(task_type: str) -> LiteLlm:
    """Return the primary LiteLlm object for a given task tier."""
    chain = FAILOVER_CHAINS.get(task_type, FAILOVER_CHAINS["fast"])
    return _lite(chain[0][0])


def get_model_for_agent(agent_name: str) -> LiteLlm:
    """Return the primary model for a named specialist agent."""
    task = AGENT_TASK_TYPE.get(agent_name, "fast")
    return get_primary_model(task)


def print_chain(agent_name: str) -> None:
    """Log the full failover chain for an agent (for log transparency)."""
    task  = AGENT_TASK_TYPE.get(agent_name, "fast")
    chain = FAILOVER_CHAINS.get(task, FAILOVER_CHAINS["fast"])
    labels = " → ".join(f"{label} ({prov})" for _, prov, label in chain)
    _log.info(f"  [chain/{agent_name}] {labels}",
              event_type="info", agent=agent_name, task=task,
              chain=[label for _, _, label in chain])
