from __future__ import annotations

from datetime import date

from app.models.enums import TicketType
from app.schemas.common import APIModel
from app.schemas.report import SummaryOut, TypeSummaryOut


class WaitMetricOut(APIModel):
    tipo: TicketType
    media_min: float | None = None
    p50_min: float | None = None
    p95_min: float | None = None
    amostra: int = 0


class TMMetricOut(APIModel):
    tipo: TicketType
    media_min: float | None = None
    esperado_min: float
    amostra: int = 0


class CounterMetricOut(APIModel):
    counter_numero: int
    atendimentos: int = 0
    tm_media_min: float | None = None


class HourMetricOut(APIModel):
    hora: int
    emitidas: int = 0
    atendidas: int = 0


class RotationMetricOut(APIModel):
    chamadas: int = 0
    aderentes: int = 0
    percentual: float = 100.0


class DashboardOut(APIModel):
    data: date
    resumo: SummaryOut
    por_tipo: list[TypeSummaryOut]
    espera_por_tipo: list[WaitMetricOut]
    tm_por_tipo: list[TMMetricOut]
    por_hora: list[HourMetricOut]
    por_guiche: list[CounterMetricOut]
    fila_restante: dict[TicketType, int]
    taxa_nao_comparecimento: float
    ocupacao_guiche: float
    sla_sp: float
    aderencia_rotacao: RotationMetricOut
