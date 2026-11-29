from __future__ import annotations

from datetime import date, datetime

from app.models.enums import TicketState, TicketType
from app.schemas.common import APIModel


class TypeSummaryOut(APIModel):
    tipo: TicketType
    emitidas: int = 0
    atendidas: int = 0
    nao_compareceu: int = 0
    aguardando: int = 0
    descartadas: int = 0


class SummaryOut(APIModel):
    emitidas: int = 0
    atendidas: int = 0
    nao_compareceu: int = 0
    aguardando: int = 0
    em_atendimento: int = 0
    chamadas: int = 0
    descartadas: int = 0
    contingencia: int = 0


class TicketDetailOut(APIModel):
    numero: str
    tipo: TicketType
    estado: TicketState
    emitida_em: datetime
    chamada_em: datetime | None = None
    inicio_em: datetime | None = None
    fim_em: datetime | None = None
    guiche: int | None = None
    atendente: str | None = None


class TMOut(APIModel):
    tipo: TicketType
    media_min: float | None = None
    esperado_min: float
    amostra: int = 0


class AuditRowOut(APIModel):
    senha: str
    tipo: TicketType
    atendente: str | None = None
    guiche: int | None = None
    primeira_chamada: datetime | None = None
    segunda_chamada: datetime | None = None
    inicio: datetime | None = None
    fim: datetime | None = None
    nao_compareceu: datetime | None = None
    estado: TicketState


class DailyReportOut(APIModel):
    data: date
    resumo: SummaryOut
    por_tipo: list[TypeSummaryOut]
    detalhado: list[TicketDetailOut]
    tm_por_tipo: list[TMOut]
    auditoria: list[AuditRowOut]


class DailySummaryOut(APIModel):
    data: date
    emitidas: int
    atendidas: int
    nao_compareceu: int
    descartadas: int


class MonthlyReportOut(APIModel):
    mes: str
    resumo: SummaryOut
    por_tipo: list[TypeSummaryOut]
    por_dia: list[DailySummaryOut]
    detalhado: list[TicketDetailOut]
    tm_por_tipo: list[TMOut]
    auditoria: list[AuditRowOut]
