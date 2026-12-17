"""
APEX single-run prediction module.

Architecture:
  1. Deterministic, config-driven model selection: one CHAMPION model plus an
     ordered FALLBACK list, read from engine_settings (apex_champion_model,
     apex_fallback_models) with the code defaults below — no env var needed and
     no randomness, so the same settings always pick the same model and
     validation compares like with like over time.
  2. The champion runs first. Only a timeout (90 s), a failover-class provider
     error (_models._is_failover_error) or an unparseable response moves on to
     the next model in the fallback list, in order. Any other exception
     propagates, exactly as before.
  3. Every model fails → return None; caller skips, never writes a placeholder.
  3b. Optional RANDOM POOL (engine_settings.apex_selection_mode = "random_pool"):
     instead of one fixed champion, each ticker's run picks ONE model from a small
     pool (apex_random_pool, e.g. GPT-5 and DeepSeek-Chat). The pick is a hash of
     (ticker, date), so it is random across tickers but the same ticker always gets
     the same model on the same day (a re-run never flips it). The picked model is
     that run's champion; the other pool members, then the configured fallbacks,
     follow in order if it fails. Every row records the model that made it.
  3c. Out-of-credit memory (every mode): a model whose provider refused for lack of
     credit / quota is marked unavailable for DEAD_MODEL_TTL_SECONDS. While marked it
     is not CALLED at all (not as the pick, not as a fallback), so later tickers go
     straight to a model that works instead of failing down the whole chain again. A
     success clears the mark; after the TTL it is retried (a topped-up account comes
     back by itself). If every model in a chain is marked, ONE (the mark closest to
     expiry) is probed per ticker, so recovery is noticed without a full walk.
  4. Optional challenger (off by default): for apex_challenger_sample_pct % of
     tickers — chosen deterministically per (ticker, date), see
     challenger_selected — the pipeline ALSO runs apex_challenger_model on the
     same prompt (run_challenger, single attempt, no fallback) and stores it with
     prediction_role='challenger'. Challenger rows are evaluated like any other
     row but never shown to users or fed back into prompts.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from dataclasses import dataclass
from typing import Any

import litellm

from portfolio_agent.log import get_logger as _get_logger
from portfolio_agent._models import (
    _SONNET, _GPT_4O, _GPT_5, _GPT_54, _O3, _DEEPSEEK_CHAT, _MISTRAL_LARGE, _MAGISTRAL_MEDIUM,
    _OR_GROK43, _OR_QWEN37_MAX, NVIDIA_HIGH_MODELS,
    _is_failover_error,
)
from portfolio_agent.tools.prediction_db import ROLE_CHALLENGER, ROLE_CHAMPION, ROLE_FALLBACK

_log = _get_logger("apex")

# ── Model registry ─────────────────────────────────────────────────────────────
# Every model APEX may be configured to use, keyed by display label (the label is
# what engine_settings stores and what predictions.model_name records).
# litellm.drop_params is set True at import time in portfolio_agent._models, so
# o3's temperature != 1 restriction is silently dropped rather than raising.

APEX_MODELS: list[tuple[str, str, str]] = [
    (_SONNET, "anthropic", "Claude-Sonnet"),
    (_GPT_4O, "openai",    "GPT-4o"),
    (_GPT_54, "openai",    "GPT-5.4"),
    (_GPT_5,  "openai",    "GPT-5"),                      # RETIRED by OpenAI (20261214): registered only so old rows' labels resolve. Do not select.
    (_O3,     "openai",    "o3"),                         # RETIRED by OpenAI (20261214): same
    (_DEEPSEEK_CHAT, "deepseek", "DeepSeek-Chat"),
    (_MISTRAL_LARGE, "mistral", "Mistral-Large"),
    (_MAGISTRAL_MEDIUM, "mistral", "Magistral-Medium"),
    (_OR_GROK43, "openrouter", "OR-Grok-4.3"),            # xAI, via OpenRouter
    (_OR_QWEN37_MAX, "openrouter", "OR-Qwen3.7-Max"),     # Alibaba, via OpenRouter
    *NVIDIA_HIGH_MODELS,                                  # NVIDIA NIM (NVIDIA_NIM_API_KEY): Nemotron Ultra, Kimi K3.1 Pro
]
_MODELS_BY_LABEL: dict[str, tuple[str, str, str]] = {label: (mid, prov, label) for mid, prov, label in APEX_MODELS}

# Code defaults — engine_settings_db seeds its columns from these.
DEFAULT_CHAMPION: str = "Claude-Sonnet"
DEFAULT_FALLBACKS: tuple[str, ...] = ("GPT-5.4", "GPT-4o", "NV-Nemotron-Ultra-550B")

SELECTION_MODES: tuple[str, ...] = ("champion", "random_pool")
DEFAULT_SELECTION_MODE: str = "champion"
DEFAULT_RANDOM_POOL: tuple[str, ...] = ("GPT-5.4", "DeepSeek-Chat")      # OpenAI or DeepSeek, one per ticker per day

APEX_TIMEOUT: float = 90.0   # seconds before abandoning a model and moving down the fallback list


def known_model_labels() -> tuple[str, ...]:
    return tuple(_MODELS_BY_LABEL)


# ── Data classes ───────────────────────────────────────────────────────────────

@dataclass
class SinglePrediction:
    """One model's parsed prediction."""
    model_id:     str
    provider:     str
    display_name: str
    data:         dict[str, Any]
    latency_ms:   int
    succeeded:    bool
    error:        str = ""


