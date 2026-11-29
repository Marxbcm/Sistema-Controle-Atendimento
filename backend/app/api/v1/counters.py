from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_gestor
from app.core.errors import ConflictError, NotFoundError
from app.db.session import get_db
from app.models.counter import Counter
from app.models.user import User
from app.schemas.counter import CounterCreate, CounterOut, CounterUpdate
from app.services import audit_service

router = APIRouter(prefix="/counters", tags=["Guichês"])


def _get_counter(db: Session, counter_id: int) -> Counter:
    counter = db.get(Counter, counter_id)
    if counter is None:
        raise NotFoundError("Guichê não encontrado.")
    return counter


@router.get("", response_model=list[CounterOut])
def list_counters(
    somente_ativos: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Counter]:
    query = select(Counter).order_by(Counter.numero)
    if somente_ativos:
        query = query.where(Counter.ativo.is_(True))
    return list(db.scalars(query))


@router.post("", response_model=CounterOut, status_code=status.HTTP_201_CREATED)
def create_counter(
    payload: CounterCreate,
    actor: User = Depends(require_gestor),
    db: Session = Depends(get_db),
) -> Counter:
    if db.scalar(select(Counter).where(Counter.numero == payload.numero)):
        raise ConflictError("Já existe um guichê com este número.", code="numero_duplicado")
    counter = Counter(numero=payload.numero, ativo=payload.ativo)
    db.add(counter)
    db.flush()
    audit_service.record(
        db,
        "GUICHE_CRIADO",
        user=actor,
        counter=counter,
        detalhes={"numero": counter.numero},
    )
    db.commit()
    return counter


@router.put("/{counter_id}", response_model=CounterOut)
def update_counter(
    counter_id: int,
    payload: CounterUpdate,
    actor: User = Depends(require_gestor),
    db: Session = Depends(get_db),
) -> Counter:
    counter = _get_counter(db, counter_id)
    changes = payload.model_dump(exclude_unset=True)
    if (
        "numero" in changes
        and changes["numero"] != counter.numero
        and db.scalar(select(Counter).where(Counter.numero == changes["numero"]))
    ):
        raise ConflictError("Já existe um guichê com este número.", code="numero_duplicado")
    for field, value in changes.items():
        setattr(counter, field, value)
    audit_service.record(
        db,
        "GUICHE_ATUALIZADO",
        user=actor,
        counter=counter,
        detalhes={"numero": counter.numero, "campos": sorted(changes.keys())},
    )
    db.commit()
    return counter


@router.delete("/{counter_id}", response_model=CounterOut)
def deactivate_counter(
    counter_id: int,
    actor: User = Depends(require_gestor),
    db: Session = Depends(get_db),
) -> Counter:
    counter = _get_counter(db, counter_id)
    counter.ativo = False
    audit_service.record(
        db,
        "GUICHE_DESATIVADO",
        user=actor,
        counter=counter,
        detalhes={"numero": counter.numero},
    )
    db.commit()
    return counter
