"""Holdings import (preview -> commit, via a server-side draft) and the ledger / history CSV imports. Validation lives in api.uploads; the
owner is always the session's (build_plan and commit_plan get the caller's context: the old Streamlit path built the plan without one)."""

from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile
from starlette.concurrency import run_in_threadpool

from api import imports_store, uploads
from api.errors import BadRequest, NotFoundProblem, ProblemException
from api.schemas.imports import (
    Broker, CsvSuggestion, ImportChoices, ImportCommitted, ImportPreview, LedgerImported, LedgerPreview, LedgerPreviewRow, PlanAccount,
)
from api.schemas.user_writes import Removed
from api.security.deps import make_ctx_dep
from portfolio_agent.services import account_service as acct_svc
from portfolio_agent.services import ledger_service as led
from portfolio_agent.services.context import RequestContext
from portfolio_agent.services.views.portfolio_view import masked_account_number
from portfolio_agent.tools import holdings_import as hi
from portfolio_agent.tools import ledger_csv_import as csvi

ctx_dep = make_ctx_dep("api:import")
router = APIRouter(prefix="/imports", tags=["imports"], dependencies=[Depends(ctx_dep)])

HOLDINGS_TYPES = ("csv", "xlsx", "pdf")          # legacy .xls is refused: its parser path is not zip-guardable
LEDGER_TYPES = ("csv",)


class Unreadable(ProblemException):
    status = 422
    type_ = "urn:apex:problem:unreadable-file"


def _own_account_ids(ctx: RequestContext) -> set[int]:
    return {a["account_id"] for a in acct_svc.list_accounts_for(ctx, include_archived=True)}


def _own_account(ctx: RequestContext, account_id: int) -> None:
    if account_id not in _own_account_ids(ctx):
        raise NotFoundProblem("Not found.")


# ── holdings ─────────────────────────────────────────────────────────────────
def _options(ctx: RequestContext, c: ImportChoices) -> hi.ImportOptions:
    own = _own_account_ids(ctx)
    if any(v not in own for v in c.account_map.values()):
        raise NotFoundProblem("Not found.")                                  # mapping onto someone else's account id
    return hi.ImportOptions(remove_missing=c.remove_missing, funds={k: v.model_dump(exclude_none=True) for k, v in c.funds.items()},
                            account_map=dict(c.account_map))


def _preview(draft_id: str, parsed: hi.ParsedUpload, ctx: RequestContext, c: ImportChoices) -> ImportPreview:
    base = dict(draft_id=draft_id, broker=parsed.broker, filename=(parsed.filename or "")[:200], statement_date=parsed.statement_date,
                is_statement=parsed.statement is not None, warnings=[str(w)[:300] for w in parsed.warnings][:50])
    missing = [g for g in parsed.unnamed_groups if not (c.labels.get(g) or "").strip()]
    if missing:
        return ImportPreview(status="needs_labels", unnamed_groups=[g[:120] for g in missing][:50], **base)
    try:
        plan = hi.build_plan(parsed, c.labels, context=ctx, options=_options(ctx, c))
    except (ProblemException, LookupError):
        raise
    except ValueError:
        raise Unreadable("The file could not be turned into an import plan.") from None
    accounts = []
    for a in plan.accounts:
        rec = a.reconciliation or {}
        accounts.append(PlanAccount(
            label=a.label[:200], broker=a.broker, account_masked=masked_account_number(a.account_number), account_id=a.account_id,
            matched_existing=a.matched_existing, positions=len(a.rows), added=[str(t) for t in a.added][:200],
            removed=[str(t) for t in a.removed][:200], updated=[str(u.get("ticker")) for u in a.updated][:200], unchanged=len(a.unchanged),
            cash_amount=a.cash_amount, ledger_managed=a.ledger_managed, ledger_matches=rec.get("matches") if a.ledger_managed else None,
            ledger_differences=rec.get("differences") if a.ledger_managed else None))
    return ImportPreview(status="ready", accounts=accounts, totals={k: int(v) for k, v in plan.totals.items()}, **base)


