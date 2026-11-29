from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_gestor
from app.core.errors import ConflictError, NotFoundError
from app.core.security import hash_password
from app.db.session import get_db
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.user import UserCreate, UserOut, UserUpdate
from app.services import audit_service

router = APIRouter(prefix="/users", tags=["Atendentes (Gestor)"])


def _active_gestores(db: Session) -> int:
    return int(
        db.scalar(
            select(func.count(User.id)).where(
                User.papel == UserRole.GESTOR, User.ativo.is_(True)
            )
        )
        or 0
    )


def _get_user(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise NotFoundError("Usuário não encontrado.")
    return user


@router.get("", response_model=list[UserOut])
def list_users(
    actor: User = Depends(require_gestor),
    db: Session = Depends(get_db),
) -> list[User]:
    return list(db.scalars(select(User).order_by(User.nome)))


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    actor: User = Depends(require_gestor),
    db: Session = Depends(get_db),
) -> User:
    if db.scalar(select(User).where(User.login == payload.login)):
        raise ConflictError("Já existe um usuário com este login.", code="login_duplicado")
    user = User(
        nome=payload.nome,
        login=payload.login,
        senha_hash=hash_password(payload.senha),
        papel=payload.papel,
        ativo=payload.ativo,
    )
    db.add(user)
    db.flush()
    audit_service.record(
        db,
        "USUARIO_CRIADO",
        user=actor,
        detalhes={"usuario_id": user.id, "login": user.login, "papel": user.papel.value},
    )
    db.commit()
    return user


@router.put("/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    payload: UserUpdate,
    actor: User = Depends(require_gestor),
    db: Session = Depends(get_db),
) -> User:
    user = _get_user(db, user_id)
    changes = payload.model_dump(exclude_unset=True)
    password = changes.pop("senha", None)
    if (
        "login" in changes
        and changes["login"] != user.login
        and db.scalar(select(User).where(User.login == changes["login"]))
    ):
        raise ConflictError("Já existe um usuário com este login.", code="login_duplicado")
    deactivating_gestor = (
        user.papel == UserRole.GESTOR
        and user.ativo
        and (
            changes.get("ativo") is False
            or ("papel" in changes and changes["papel"] != UserRole.GESTOR)
        )
    )
    if deactivating_gestor and _active_gestores(db) <= 1:
        raise ConflictError(
            "É necessário manter ao menos um gestor ativo.", code="ultimo_gestor"
        )
    if user.id == actor.id and changes.get("ativo") is False:
        raise ConflictError("Você não pode desativar o próprio usuário.", code="auto_desativacao")

    for field, value in changes.items():
        setattr(user, field, value)
    if password:
        user.senha_hash = hash_password(password)
    audit_service.record(
        db,
        "USUARIO_ATUALIZADO",
        user=actor,
        detalhes={"usuario_id": user.id, "campos": sorted(changes.keys())},
    )
    db.commit()
    return user


@router.delete("/{user_id}", response_model=UserOut)
def deactivate_user(
    user_id: int,
    actor: User = Depends(require_gestor),
    db: Session = Depends(get_db),
) -> User:
    user = _get_user(db, user_id)
    if user.id == actor.id:
        raise ConflictError("Você não pode desativar o próprio usuário.", code="auto_desativacao")
    if user.papel == UserRole.GESTOR and user.ativo and _active_gestores(db) <= 1:
        raise ConflictError(
            "É necessário manter ao menos um gestor ativo.", code="ultimo_gestor"
        )
    user.ativo = False
    audit_service.record(
        db,
        "USUARIO_DESATIVADO",
        user=actor,
        detalhes={"usuario_id": user.id, "login": user.login},
    )
    db.commit()
    return user
