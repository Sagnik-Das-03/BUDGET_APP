from datetime import date as date_type, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.dashboard import kpi_formula, ranges
from app.dashboard import calculations as calc
from app.core.db import get_session
from app.repositories.category_groups import CategoryGroupRepository
from app.repositories.kpis import FORMATS, KpiRepository
from app.schemas import KpiIn, KpiOut, KpiPreviewOut, KpiValueOut

router = APIRouter(prefix="/api/kpis", tags=["kpis"])


def _variable_names(session: Session) -> list[dict]:
    """Labels are what the formula builder shows, so they must be tellable
    apart: "expenses" (every spending group - the Expenses tile) and the
    built-in "expense" group (only the categories in that one group) would
    otherwise both read as "Expenses"."""
    totals = [
        {"name": "income", "label": "Income", "kind": "total",
         "hint": "All income this period"},
        {"name": "expenses", "label": "All spending", "kind": "total",
         "hint": "Every group that counts as spending - the Expenses tile"},
        {"name": "net", "label": "Net Savings", "kind": "total",
         "hint": "Income minus all spending, plus money moved in from your other profiles, minus money moved out"},
    ]
    groups = [
        {"name": g.key, "kind": "group",
         "label": f"{g.name} group only" if g.key == "expense" else g.name,
         "hint": ("Spending" if g.counts_as_expense else "Set aside") + f" - categories in the {g.name} group"}
        for g in CategoryGroupRepository(session).list()
    ]
    return totals + groups


def _check(payload: KpiIn, session: Session) -> None:
    if payload.format not in FORMATS:
        raise HTTPException(400, f"format must be one of {', '.join(FORMATS)}")
    try:
        kpi_formula.validate(payload.formula, {v["name"] for v in _variable_names(session)})
    except kpi_formula.FormulaError as e:
        raise HTTPException(400, e.text) from e
    if payload.format == "percent" and not kpi_formula.is_share(payload.formula):
        raise HTTPException(400, "A % needs a division, such as Savings ÷ Income. An amount can be shown as % of income.")


def _work_out(formula: str, format: str, totals: dict) -> dict:
    value, error = kpi_formula.evaluate(formula, calc.kpi_variables(totals))
    if value is None:
        return {"value": None, "error": error}
    if format == "money":
        return {"value": round(value, 2), "error": None}
    # A formula that is a share already must not be divided by income again.
    if format == "pct_of_income" and not kpi_formula.is_share(formula):
        if not totals["income"]:
            return {"value": None, "error": "No income this period"}
        value /= totals["income"]
    return {"value": round(value, 4), "error": None}


@router.get("/variables")
def variables(session: Session = Depends(get_session)):
    """The names a formula may use - shown as clickable chips in Settings."""
    return _variable_names(session)


@router.get("", response_model=list[KpiOut])
def list_kpis(session: Session = Depends(get_session)):
    return KpiRepository(session).list()


@router.post("", response_model=KpiOut)
def create_kpi(payload: KpiIn, session: Session = Depends(get_session)):
    _check(payload, session)
    kpi = KpiRepository(session).create(payload.name, payload.formula, payload.format, payload.description)
    session.commit()
    return kpi


@router.put("/{kpi_id}", response_model=KpiOut)
def update_kpi(kpi_id: int, payload: KpiIn, session: Session = Depends(get_session)):
    repo = KpiRepository(session)
    kpi = repo.get(kpi_id)
    if not kpi:
        raise HTTPException(404, "KPI not found")
    _check(payload, session)
    repo.update(kpi, payload.name, payload.formula, payload.format, payload.description)
    session.commit()
    return kpi


@router.delete("/{kpi_id}")
def delete_kpi(kpi_id: int, session: Session = Depends(get_session)):
    repo = KpiRepository(session)
    kpi = repo.get(kpi_id)
    if not kpi:
        raise HTTPException(404, "KPI not found")
    repo.delete(kpi)
    session.commit()
    return {"ok": True}


@router.get("/values", response_model=list[KpiValueOut])
def kpi_values(range: str = "this_month", date_from: Optional[date_type] = None, date_to: Optional[date_type] = None,
               session: Session = Depends(get_session)):
    """Every custom KPI worked out for the same range as /api/dashboard/summary.
    A formula that fails for this period (e.g. a group was deleted, or it
    divides by a zero total) comes back with `error` set instead of a value."""
    d_from, d_to = ranges.resolve_range(range, date_from, date_to)
    totals = calc.totals(session, d_from, d_to)
    return [{"id": kpi.id, "name": kpi.name, "formula": kpi.formula, "format": kpi.format,
             "description": kpi.description, **_work_out(kpi.formula, kpi.format, totals)}
            for kpi in KpiRepository(session).list()]


@router.get("/preview", response_model=KpiPreviewOut)
def preview(formula: str, format: str = "money", session: Session = Depends(get_session)):
    """What a formula gives before it is saved. Last month too: the current one
    may not have its income yet."""
    try:
        is_share = kpi_formula.is_share(formula)
    except kpi_formula.FormulaError as e:
        raise HTTPException(400, e.text) from e
    start, end = ranges.range_this_month()
    last = start - timedelta(days=1)
    return {"is_share": is_share,
            "this_month": _work_out(formula, format, calc.totals(session, start, end)),
            "last_month": _work_out(formula, format, calc.totals(session, last.replace(day=1), last))}
