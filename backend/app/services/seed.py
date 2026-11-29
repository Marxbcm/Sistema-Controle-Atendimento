from __future__ import annotations

import argparse
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.counter import Counter
from app.models.enums import UserRole
from app.models.user import User
from app.services import settings_service

logger = logging.getLogger(__name__)


def seed_database(db: Session, *, reset_passwords: bool = False) -> dict[str, list[str]]:
    cfg = get_settings()
    created: dict[str, list[str]] = {"users": [], "counters": [], "settings": []}

    settings_service.ensure_defaults(db)
    created["settings"] = ["padrões verificados"]

    seeds = [
        (
            cfg.seed_gestor_login,
            cfg.seed_gestor_nome,
            cfg.seed_gestor_password,
            UserRole.GESTOR,
        ),
        (
            cfg.seed_atendente_login,
            cfg.seed_atendente_nome,
            cfg.seed_atendente_password,
            UserRole.ATENDENTE,
        ),
    ]
    for login, nome, password, role in seeds:
        user = db.scalar(select(User).where(User.login == login))
        if user is None:
            db.add(
                User(
                    nome=nome,
                    login=login,
                    senha_hash=hash_password(password),
                    papel=role,
                    ativo=True,
                )
            )
            created["users"].append(login)
        elif reset_passwords:
            user.senha_hash = hash_password(password)
            user.failed_attempts = 0
            user.locked_until = None

    for number in cfg.seed_counter_numbers:
        counter = db.scalar(select(Counter).where(Counter.numero == number))
        if counter is None:
            db.add(Counter(numero=number, ativo=True))
            created["counters"].append(str(number))

    db.commit()
    return created


def main() -> None:
    configure_logging()
    parser = argparse.ArgumentParser(description="Cria dados iniciais do sistema")
    parser.add_argument(
        "--reset-passwords",
        action="store_true",
        help="Redefine as senhas dos usuários iniciais para os valores do .env",
    )
    args = parser.parse_args()

    with SessionLocal() as db:
        result = seed_database(db, reset_passwords=args.reset_passwords)

    cfg = get_settings()
    print("Seed concluído.")
    print(f"Usuários criados: {', '.join(result['users']) or 'nenhum (já existiam)'}")
    print(f"Guichês criados: {', '.join(result['counters']) or 'nenhum (já existiam)'}")
    print("")
    print("Credenciais iniciais:")
    print(f"  Gestor:    {cfg.seed_gestor_login} / {cfg.seed_gestor_password}")
    print(f"  Atendente: {cfg.seed_atendente_login} / {cfg.seed_atendente_password}")
    print("")
    print("Altere as senhas em produção (variáveis SEED_* no .env).")


if __name__ == "__main__":
    main()
