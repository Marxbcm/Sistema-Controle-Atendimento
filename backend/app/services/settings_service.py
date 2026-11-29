from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import BusinessError
from app.core.time import is_within_expediente, now_local
from app.models.setting import Setting
from app.models.user import User
from app.services import audit_service


def default_settings() -> dict[str, tuple[str, str]]:
    cfg = get_settings()
    return {
        "expediente_inicio": (cfg.expediente_inicio, "Horário de abertura do expediente (HH:MM)"),
        "expediente_fim": (cfg.expediente_fim, "Horário de encerramento do expediente (HH:MM)"),
        "recall_interval_seconds": (
            str(cfg.recall_interval_seconds),
            "Segundos entre a 1ª chamada e a 2ª chamada / não comparecimento automático",
        ),
        "sla_sp_minutes": (
            str(cfg.sla_sp_minutes),
            "Tempo máximo desejado de espera para senhas prioritárias (minutos)",
        ),
        "simulation_enabled": (
            "true" if cfg.simulation_enabled else "false",
            "Habilita o modo de simulação de atendimentos",
        ),
        "simulation_interval_seconds": (
            str(cfg.simulation_interval_seconds),
            "Intervalo entre ações do modo de simulação (segundos)",
        ),
        "tm_sp_min": ("10", "TM mínimo da senha prioritária na simulação (minutos)"),
        "tm_sp_max": ("20", "TM máximo da senha prioritária na simulação (minutos)"),
        "tm_sg_min": ("2", "TM mínimo da senha geral na simulação (minutos)"),
        "tm_sg_max": ("8", "TM máximo da senha geral na simulação (minutos)"),
        "tm_se_curto_min": ("1", "TM curto da retirada de exames (minutos)"),
        "tm_se_longo_min": ("5", "TM longo da retirada de exames (minutos)"),
        "tm_se_longo_probabilidade": ("0.05", "Probabilidade do TM longo da retirada de exames"),
        "no_show_probabilidade": ("0.05", "Probabilidade de não comparecimento na simulação"),
    }


TIME_KEYS = {"expediente_inicio", "expediente_fim"}
INT_KEYS = {
    "recall_interval_seconds": 0,
    "sla_sp_minutes": 1,
    "simulation_interval_seconds": 5,
    "tm_sp_min": 1,
    "tm_sp_max": 1,
    "tm_sg_min": 1,
    "tm_sg_max": 1,
    "tm_se_curto_min": 1,
    "tm_se_longo_min": 1,
}
FLOAT_KEYS = {"tm_se_longo_probabilidade", "no_show_probabilidade"}
BOOL_KEYS = {"simulation_enabled"}


def ensure_defaults(db: Session) -> None:
    existing = {row.chave for row in db.scalars(select(Setting))}
    for key, (value, description) in default_settings().items():
        if key not in existing:
            db.add(Setting(chave=key, valor=value, descricao=description))


def get_all(db: Session) -> list[Setting]:
    ensure_defaults(db)
    db.flush()
    return list(db.scalars(select(Setting).order_by(Setting.chave)))


def get_value(db: Session, key: str) -> str:
    setting = db.get(Setting, key)
    if setting is not None:
        return setting.valor
    defaults = default_settings()
    if key in defaults:
        return defaults[key][0]
    raise BusinessError(f"Parâmetro desconhecido: {key}", status_code=400)


def get_int(db: Session, key: str) -> int:
    try:
        return int(float(get_value(db, key)))
    except ValueError as exc:
        raise BusinessError(f"Parâmetro inválido: {key}", status_code=500) from exc


def get_float(db: Session, key: str) -> float:
    try:
        return float(get_value(db, key))
    except ValueError as exc:
        raise BusinessError(f"Parâmetro inválido: {key}", status_code=500) from exc


def get_bool(db: Session, key: str) -> bool:
    return get_value(db, key).strip().lower() in {"1", "true", "sim", "yes", "on"}


def expediente_config(db: Session) -> tuple[str, str, bool]:
    inicio = get_value(db, "expediente_inicio")
    fim = get_value(db, "expediente_fim")
    aberto = is_within_expediente(inicio, fim, now_local())
    return inicio, fim, aberto


def validate_value(key: str, value: str) -> str:
    cleaned = value.strip()
    if key in TIME_KEYS:
        parts = cleaned.split(":")
        if len(parts) != 2 or not all(part.isdigit() for part in parts):
            raise BusinessError(f"Horário inválido para {key}. Use HH:MM.", status_code=422)
        hour, minute = int(parts[0]), int(parts[1])
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise BusinessError(f"Horário inválido para {key}. Use HH:MM.", status_code=422)
        return f"{hour:02d}:{minute:02d}"
    if key in INT_KEYS:
        if not cleaned.isdigit():
            raise BusinessError(f"Valor inteiro inválido para {key}.", status_code=422)
        integer_value = int(cleaned)
        if integer_value < INT_KEYS[key]:
            raise BusinessError(
                f"Valor de {key} deve ser maior ou igual a {INT_KEYS[key]}.", status_code=422
            )
        return str(integer_value)
    if key in FLOAT_KEYS:
        try:
            number = float(cleaned.replace(",", "."))
        except ValueError as exc:
            raise BusinessError(f"Valor numérico inválido para {key}.", status_code=422) from exc
        if not 0 <= number <= 1:
            raise BusinessError(f"Valor de {key} deve estar entre 0 e 1.", status_code=422)
        return f"{number:.4f}".rstrip("0").rstrip(".")
    if key in BOOL_KEYS:
        normalized = cleaned.lower()
        if normalized not in {"true", "false", "1", "0", "sim", "nao", "não"}:
            raise BusinessError(f"Valor booleano inválido para {key}.", status_code=422)
        return "true" if normalized in {"true", "1", "sim"} else "false"
    raise BusinessError(f"Parâmetro desconhecido: {key}", status_code=422)


def update_settings(
    db: Session,
    values: dict[str, str],
    *,
    actor: User,
) -> list[Setting]:
    defaults = default_settings()
    for key, value in values.items():
        if key not in defaults:
            raise BusinessError(f"Parâmetro desconhecido: {key}", status_code=422)
        cleaned = validate_value(key, value)
        setting = db.get(Setting, key)
        if setting is None:
            setting = Setting(chave=key, valor=cleaned, descricao=defaults[key][1])
            db.add(setting)
        else:
            setting.valor = cleaned
    audit_service.record(
        db,
        "CONFIGURACAO_ATUALIZADA",
        user=actor,
        detalhes={"chaves": sorted(values.keys())},
    )
    db.commit()
    return list(db.scalars(select(Setting).order_by(Setting.chave)))


def simulation_enabled(db: Session) -> bool:
    cfg = get_settings()
    return cfg.simulation_enabled and get_bool(db, "simulation_enabled")


def now_reference() -> datetime:
    return now_local()