@dataclass
class ModelResult:
    """Prediction result from the model plan (champion, or a fallback after it failed)."""
    merged:        dict[str, Any]
    individuals:   list[SinglePrediction]   # every attempted call, in order
    model_sources: list[str]                # display name of the model that succeeded
    used_fallback: bool                     # True when the champion failed/timed out
    fallback_model: str = ""
    role:          str = ROLE_CHAMPION      # prediction_role for the rows this result produces
    fallback_reason: str = ""               # why the previous model was abandoned ("timeout", ...)
    selection:     str = ""                 # how the first model was chosen: "champion" or "random pick from A | B | C"

    @property
    def winner(self) -> "SinglePrediction | None":
        """The attempt that produced the result (carries the exact litellm model id and the provider)."""
        return next((a for a in reversed(self.individuals) if a.succeeded), None)


@dataclass(frozen=True)
class ModelPlan:
    """Resolved model selection for one run: (model_id, provider, label) tuples."""
    champion:       tuple[str, str, str]
    fallbacks:      tuple[tuple[str, str, str], ...]
    challenger:     tuple[str, str, str] | None = None
    challenger_pct: float = 0.0
    selection_mode: str = "champion"                       # "random_pool": plan_for_ticker picks the champion from `pool` per ticker
    pool:           tuple[tuple[str, str, str], ...] = ()
    picked_from:    str = ""                               # set on a resolved plan: "GPT-5 | DeepSeek-Chat", for the log

    def describe(self) -> str:
        fb = " → ".join(m[2] for m in self.fallbacks) or "none"
        ch = f"{self.challenger[2]} on {self.challenger_pct:g}% of tickers" if self.challenger else "off"
        if self.selection_mode == "random_pool" and self.pool:
            return f"random pool [{' | '.join(m[2] for m in self.pool)}] (one per ticker per day) · fallbacks {fb} · challenger {ch}"
        return f"champion {self.champion[2]} · fallbacks {fb} · challenger {ch}"


# ── Model plan ─────────────────────────────────────────────────────────────────

