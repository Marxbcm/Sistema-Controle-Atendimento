from __future__ import annotations

from collections.abc import Callable

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ForbiddenError, UnauthorizedError
from app.core.rate_limit import enforce_rate_limit
from app.db.session import get_db
from app.models.enums import UserRole
from app.models.user import User
from app.services import auth_service

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise UnauthorizedError("Autenticação necessária.", code="nao_autenticado")
    return auth_service.user_from_access_token(db, credentials.credentials)


def require_roles(*roles: UserRole) -> Callable[..., User]:
    def dependency(user: User = Depends(get_current_user)) -> User:
        if user.papel not in roles:
            raise ForbiddenError(
                "Seu perfil não tem permissão para esta operação.", code="perfil_sem_permissao"
            )
        return user

    return dependency


require_gestor = require_roles(UserRole.GESTOR)


def totem_rate_limit(request: Request) -> None:
    cfg = get_settings()
    enforce_rate_limit(request, "totem", cfg.totem_rate_limit_per_minute)


def login_rate_limit(request: Request) -> None:
    cfg = get_settings()
    enforce_rate_limit(request, "login", cfg.login_rate_limit_per_minute)
