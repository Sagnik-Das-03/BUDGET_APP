from datetime import date as date_type
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import kpi_formula
from app.api.dashboard import _resolve_range
from app.dashboard import calculations as calc
from app.db import get_session
from app.repositories.category_groups import CategoryGroupRepository
from app.repositories.kpis import FORMATS, KpiRepository
from app.schemas import KpiIn, KpiOut, KpiValueOut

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
         "hint": "Income minus all spending"},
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
        raise HTTPException(400, str(e)) from e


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
    d_from, d_to = _resolve_range(range, date_from, date_to)
    totals = calc.totals(session, d_from, d_to)
    names = calc.kpi_variables(totals)
    out = []
    for kpi in KpiRepository(session).list():
        value, error = kpi_formula.evaluate(kpi.formula, names)
        if value is not None and kpi.format == "pct_of_income":
            value, error = (round(value / totals["income"], 4), None) if totals["income"] else (None, "No income this period")
        out.append({"id": kpi.id, "name": kpi.name, "formula": kpi.formula, "format": kpi.format,
                    "description": kpi.description, "value": value, "error": error})
    return out
