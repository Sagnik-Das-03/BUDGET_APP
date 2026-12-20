from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.repositories.category_groups import CategoryGroupRepository
from app.schemas import CategoryGroupIn, CategoryGroupOut, CategoryGroupUpdate

router = APIRouter(prefix="/api/category_groups", tags=["category_groups"])


def _out(repo: CategoryGroupRepository, group, counts=None) -> dict:
    counts = counts if counts is not None else repo.category_counts()
    # Not model_validate(): the phone's Pydantic is version 1 and doesn't have it.
    return {**{f: getattr(group, f) for f in ("id", "key", "name", "color_hex", "counts_as_expense", "built_in")},
            "category_count": counts.get(group.id, 0)}


@router.get("", response_model=list[CategoryGroupOut])
def list_groups(session: Session = Depends(get_session)):
    repo = CategoryGroupRepository(session)
    counts = repo.category_counts()
    return [_out(repo, g, counts) for g in repo.list()]


@router.post("", response_model=CategoryGroupOut)
def create_group(payload: CategoryGroupIn, session: Session = Depends(get_session)):
    repo = CategoryGroupRepository(session)
    if any(g.name.lower() == payload.name.strip().lower() for g in repo.list()):
        raise HTTPException(409, f'A group called "{payload.name.strip()}" already exists')
    group = repo.create(payload.name, payload.color_hex, payload.counts_as_expense)
    session.commit()
    return _out(repo, group)


@router.put("/{group_id}", response_model=CategoryGroupOut)
def update_group(group_id: int, payload: CategoryGroupUpdate, session: Session = Depends(get_session)):
    repo = CategoryGroupRepository(session)
    group = repo.get(group_id)
    if not group:
        raise HTTPException(404, "Group not found")
    if group.built_in and payload.counts_as_expense is not None and payload.counts_as_expense != group.counts_as_expense:
        raise HTTPException(400, "Whether a built-in group counts as spending can't be changed")
    repo.update(group, name=payload.name, color_hex=payload.color_hex, counts_as_expense=payload.counts_as_expense)
    session.commit()
    return _out(repo, group)


@router.delete("/{group_id}")
def delete_group(group_id: int, session: Session = Depends(get_session)):
    repo = CategoryGroupRepository(session)
    group = repo.get(group_id)
    if not group:
        raise HTTPException(404, "Group not found")
    if group.built_in:
        raise HTTPException(400, "Built-in groups can't be deleted")
    in_use = repo.category_counts().get(group.id, 0)
    if in_use:
        raise HTTPException(409, f"Move its {in_use} categor{'y' if in_use == 1 else 'ies'} to another group first")
    repo.delete(group)
    session.commit()
    return {"ok": True}
