from __future__ import annotations

from datetime import datetime

from pydantic import Field

from app.models.enums import UserRole
from app.schemas.common import APIModel


class UserOut(APIModel):
    id: int
    nome: str
    login: str
    papel: UserRole
    ativo: bool
    criado_em: datetime


class UserCreate(APIModel):
    nome: str = Field(min_length=2, max_length=120)
    login: str = Field(min_length=3, max_length=60, pattern=r"^[A-Za-z0-9._-]+$")
    senha: str = Field(min_length=8, max_length=128)
    papel: UserRole = UserRole.ATENDENTE
    ativo: bool = True


class UserUpdate(APIModel):
    nome: str | None = Field(default=None, min_length=2, max_length=120)
    login: str | None = Field(
        default=None, min_length=3, max_length=60, pattern=r"^[A-Za-z0-9._-]+$"
    )
    senha: str | None = Field(default=None, min_length=8, max_length=128)
    papel: UserRole | None = None
    ativo: bool | None = None