@router.post("/holdings", response_model=ImportPreview)
async def holdings_upload(file: Annotated[UploadFile, File()], broker: Annotated[Broker, Form()] = "other",
                          broker_name: Annotated[str | None, Form(max_length=40)] = None,
                          ctx: RequestContext = Depends(ctx_dep)) -> ImportPreview:
    """broker_name: only with broker="other": the name of the broker the file comes from ("Charles Schwab"). It becomes the account's broker."""
    if broker == "other" and (broker_name or "").strip():
        key = hi.broker_key(broker_name)
        if key == "other" and broker_name.strip().lower() != "other":
            raise BadRequest("Use letters or numbers in the broker name.")
        broker = key
    data = await uploads.read_capped(file)
    uploads.validate(data, file.filename, HOLDINGS_TYPES)
    name = "upload." + uploads._ext(file.filename)                          # the client's filename is never stored or echoed
    try:
        parsed = await run_in_threadpool(hi.parse_upload, data, name, broker)
    except ValueError:
        raise Unreadable("No holdings could be read from this file.") from None
    finally:
        del data
    if len(parsed.securities) + len(parsed.cash_rows) + len(parsed.ticker_less) > uploads.MAX_ROWS:
        raise uploads.BadUpload("The file has too many rows.")
    draft = imports_store.create(ctx.actor, parsed)
    return await run_in_threadpool(_preview, draft, parsed, ctx, ImportChoices())


def _draft(ctx: RequestContext, draft_id: str) -> hi.ParsedUpload:
    parsed = imports_store.load(ctx.actor, draft_id)
    if parsed is None:
        raise NotFoundProblem("Not found.")                                   # missing, expired, used, or another owner's
    return parsed


@router.post("/holdings/{draft_id}/preview", response_model=ImportPreview)
def holdings_preview(draft_id: str, body: ImportChoices, ctx: RequestContext = Depends(ctx_dep)) -> ImportPreview:
    return _preview(draft_id, _draft(ctx, draft_id), ctx, body)


@router.post("/holdings/{draft_id}/commit", response_model=ImportCommitted)
def holdings_commit(draft_id: str, body: ImportChoices, ctx: RequestContext = Depends(ctx_dep)) -> ImportCommitted:
    parsed = _draft(ctx, draft_id)
    prev = _preview(draft_id, parsed, ctx, body)
    if prev.status != "ready":
        raise BadRequest("Name the unnumbered accounts first.")
    plan = hi.build_plan(parsed, body.labels, context=ctx, options=_options(ctx, body))
    result = hi.commit_plan(plan, context=ctx)
    imports_store.delete(ctx.actor, draft_id)                                 # single use
    return ImportCommitted(run_id=result.run_id, broker=result.broker, accounts=[a[:200] for a in result.accounts][:100], added=result.added,
                           updated=result.updated, removed=result.removed, positions=result.positions, cash_accounts=result.cash_accounts,
                           statement_date=result.statement_date, unpriced=[str(t) for t in result.unpriced][:500], message=result.message[:2000])


@router.delete("/holdings/{draft_id}", response_model=Removed)
def holdings_discard(draft_id: str, ctx: RequestContext = Depends(ctx_dep)) -> Removed:
    _draft(ctx, draft_id)
    imports_store.delete(ctx.actor, draft_id)
    return Removed(removed=1)


# ── ledger / history CSV (deterministic parse, so the commit simply re-sends the same file) ─────────────────────
def _mapping(raw: str | None) -> dict:
    if raw is None or len(raw) > 4096:
        raise BadRequest("A column mapping is required.")
    try:
        m = json.loads(raw)
    except ValueError:
        raise BadRequest("The column mapping is not valid JSON.") from None
    if not isinstance(m, dict) or set(m) - set(csvi.FIELDS) or any(v is not None and (not isinstance(v, str) or len(v) > 120) for v in m.values()):
        raise BadRequest("The column mapping is not valid.")
    return m


async def _csv(file: UploadFile) -> bytes:
    data = await uploads.read_capped(file)
    uploads.validate(data, file.filename, LEDGER_TYPES)
    return data


def _rejected(exc: Exception) -> ProblemException:
    return Unreadable(str(exc)[:300])


@router.post("/ledger/{account_id}/suggest", response_model=CsvSuggestion)
async def ledger_suggest(account_id: int, file: Annotated[UploadFile, File()], ctx: RequestContext = Depends(ctx_dep)) -> CsvSuggestion:
    _own_account(ctx, account_id)
    data = await _csv(file)
    try:
        s = await run_in_threadpool(led.suggest_csv_mapping, data)
    except led.ImportRejected as exc:
        raise _rejected(exc) from None
    return CsvSuggestion(headers=[str(h)[:120] for h in s["headers"]][:100], mapping={k: v for k, v in s["mapping"].items()},
                         sample=[{str(k)[:120]: (None if v is None else str(v)[:200]) for k, v in r.items()} for r in s["sample"]], rows=s["rows"])


