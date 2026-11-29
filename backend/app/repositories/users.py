from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User


def get_by_id(db: Session, user_id: int, *, for_update: bool = False) -> User | None:
    query = select(User).where(User.id == user_id)
    if for_update:
        query = query.with_for_update()
    return db.scalar(query)


def get_by_login(db: Session, login: str) -> User | None:
    return db.scalar(select(User).where(User.login == login))


def list_users(db: Session) -> list[User]:
    return list(db.scalars(select(User).order_by(User.nome)))
