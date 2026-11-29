from __future__ import annotations

from datetime import timedelta

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import BusinessError, ForbiddenError, UnauthorizedError
from app.core.security import (
    access_token_expires_in,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.core.time import now_utc
from app.models.user import User
from app.repositories import users as users_repo
from app.schemas.auth import TokenResponse
from app.schemas.user import UserOut
from app.services import audit_service

_DUMMY_HASH = hash_password("dummy-password-for-timing")


def _token_response(user: User) -> TokenResponse:
    return TokenResponse(
        access_token=create_access_token(user.id, user.papel),
        refresh_token=create_refresh_token(user.id, user.papel),
        expires_in=access_token_expires_in(),
        user=UserOut.model_validate(user),
    )


def authenticate(db: Session, login: str, senha: str) -> TokenResponse:
    cfg = get_settings()
    user = users_repo.get_by_login(db, login)
    if user is None:
        verify_password(senha, _DUMMY_HASH)
        audit_service.record(
            db,
            "LOGIN_FALHA",
            detalhes={"login": login, "motivo": "usuario_inexistente"},
        )
        db.commit()
        raise UnauthorizedError("Login ou senha inválidos.", code="credenciais_invalidas")

    if not user.ativo:
        audit_service.record(db, "LOGIN_FALHA", user=user, detalhes={"motivo": "usuario_inativo"})
        db.commit()
        raise ForbiddenError("Usuário inativo. Procure o gestor.", code="usuario_inativo")

    if user.locked_until and user.locked_until > now_utc():
        remaining = int((user.locked_until - now_utc()).total_seconds() // 60) + 1
        raise BusinessError(
            f"Usuário bloqueado por tentativas inválidas. Tente novamente em {remaining} min.",
            status_code=423,
            code="usuario_bloqueado",
        )

    if not verify_password(senha, user.senha_hash):
        user.failed_attempts += 1
        blocked = user.failed_attempts >= cfg.login_max_attempts
        if blocked:
            user.locked_until = now_utc() + timedelta(minutes=cfg.login_lockout_minutes)
            user.failed_attempts = 0
        audit_service.record(
            db,
            "LOGIN_FALHA",
            user=user,
            detalhes={"motivo": "senha_invalida", "bloqueado": blocked},
        )
        db.commit()
        if blocked:
            raise BusinessError(
                "Muitas tentativas inválidas. Usuário bloqueado temporariamente.",
                status_code=423,
                code="usuario_bloqueado",
            )
        raise UnauthorizedError("Login ou senha inválidos.", code="credenciais_invalidas")

    user.failed_attempts = 0
    user.locked_until = None
    audit_service.record(db, "LOGIN_SUCESSO", user=user)
    db.commit()
    return _token_response(user)


def refresh(db: Session, refresh_token: str) -> TokenResponse:
    payload = decode_token(refresh_token, expected_type="refresh")
    user_id = payload.get("sub")
    if not user_id or not str(user_id).isdigit():
        raise UnauthorizedError("Token inválido.", code="token_invalido")
    user = users_repo.get_by_id(db, int(user_id))
    if user is None or not user.ativo:
        raise UnauthorizedError("Usuário não encontrado ou inativo.", code="usuario_invalido")
    return _token_response(user)


def user_from_access_token(db: Session, token: str) -> User:
    payload = decode_token(token, expected_type="access")
    user_id = payload.get("sub")
    if not user_id or not str(user_id).isdigit():
        raise UnauthorizedError("Token inválido.", code="token_invalido")
    user = users_repo.get_by_id(db, int(user_id))
    if user is None or not user.ativo:
        raise UnauthorizedError("Usuário não encontrado ou inativo.", code="usuario_invalido")
    return user