def build_model_plan(champion: str | None = None, fallbacks: list[str] | tuple[str, ...] | None = None,
                     challenger: str | None = None, challenger_pct: float | None = 0.0,
                     selection_mode: str | None = None, random_pool: list[str] | tuple[str, ...] | None = None) -> ModelPlan:
    """
    Resolve configured labels against APEX_MODELS. An unknown champion falls
    back to DEFAULT_CHAMPION and unknown fallback entries are dropped — each with
    a warning — so a bad setting never stops the pipeline. The champion is
    removed from its own fallback list; duplicates keep their first position.
    A challenger equal to the champion, or a percentage <= 0, means off.
    """
    champ_label = champion if champion in _MODELS_BY_LABEL else DEFAULT_CHAMPION
    if champion and champion not in _MODELS_BY_LABEL:
        _log.warning(f"  [apex] unknown champion model {champion!r} in engine_settings — using {DEFAULT_CHAMPION}",
                     event_type="warning", model=champion)

    fb_labels: list[str] = []
    for label in (DEFAULT_FALLBACKS if fallbacks is None else fallbacks):
        if label not in _MODELS_BY_LABEL:
            _log.warning(f"  [apex] unknown fallback model {label!r} in engine_settings — skipped",
                         event_type="warning", model=label)
            continue
        if label != champ_label and label not in fb_labels:
            fb_labels.append(label)

    pct = max(0.0, min(100.0, float(challenger_pct or 0.0)))
    chall = None
    if challenger:
        if challenger not in _MODELS_BY_LABEL:
            _log.warning(f"  [apex] unknown challenger model {challenger!r} in engine_settings — challenger off",
                         event_type="warning", model=challenger)
        elif challenger == champ_label:
            _log.warning(f"  [apex] challenger {challenger} is the champion — challenger off",
                         event_type="warning", model=challenger)
        elif pct > 0:
            chall = _MODELS_BY_LABEL[challenger]

    mode = selection_mode or DEFAULT_SELECTION_MODE
    if mode not in SELECTION_MODES:
        _log.warning(f"  [apex] unknown selection mode {mode!r} in engine_settings — using {DEFAULT_SELECTION_MODE}",
                     event_type="warning")
        mode = DEFAULT_SELECTION_MODE
    pool_labels: list[str] = []
    for label in (DEFAULT_RANDOM_POOL if random_pool is None else random_pool):
        if label not in _MODELS_BY_LABEL:
            _log.warning(f"  [apex] unknown random-pool model {label!r} in engine_settings — skipped",
                         event_type="warning", model=label)
        elif label not in pool_labels:
            pool_labels.append(label)
    if mode == "random_pool" and len(pool_labels) < 2:
        _log.warning(f"  [apex] random pool {pool_labels} has fewer than 2 usable models — using the champion plan",
                     event_type="warning")
        mode = "champion"

    return ModelPlan(
        champion=_MODELS_BY_LABEL[champ_label],
        fallbacks=tuple(_MODELS_BY_LABEL[m] for m in fb_labels),
        challenger=chall,
        challenger_pct=pct if chall else 0.0,
        selection_mode=mode,
        pool=tuple(_MODELS_BY_LABEL[m] for m in pool_labels) if mode == "random_pool" else (),
    )


def load_model_plan() -> ModelPlan:
    """The model plan from engine_settings; the code defaults if settings can't be read."""
    try:
        from portfolio_agent.tools.engine_settings_db import get_engine_settings
        s = get_engine_settings()
    except Exception as exc:
        _log.warning(f"  [apex] engine_settings unavailable ({type(exc).__name__}) — using default model plan",
                     event_type="warning")
        return build_model_plan()
    return build_model_plan(
        champion=s.get("apex_champion_model"),
        fallbacks=s.get("apex_fallback_models") or None,
        challenger=s.get("apex_challenger_model"),
        challenger_pct=s.get("apex_challenger_sample_pct"),
        selection_mode=s.get("apex_selection_mode"),
        random_pool=s.get("apex_random_pool") or None,
    )


# Models whose provider refused for lack of credit / quota in THIS process. _OUT_OF_CREDIT is the set of currently marked labels;
# _DEAD_UNTIL holds each mark's expiry (a label in the set with no expiry, e.g. put there by hand, never expires). A normal timeout,
# rate limit or bad JSON never lands here. Cleared by restarting the process.
DEAD_MODEL_TTL_SECONDS = 600.0
_OUT_OF_CREDIT: set[str] = set()
_DEAD_UNTIL: dict[str, float] = {}
_now = time.monotonic          # patched in tests
_CREDIT_MARKERS = ("insufficient balance", "insufficient_balance", "credit balance is too low", "payment required", "insufficient_quota",
                   "insufficient credits", "requires more credits", "billing", "tier_not_allowed", "subscription tier",
                   "authentication_error", "authenticationerror", "invalid x-api-key", "invalid api key", "incorrect api key",
                   "no credits remaining")


def _dead_labels() -> set[str]:
    """The labels currently marked unavailable; expired marks are dropped here, so a topped-up account is retried."""
    now = _now()
    for label in [l for l in _OUT_OF_CREDIT if _DEAD_UNTIL.get(l, float("inf")) <= now]:
        _OUT_OF_CREDIT.discard(label)
        _DEAD_UNTIL.pop(label, None)
    for label in [l for l in _DEAD_UNTIL if l not in _OUT_OF_CREDIT]:
        _DEAD_UNTIL.pop(label, None)
    return set(_OUT_OF_CREDIT)