def _preview_rows(rows: list[dict]) -> tuple[list[LedgerPreviewRow], bool]:
    out = [LedgerPreviewRow(line=r["line"], status=r["status"], type=r.get("type"), trade_date=r.get("trade_date"), ticker=r.get("ticker"),
                            quantity=r.get("quantity"), cash_amount=r.get("cash_amount"), amount=r.get("amount"),
                            reason=(str(r["reason"])[:200] if r.get("reason") else None),
                            skip_reason=(str(r["skip_reason"])[:200] if r.get("skip_reason") else None),
                            errors=[str(e)[:200] for e in r.get("errors") or []][:20], warnings=[str(e)[:200] for e in r.get("warnings") or []][:20])
           for r in rows[:2000]]
    return out, len(rows) > 2000


@router.post("/ledger/{account_id}/preview", response_model=LedgerPreview)
async def ledger_preview(account_id: int, file: Annotated[UploadFile, File()], mapping: Annotated[str, Form(max_length=4096)],
                         ctx: RequestContext = Depends(ctx_dep)) -> LedgerPreview:
    _own_account(ctx, account_id)
    data, m = await _csv(file), _mapping(mapping)
    try:
        p = await run_in_threadpool(led.preview_transactions_csv, ctx, account_id, data, m)
    except (led.ImportRejected, csvi.CsvImportError) as exc:
        raise _rejected(exc) from None
    rows, trunc = _preview_rows(p["rows"])
    return LedgerPreview(account_id=account_id, summary={k: int(v) for k, v in p["summary"].items() if isinstance(v, (int, float))},
                         can_import=bool(p["can_import"]), dry_run_error=(str(p["dry_run_error"])[:300] if p["dry_run_error"] else None),
                         rows=rows, truncated=trunc)


@router.post("/ledger/{account_id}/commit", response_model=LedgerImported)
async def ledger_commit(account_id: int, file: Annotated[UploadFile, File()], mapping: Annotated[str, Form(max_length=4096)],
                        ctx: RequestContext = Depends(ctx_dep)) -> LedgerImported:
    _own_account(ctx, account_id)
    data, m = await _csv(file), _mapping(mapping)
    try:
        r = await run_in_threadpool(led.import_transactions_csv, ctx, account_id, data, m)
    except (led.ImportRejected, csvi.CsvImportError) as exc:
        raise _rejected(exc) from None
    return LedgerImported(run_id=r.get("run_id"), imported=int(r.get("imported") or 0), skipped=int(r.get("skipped") or 0),
                          missing_clearance=len(r.get("missing_clearance") or []) if not isinstance(r.get("missing_clearance"), int) else r["missing_clearance"],
                          warnings=[str(w)[:200] for w in r.get("warnings") or []][:50])


@router.post("/history/{account_id}/preview", response_model=LedgerPreview)
async def history_preview(account_id: int, file: Annotated[UploadFile, File()], mapping: Annotated[str, Form(max_length=4096)],
                          ctx: RequestContext = Depends(ctx_dep)) -> LedgerPreview:
    _own_account(ctx, account_id)
    data, m = await _csv(file), _mapping(mapping)
    try:
        p = await run_in_threadpool(led.preview_history_csv, ctx, account_id, data, m)
    except (led.ImportRejected, csvi.CsvImportError) as exc:
        raise _rejected(exc) from None
    rows, trunc = _preview_rows(p["rows"])
    return LedgerPreview(account_id=account_id, summary={k: int(v) for k, v in p["summary"].items() if isinstance(v, (int, float))},
                         can_import=bool(p["can_save"]), rows=rows, truncated=trunc)


@router.post("/history/{account_id}/commit", response_model=LedgerImported)
async def history_commit(account_id: int, file: Annotated[UploadFile, File()], mapping: Annotated[str, Form(max_length=4096)],
                         ctx: RequestContext = Depends(ctx_dep)) -> LedgerImported:
    _own_account(ctx, account_id)
    data, m = await _csv(file), _mapping(mapping)
    try:
        r = await run_in_threadpool(led.import_history_csv, ctx, account_id, data, m)
    except (led.ImportRejected, csvi.CsvImportError) as exc:
        raise _rejected(exc) from None
    return LedgerImported(run_id=r.get("run_id"), saved=int(r.get("saved") or 0), duplicates=int(r.get("duplicates") or 0),
                          skipped=int(r.get("skipped") or 0))
