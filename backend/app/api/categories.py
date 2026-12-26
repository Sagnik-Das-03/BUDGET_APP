from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.models import Category
from app.repositories.categories import CategoryRepository
from app.schemas import CategoryIn, CategoryOut

router = APIRouter(prefix="/api/categories", tags=["categories"])


def _not_transfer(session: Session, category_id: int) -> None:
    """The phone and the Sheet know Transfer by its name, and it means one thing."""
    cat = session.get(Category, category_id)
    if cat is not None and cat.is_transfer:
        raise HTTPException(400, "Transfer is built in: it can't be renamed, removed or moved to a group.")


@router.get("", response_model=list[CategoryOut])
def list_categories(include_inactive: bool = False, session: Session = Depends(get_session)):
    from app.dashboard.calculations import refund_categories
    cats = CategoryRepository(session).list(include_inactive=include_inactive)
    refunds = refund_categories(session, {c.id: c for c in cats})
    fields = ("id", "name", "color_hex", "is_active", "counts_as_expense", "is_essential", "is_income", "is_transfer", "group_id")
    return [CategoryOut(**{f: getattr(c, f) for f in fields}, refunds=c.id in refunds) for c in cats]  # pydantic 1 and 2 alike


@router.post("", response_model=CategoryOut)
def add_category(payload: CategoryIn, session: Session = Depends(get_session)):
    cat = CategoryRepository(session).add(payload.name, payload.color_hex)
    session.commit()
    return cat


@router.put("/{category_id}", response_model=CategoryOut)
def update_category(category_id: int, payload: CategoryIn, session: Session = Depends(get_session)):
    cat = session.get(Category, category_id)
    if cat is not None and cat.is_transfer and payload.name != cat.name:
        _not_transfer(session, category_id)
    repo = CategoryRepository(session)
    cat = repo.rename(category_id, payload.name)
    if not cat:
        raise HTTPException(404, "Category not found")
    repo.set_color(category_id, payload.color_hex)
    session.commit()
    return cat


@router.delete("/{category_id}")
def deactivate_category(category_id: int, session: Session = Depends(get_session)):
    _not_transfer(session, category_id)
    cat = CategoryRepository(session).deactivate(category_id)
    if not cat:
        raise HTTPException(404, "Category not found")
    session.commit()
    return {"ok": True}


@router.put("/{category_id}/counts_as_expense", response_model=CategoryOut)
def set_counts_as_expense(category_id: int, counts_as_expense: bool, session: Session = Depends(get_session)):
    _not_transfer(session, category_id)
    cat = CategoryRepository(session).set_counts_as_expense(category_id, counts_as_expense)
    if not cat:
        raise HTTPException(404, "Category not found")
    session.commit()
    return cat


@router.put("/{category_id}/is_essential", response_model=CategoryOut)
def set_is_essential(category_id: int, is_essential: bool, session: Session = Depends(get_session)):
    cat = CategoryRepository(session).set_is_essential(category_id, is_essential)
    if not cat:
        raise HTTPException(404, "Category not found")
    session.commit()
    return cat


@router.put("/{category_id}/group", response_model=CategoryOut)
def set_group(category_id: int, group_key: str, session: Session = Depends(get_session)):
    """Moves a category into another group; its counts_as_expense follows the
    group, so every past transaction in it moves bucket too."""
    _not_transfer(session, category_id)
    cat = CategoryRepository(session).set_group(category_id, group_key)
    if not cat:
        raise HTTPException(404, "Category or group not found")
    session.commit()
    return cat