# A rate-limited model is skipped for a short cool-down (not the long credit mark): the limit usually clears within a minute or two, and
# without a mark every ticker in the run paid for a call that failed the same way.
RATE_LIMIT_COOLDOWN_SECONDS = 90.0
_RATE_LIMIT_RE = re.compile(r"\b429\b|rate[ _-]?limit")


def _mark_if_out_of_credit(result: "SinglePrediction") -> None:
    err = (result.error or "").lower()
    if result.succeeded:
        return
    if any(m in err for m in _CREDIT_MARKERS):
        ttl, why = DEAD_MODEL_TTL_SECONDS, "refused for lack of credit"
    elif _RATE_LIMIT_RE.search(err):
        ttl, why = RATE_LIMIT_COOLDOWN_SECONDS, "rate limited"
    else:
        return
    new = result.display_name not in _OUT_OF_CREDIT
    _OUT_OF_CREDIT.add(result.display_name)
    _DEAD_UNTIL[result.display_name] = _now() + ttl                         # a failed probe extends the mark
    if new:
        _log.warning(f"  [apex] {result.display_name} {why} — not called again for {ttl / 60:g} min (or until it works)",
                     event_type="warning", model=result.display_name)


def _mark_alive(label: str) -> None:
    if label in _OUT_OF_CREDIT:
        _OUT_OF_CREDIT.discard(label)
        _log.info(f"  [apex] {label} is working again — back in rotation", event_type="info", model=label)
    _DEAD_UNTIL.pop(label, None)


def _models_to_skip(chain: list) -> set[str]:
    """Labels in this chain that must not be called for this ticker: the marked ones. If EVERY model in the chain is marked, none is
    skipped except that all but one: the mark closest to expiry is probed (one call per ticker, rotating as probes fail and re-mark),
    so a recovered provider is noticed without walking the whole chain."""
    dead = _dead_labels()
    skip = {m[2] for m in chain if m[2] in dead}
    if chain and len(skip) == len({m[2] for m in chain}):
        ordered = [m[2] for m in chain]                      # chain order breaks ties between marks that expire together
        probe = min(dict.fromkeys(ordered), key=lambda l: _DEAD_UNTIL.get(l, float("inf")))
        skip.discard(probe)
    return skip


def pool_pick(ticker: str, as_of_date: str, labels: list[str] | tuple[str, ...]) -> str:
    """
    Which pool member a (ticker, date) draws: a hash, so it is spread evenly across tickers but never changes for the same ticker and day
    (a re-run, or a second horizon, uses the same model). Pure.
    """
    bucket = int(hashlib.sha1(f"{ticker.upper()}|{as_of_date}|apex-pool".encode(), usedforsecurity=False).hexdigest()[:8], 16)  # nosemgrep: python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1 -- non-security bucketing key
    return labels[bucket % len(labels)]


def plan_for_ticker(plan: ModelPlan, ticker: str, as_of_date: str) -> ModelPlan:
    """
    The plan this ticker runs under. A "champion" plan is returned unchanged. A "random_pool" plan becomes a champion plan whose champion is
    the model the ticker drew; the other pool members come next as fallbacks, then the configured fallbacks. Models out of credit are not
    drawn (unless every pool member is); run_apex also never CALLS a marked model, whether it is the pick or a fallback. The result has selection_mode "champion", so resolving it again changes nothing.
    """
    if plan.selection_mode != "random_pool" or not plan.pool:
        return plan
    dead = _dead_labels()
    usable = [m for m in plan.pool if m[2] not in dead] or list(plan.pool)
    picked = _MODELS_BY_LABEL[pool_pick(ticker, as_of_date, [m[2] for m in usable])]
    rest = [m for m in plan.pool if m != picked]
    fallbacks = rest + [m for m in plan.fallbacks if m != picked and m not in rest]
    return ModelPlan(champion=picked, fallbacks=tuple(fallbacks), challenger=plan.challenger, challenger_pct=plan.challenger_pct,
                     selection_mode="champion", pool=(), picked_from=" | ".join(m[2] for m in plan.pool))


