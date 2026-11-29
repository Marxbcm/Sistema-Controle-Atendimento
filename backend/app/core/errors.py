from __future__ import annotations

from typing import Any


class BusinessError(Exception):
    status_code = 400
    code = "regra_de_negocio"

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        code: str | None = None,
        details: Any = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if status_code is not None:
            self.status_code = status_code
        if code is not None:
            self.code = code
        self.details = details
        self.headers = headers


class UnauthorizedError(BusinessError):
    status_code = 401
    code = "nao_autenticado"


class ForbiddenError(BusinessError):
    status_code = 403
    code = "acesso_negado"


class NotFoundError(BusinessError):
    status_code = 404
    code = "nao_encontrado"


class ConflictError(BusinessError):
    status_code = 409
    code = "conflito"


class ServiceUnavailableError(BusinessError):
    status_code = 503
    code = "servico_indisponivel"