def challenger_selected(ticker: str, as_of_date: str, pct: float) -> bool:
    """
    Deterministic sampling: the same (ticker, date) is always in or out for a
    given percentage, so a re-run never adds or drops challenger rows and tests
    are reproducible. Buckets of 0.01% allow fractional percentages.
    """
    if pct <= 0:
        return False
    if pct >= 100:
        return True
    bucket = int(hashlib.sha1(f"{ticker.upper()}|{as_of_date}".encode(), usedforsecurity=False).hexdigest()[:8], 16) % 10_000  # nosemgrep: python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1 -- non-security bucketing key
    return bucket < pct * 100


def _failure_reason(result: SinglePrediction) -> str:
    if result.error == "timeout":
        return "timeout"
    if result.error == "no_valid_json":
        return "invalid_json"
    return f"failover_error: {result.error[:80]}"


# ── Public entry points ────────────────────────────────────────────────────────

async def run_apex(ticker: str, prompt: str, *, plan: ModelPlan | None = None, as_of_date: str | None = None) -> ModelResult | None:
    """
    Run the champion model for *ticker* (under a random pool, the model the ticker draws); on timeout / failover error / invalid
    JSON, try each fallback in order. Returns None if every model fails —
    caller skips, no placeholder written.
    """
    from datetime import date as _date
    plan = plan_for_ticker(plan or load_model_plan(), ticker, as_of_date or _date.today().isoformat())
    chain = [plan.champion, *plan.fallbacks]
    attempts: list[SinglePrediction] = []
    reason = ""
    prev_label = ""
    skip = _models_to_skip(chain)
    if skip:
        _log.info(f"  [apex] {ticker} — skipping {', '.join(sorted(skip))} (out of credit earlier; retried after "
                  f"{DEAD_MODEL_TTL_SECONDS / 60:.0f} min)", event_type="apex_skip_dead", ticker=ticker, models=sorted(skip))

    for i, (mid, prov, label) in enumerate(chain):
        role = ROLE_CHAMPION if i == 0 else ROLE_FALLBACK
        if label in skip:
            reason, prev_label = "skipped_out_of_credit", label
            continue
        why = (("random pick from " + plan.picked_from if plan.picked_from else "champion") if i == 0
               else f"fallback {i}/{len(chain) - 1} after {prev_label} {reason}")
        _log.info(
            f"  [apex] {ticker} — {label} ({why})",
            event_type="apex_model_select", ticker=ticker, model=label, role=role, reason=why,
        )
        result = await _call_model_with_timeout(mid, prov, label, prompt, ticker)
        attempts.append(result)

        if result.succeeded:
            _mark_alive(label)
            _log.info(
                f"  ✓ [apex] {ticker} — {label} ✓ ({result.latency_ms}ms, {role})",
                event_type="apex_complete", ticker=ticker, model=label,
                role=role, used_fallback=i > 0,
            )
            return ModelResult(
                merged=result.data, individuals=attempts,
                model_sources=[label],
                used_fallback=i > 0,
                fallback_model=label if i > 0 else "",
                role=role,
                fallback_reason=reason if i > 0 else "",
                selection=("random pick from " + plan.picked_from) if plan.picked_from else "champion",
            )

        reason, prev_label = _failure_reason(result), label
        _mark_if_out_of_credit(result)
        nxt = next((m[2] for m in chain[i + 1:] if m[2] not in skip), None)
        if nxt:
            _log.warning(
                f"  [apex] {ticker} — {label} {reason}, retrying with {nxt}",
                event_type="apex_retry", ticker=ticker,
                failed_model=label, retry_model=nxt, reason=result.error,
            )

    _log.error(
        f"  [apex] {ticker} — all {len(chain)} models failed — skipping",
        event_type="apex_exhausted", ticker=ticker,
        models=[a.display_name for a in attempts], skipped=sorted(skip),
        errors=[a.error[:120] for a in attempts],
    )
    return None


async def run_challenger(ticker: str, prompt: str, plan: ModelPlan) -> ModelResult | None:
    """
    One attempt with the plan's challenger model (no fallback: a challenger
    that fails simply produces no comparison row). None when the plan has no
    challenger or the call fails.
    """
    if plan.challenger is None:
        return None
    mid, prov, label = plan.challenger
    if label in _dead_labels():                                   # marked out of credit: do not pay for a call that will fail
        return None
    _log.info(
        f"  [apex] {ticker} — challenger {label} (champion {plan.champion[2]})",
        event_type="apex_challenger", ticker=ticker, model=label, role=ROLE_CHALLENGER,
        champion=plan.champion[2],
    )
    result = await _call_model_with_timeout(mid, prov, label, prompt, ticker)
    if not result.succeeded:
        _mark_if_out_of_credit(result)
        _log.warning(
            f"  [apex] {ticker} — challenger {label} {_failure_reason(result)} — no challenger row",
            event_type="apex_challenger", ticker=ticker, model=label, role=ROLE_CHALLENGER, reason=result.error,
        )
        return None
    return ModelResult(
        merged=result.data, individuals=[result], model_sources=[label],
        used_fallback=False, role=ROLE_CHALLENGER,
    )


# ── Internal helpers ───────────────────────────────────────────────────────────

async def _call_model_with_timeout(
    model_id: str, provider: str, display_name: str,
    prompt: str, ticker: str,
) -> SinglePrediction:
    """Wrap _call_model with a hard timeout; returns a failed result on expiry."""
    try:
        return await asyncio.wait_for(
            _call_model(model_id, provider, display_name, prompt, ticker),
            timeout=APEX_TIMEOUT,
        )
    except asyncio.TimeoutError:
        _log.warning(
            f"  [apex] {ticker} — {display_name} timed out after {APEX_TIMEOUT}s",
            event_type="apex_timeout", ticker=ticker, model=display_name,
        )
        return SinglePrediction(model_id, provider, display_name, {}, 0, False, "timeout")


async def _call_model(
    model_id: str, provider: str, display_name: str,
    prompt: str, ticker: str,
) -> SinglePrediction:
    """Single LiteLLM call with structured error handling."""
    t0 = time.time()
    try:
        resp = await litellm.acompletion(
            model=model_id,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            max_tokens=4000,
            response_format={"type": "json_object"},
        )
        latency = int((time.time() - t0) * 1000)
        raw     = resp.choices[0].message.content or ""
        parsed  = _parse_apex_json(raw)
        if parsed is None:
            _log.warning(
                f"  ⚠ [apex] {ticker} — {display_name}: no valid JSON in response",
                event_type="llm_call_error", model=display_name, ticker=ticker,
            )
            return SinglePrediction(model_id, provider, display_name,
                                    {}, latency, False, "no_valid_json")
        _log.info(
            f"  ⟳ [apex] {ticker} — {display_name} ✓ ({latency}ms)",
            event_type="llm_call_success", model=display_name,
            provider=provider, ticker=ticker, latency_ms=latency,
        )
        return SinglePrediction(model_id, provider, display_name, parsed, latency, True)

    except Exception as exc:
        latency = int((time.time() - t0) * 1000)
        if _is_failover_error(exc):
            _log.warning(
                f"  ⚠ [apex] {ticker} — {display_name} failed "
                f"({type(exc).__name__}: {str(exc)[:200]})",
                event_type="llm_call_error", model=display_name, provider=provider,
                error_type=type(exc).__name__, error=str(exc)[:200],
            )
            return SinglePrediction(model_id, provider, display_name,
                                    {}, latency, False,
                                    f"{type(exc).__name__}: {str(exc)[:200]}")
        raise


def _parse_apex_json(text: str) -> dict | None:
    """Extract the APEX JSON object from a model response, handling markdown fences.

    Scans all JSON objects in the text and returns the last valid one with a
    'recommendation' key — handles models that emit reasoning blobs before the
    final prediction object.
    """
    if not text:
        return None
    text = re.sub(r"```(?:json)?\s*|\s*```", "", text.strip())
    decoder    = json.JSONDecoder()
    last_valid: dict | None = None
    i = 0
    while i < len(text):
        idx = text.find("{", i)
        if idx == -1:
            break
        try:
            obj, end = decoder.raw_decode(text, idx)
            if isinstance(obj, dict) and "recommendation" in obj:
                horizons = obj.get("horizons")
                if horizons is None or (isinstance(horizons, list) and len(horizons) > 0):
                    last_valid = obj
            i = end
        except json.JSONDecodeError:
            i = idx + 1
    if last_valid is None:
        _log.warning(
            f"  [apex/json] parse failed — snippet: {text[:300]!r}",
            event_type="llm_call_error",
        )
    return last_valid
