from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import date, datetime, timedelta
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.core.time import (
    iso_local,
    local_day_utc_bounds,
    local_month_bounds,
    now_utc,
    to_local,
)
from app.models.enums import TICKET_STATE_LABELS, TICKET_TYPE_LABELS, TicketState, TicketType
from app.models.ticket import Ticket
from app.repositories import audit as audit_repo
from app.repositories import tickets as tickets_repo
from app.schemas.report import (
    AuditRowOut,
    DailyReportOut,
    DailySummaryOut,
    MonthlyReportOut,
    SummaryOut,
    TicketDetailOut,
    TMOut,
    TypeSummaryOut,
)
from app.services.domain import EXPECTED_TM_MINUTES

REPORT_ACTIONS = (
    "CHAMADA",
    "CHAMADA_NOVAMENTE",
    "INICIO_ATENDIMENTO",
    "FIM_ATENDIMENTO",
    "NAO_COMPARECEU",
)


def _summary(tickets: list[Ticket], contingencia: int = 0) -> SummaryOut:
    return SummaryOut(
        emitidas=len(tickets),
        atendidas=sum(1 for t in tickets if t.estado == TicketState.ATENDIDA),
        nao_compareceu=sum(1 for t in tickets if t.estado == TicketState.NAO_COMPARECEU),
        aguardando=sum(
            1 for t in tickets if t.estado == TicketState.AGUARDANDO and t.descartada_em is None
        ),
        em_atendimento=sum(
            1
            for t in tickets
            if t.estado
            in (
                TicketState.CHAMADA,
                TicketState.CHAMADA_NOVAMENTE,
                TicketState.EM_ATENDIMENTO,
            )
        ),
        chamadas=sum(1 for t in tickets if t.chamada_em is not None),
        descartadas=sum(1 for t in tickets if t.descartada_em is not None),
        contingencia=contingencia,
    )


def _by_type(tickets: list[Ticket]) -> list[TypeSummaryOut]:
    result: list[TypeSummaryOut] = []
    for ticket_type in (TicketType.SP, TicketType.SE, TicketType.SG):
        group = [t for t in tickets if t.tipo == ticket_type]
        result.append(
            TypeSummaryOut(
                tipo=ticket_type,
                emitidas=len(group),
                atendidas=sum(1 for t in group if t.estado == TicketState.ATENDIDA),
                nao_compareceu=sum(
                    1 for t in group if t.estado == TicketState.NAO_COMPARECEU
                ),
                aguardando=sum(
                    1
                    for t in group
                    if t.estado == TicketState.AGUARDANDO and t.descartada_em is None
                ),
                descartadas=sum(1 for t in group if t.descartada_em is not None),
            )
        )
    return result


def _details(tickets: list[Ticket]) -> list[TicketDetailOut]:
    return [
        TicketDetailOut(
            numero=t.numero,
            tipo=t.tipo,
            estado=t.estado,
            emitida_em=t.emitida_em,
            chamada_em=t.chamada_em,
            inicio_em=t.inicio_em,
            fim_em=t.fim_em,
            guiche=t.counter_numero,
            atendente=t.atendente_nome,
        )
        for t in sorted(tickets, key=lambda item: (item.emitida_em, item.id))
    ]


def _tm_by_type(tickets: list[Ticket]) -> list[TMOut]:
    result: list[TMOut] = []
    for ticket_type in (TicketType.SP, TicketType.SE, TicketType.SG):
        durations = [
            (t.fim_em - t.inicio_em).total_seconds() / 60
            for t in tickets
            if t.tipo == ticket_type
            and t.estado == TicketState.ATENDIDA
            and t.inicio_em is not None
            and t.fim_em is not None
        ]
        media = round(sum(durations) / len(durations), 2) if durations else None
        result.append(
            TMOut(
                tipo=ticket_type,
                media_min=media,
                esperado_min=EXPECTED_TM_MINUTES[ticket_type],
                amostra=len(durations),
            )
        )
    return result


def _audit_rows(db: Session, tickets: list[Ticket]) -> list[AuditRowOut]:
    ticket_map = {ticket.id: ticket for ticket in tickets}
    logs = audit_repo.list_for_tickets(db, list(ticket_map.keys()), actions=REPORT_ACTIONS)
    grouped: dict[int, list] = defaultdict(list)
    for log in logs:
        if log.ticket_id is not None:
            grouped[log.ticket_id].append(log)

    rows: list[AuditRowOut] = []
    for ticket_id, ticket_logs in grouped.items():
        ticket = ticket_map[ticket_id]
        first_call = next((log.timestamp for log in ticket_logs if log.acao == "CHAMADA"), None)
        second_call = next(
            (log.timestamp for log in ticket_logs if log.acao == "CHAMADA_NOVAMENTE"), None
        )
        start = next(
            (log.timestamp for log in ticket_logs if log.acao == "INICIO_ATENDIMENTO"), None
        )
        end = next(
            (log.timestamp for log in ticket_logs if log.acao == "FIM_ATENDIMENTO"), None
        )
        no_show = next(
            (log.timestamp for log in ticket_logs if log.acao == "NAO_COMPARECEU"), None
        )
        attendant = next(
            (log.user.nome for log in reversed(ticket_logs) if log.user is not None),
            ticket.atendente_nome,
        )
        counter = next(
            (log.counter_id for log in reversed(ticket_logs) if log.counter_id is not None),
            ticket.counter_id,
        )
        rows.append(
            AuditRowOut(
                senha=ticket.numero,
                tipo=ticket.tipo,
                atendente=attendant,
                guiche=counter,
                primeira_chamada=first_call,
                segunda_chamada=second_call,
                inicio=start,
                fim=end,
                nao_compareceu=no_show,
                estado=ticket.estado,
            )
        )
    rows.sort(key=lambda row: row.primeira_chamada or now_utc())
    return rows


def get_daily_report(db: Session, day: date) -> DailyReportOut:
    tickets = tickets_repo.list_for_day(db, day)
    start_utc, end_utc = local_day_utc_bounds(day)
    contingencia = audit_repo.count_action_between(db, "SENHA_CONTINGENCIA", start_utc, end_utc)
    return DailyReportOut(
        data=day,
        resumo=_summary(tickets, contingencia),
        por_tipo=_by_type(tickets),
        detalhado=_details(tickets),
        tm_por_tipo=_tm_by_type(tickets),
        auditoria=_audit_rows(db, tickets),
    )


def get_monthly_report(db: Session, year: int, month: int) -> MonthlyReportOut:
    first, last, start_utc, end_utc = local_month_bounds(year, month)
    tickets = tickets_repo.list_for_range(db, first, last)
    contingencia = audit_repo.count_action_between(db, "SENHA_CONTINGENCIA", start_utc, end_utc)
    per_day: list[DailySummaryOut] = []
    cursor = first
    while cursor <= last:
        group = [t for t in tickets if t.data == cursor]
        if group:
            per_day.append(
                DailySummaryOut(
                    data=cursor,
                    emitidas=len(group),
                    atendidas=sum(1 for t in group if t.estado == TicketState.ATENDIDA),
                    nao_compareceu=sum(
                        1 for t in group if t.estado == TicketState.NAO_COMPARECEU
                    ),
                    descartadas=sum(1 for t in group if t.descartada_em is not None),
                )
            )
        cursor += timedelta(days=1)
    return MonthlyReportOut(
        mes=f"{year:04d}-{month:02d}",
        resumo=_summary(tickets, contingencia),
        por_tipo=_by_type(tickets),
        por_dia=per_day,
        detalhado=_details(tickets),
        tm_por_tipo=_tm_by_type(tickets),
        auditoria=_audit_rows(db, tickets),
    )


def _fmt_local(value: datetime | None, include_date: bool = True) -> str:
    local = to_local(value)
    if local is None:
        return ""
    return local.strftime("%d/%m/%Y %H:%M" if include_date else "%H:%M")


def _type_label(ticket_type: TicketType) -> str:
    return f"{ticket_type.value} - {TICKET_TYPE_LABELS[ticket_type]}"


def _csv_bytes(rows: list[list[str]]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    writer.writerows(rows)
    return ("\ufeff" + buffer.getvalue()).encode("utf-8")


def daily_csv(report: DailyReportOut) -> bytes:
    rows: list[list[str]] = [
        ["Relatório diário de atendimento"],
        ["Data", report.data.strftime("%d/%m/%Y")],
        ["Gerado em", _fmt_local(now_utc())],
        [],
        ["Resumo", "Valor"],
        ["Senhas emitidas", str(report.resumo.emitidas)],
        ["Senhas atendidas", str(report.resumo.atendidas)],
        ["Não compareceram", str(report.resumo.nao_compareceu)],
        ["Aguardando", str(report.resumo.aguardando)],
        ["Em atendimento", str(report.resumo.em_atendimento)],
        ["Descartadas", str(report.resumo.descartadas)],
        ["Senhas de contingência", str(report.resumo.contingencia)],
        [],
        ["Tipo", "Emitidas", "Atendidas", "Não compareceram", "Aguardando", "Descartadas"],
    ]
    for item in report.por_tipo:
        rows.append(
            [
                _type_label(item.tipo),
                str(item.emitidas),
                str(item.atendidas),
                str(item.nao_compareceu),
                str(item.aguardando),
                str(item.descartadas),
            ]
        )
    rows += [[], ["Tempo médio de atendimento", "Média (min)", "Esperado (min)", "Amostra"]]
    for tm_item in report.tm_por_tipo:
        rows.append(
            [
                _type_label(tm_item.tipo),
                "" if tm_item.media_min is None else f"{tm_item.media_min:.2f}".replace(".", ","),
                f"{tm_item.esperado_min:.2f}".replace(".", ","),
                str(tm_item.amostra),
            ]
        )
    rows += [
        [],
        [
            "Detalhado",
            "Tipo",
            "Estado",
            "Emissão",
            "1ª chamada",
            "Início",
            "Fim",
            "Guichê",
            "Atendente",
        ],
    ]
    for detail_item in report.detalhado:
        rows.append(
            [
                detail_item.numero,
                _type_label(detail_item.tipo),
                TICKET_STATE_LABELS[detail_item.estado],
                _fmt_local(detail_item.emitida_em),
                _fmt_local(detail_item.chamada_em),
                _fmt_local(detail_item.inicio_em),
                _fmt_local(detail_item.fim_em),
                "" if detail_item.guiche is None else str(detail_item.guiche),
                detail_item.atendente or "",
            ]
        )
    rows += [
        [],
        [
            "Auditoria",
            "Tipo",
            "Atendente",
            "Guichê",
            "1ª chamada",
            "2ª chamada",
            "Início",
            "Fim",
            "Não compareceu",
            "Estado",
        ],
    ]
    for audit_item in report.auditoria:
        rows.append(
            [
                audit_item.senha,
                _type_label(audit_item.tipo),
                audit_item.atendente or "",
                "" if audit_item.guiche is None else str(audit_item.guiche),
                _fmt_local(audit_item.primeira_chamada),
                _fmt_local(audit_item.segunda_chamada),
                _fmt_local(audit_item.inicio),
                _fmt_local(audit_item.fim),
                _fmt_local(audit_item.nao_compareceu),
                TICKET_STATE_LABELS[audit_item.estado],
            ]
        )
    return _csv_bytes(rows)


def monthly_csv(report: MonthlyReportOut) -> bytes:
    rows: list[list[str]] = [
        ["Relatório mensal de atendimento"],
        ["Mês", report.mes],
        ["Gerado em", _fmt_local(now_utc())],
        [],
        ["Resumo", "Valor"],
        ["Senhas emitidas", str(report.resumo.emitidas)],
        ["Senhas atendidas", str(report.resumo.atendidas)],
        ["Não compareceram", str(report.resumo.nao_compareceu)],
        ["Aguardando", str(report.resumo.aguardando)],
        ["Em atendimento", str(report.resumo.em_atendimento)],
        ["Descartadas", str(report.resumo.descartadas)],
        ["Senhas de contingência", str(report.resumo.contingencia)],
        [],
        ["Tipo", "Emitidas", "Atendidas", "Não compareceram", "Aguardando", "Descartadas"],
    ]
    for item in report.por_tipo:
        rows.append(
            [
                _type_label(item.tipo),
                str(item.emitidas),
                str(item.atendidas),
                str(item.nao_compareceu),
                str(item.aguardando),
                str(item.descartadas),
            ]
        )
    rows += [[], ["Dia", "Emitidas", "Atendidas", "Não compareceram", "Descartadas"]]
    for day_item in report.por_dia:
        rows.append(
            [
                day_item.data.strftime("%d/%m/%Y"),
                str(day_item.emitidas),
                str(day_item.atendidas),
                str(day_item.nao_compareceu),
                str(day_item.descartadas),
            ]
        )
    rows += [[], ["Tempo médio de atendimento", "Média (min)", "Esperado (min)", "Amostra"]]
    for tm_item in report.tm_por_tipo:
        rows.append(
            [
                _type_label(tm_item.tipo),
                "" if tm_item.media_min is None else f"{tm_item.media_min:.2f}".replace(".", ","),
                f"{tm_item.esperado_min:.2f}".replace(".", ","),
                str(tm_item.amostra),
            ]
        )
    rows += [
        [],
        [
            "Detalhado",
            "Tipo",
            "Estado",
            "Emissão",
            "1ª chamada",
            "Início",
            "Fim",
            "Guichê",
            "Atendente",
        ],
    ]
    for detail_item in report.detalhado:
        rows.append(
            [
                detail_item.numero,
                _type_label(detail_item.tipo),
                TICKET_STATE_LABELS[detail_item.estado],
                _fmt_local(detail_item.emitida_em),
                _fmt_local(detail_item.chamada_em),
                _fmt_local(detail_item.inicio_em),
                _fmt_local(detail_item.fim_em),
                "" if detail_item.guiche is None else str(detail_item.guiche),
                detail_item.atendente or "",
            ]
        )
    rows += [
        [],
        [
            "Auditoria",
            "Tipo",
            "Atendente",
            "Guichê",
            "1ª chamada",
            "2ª chamada",
            "Início",
            "Fim",
            "Não compareceu",
            "Estado",
        ],
    ]
    for audit_item in report.auditoria:
        rows.append(
            [
                audit_item.senha,
                _type_label(audit_item.tipo),
                audit_item.atendente or "",
                "" if audit_item.guiche is None else str(audit_item.guiche),
                _fmt_local(audit_item.primeira_chamada),
                _fmt_local(audit_item.segunda_chamada),
                _fmt_local(audit_item.inicio),
                _fmt_local(audit_item.fim),
                _fmt_local(audit_item.nao_compareceu),
                TICKET_STATE_LABELS[audit_item.estado],
            ]
        )
    return _csv_bytes(rows)


def _pdf_table(
    data: list[list[str]],
    *,
    font_size: float = 8,
    widths: list[float] | None = None,
) -> Table:
    table = Table(data, colWidths=widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f766e")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), font_size),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    return table


def _build_pdf(title: str, subtitle: str, sections: list[tuple[str, list[list[str]]]]) -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
        title=title,
        author="Sistema de Controle de Atendimento",
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=16,
        textColor=colors.HexColor("#0f172a"),
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "ReportSubtitle",
        parent=styles["Normal"],
        fontSize=9,
        textColor=colors.HexColor("#475569"),
        spaceAfter=10,
    )
    section_style = ParagraphStyle(
        "ReportSection",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=11,
        textColor=colors.HexColor("#0f766e"),
        spaceBefore=8,
        spaceAfter=4,
    )
    story = [
        Paragraph(escape(title), title_style),
        Paragraph(escape(subtitle), subtitle_style),
    ]
    for section_title, data in sections:
        story.append(Paragraph(escape(section_title), section_style))
        story.append(_pdf_table(data))
        story.append(Spacer(1, 4))
    doc.build(story)
    return buffer.getvalue()


def daily_pdf(report: DailyReportOut) -> bytes:
    summary = [
        ["Indicador", "Valor"],
        ["Senhas emitidas", str(report.resumo.emitidas)],
        ["Senhas atendidas", str(report.resumo.atendidas)],
        ["Não compareceram", str(report.resumo.nao_compareceu)],
        ["Aguardando", str(report.resumo.aguardando)],
        ["Em atendimento", str(report.resumo.em_atendimento)],
        ["Descartadas", str(report.resumo.descartadas)],
        ["Senhas de contingência", str(report.resumo.contingencia)],
    ]
    by_type = [
        ["Tipo", "Emitidas", "Atendidas", "Não compareceram", "Aguardando", "Descartadas"]
    ]
    for item in report.por_tipo:
        by_type.append(
            [
                _type_label(item.tipo),
                str(item.emitidas),
                str(item.atendidas),
                str(item.nao_compareceu),
                str(item.aguardando),
                str(item.descartadas),
            ]
        )
    tm = [["Tipo", "Média (min)", "Esperado (min)", "Amostra"]]
    for tm_item in report.tm_por_tipo:
        tm.append(
            [
                _type_label(tm_item.tipo),
                "" if tm_item.media_min is None else f"{tm_item.media_min:.2f}",
                f"{tm_item.esperado_min:.2f}",
                str(tm_item.amostra),
            ]
        )
    detail = [
        ["Senha", "Tipo", "Estado", "Emissão", "1ª chamada", "Início", "Fim", "Guichê", "Atendente"]
    ]
    for detail_item in report.detalhado:
        detail.append(
            [
                detail_item.numero,
                _type_label(detail_item.tipo),
                TICKET_STATE_LABELS[detail_item.estado],
                _fmt_local(detail_item.emitida_em),
                _fmt_local(detail_item.chamada_em),
                _fmt_local(detail_item.inicio_em),
                _fmt_local(detail_item.fim_em),
                "" if detail_item.guiche is None else str(detail_item.guiche),
                detail_item.atendente or "",
            ]
        )
    audit = [
        [
            "Senha",
            "Atendente",
            "Guichê",
            "1ª chamada",
            "2ª chamada",
            "Início",
            "Fim",
            "Não compareceu",
        ]
    ]
    for audit_item in report.auditoria:
        audit.append(
            [
                audit_item.senha,
                audit_item.atendente or "",
                "" if audit_item.guiche is None else str(audit_item.guiche),
                _fmt_local(audit_item.primeira_chamada),
                _fmt_local(audit_item.segunda_chamada),
                _fmt_local(audit_item.inicio),
                _fmt_local(audit_item.fim),
                _fmt_local(audit_item.nao_compareceu),
            ]
        )
    return _build_pdf(
        "Relatório diário de atendimento",
        f"Data: {report.data.strftime('%d/%m/%Y')}  |  Gerado em: {_fmt_local(now_utc())}",
        [
            ("Resumo", summary),
            ("Quantitativo por tipo de senha", by_type),
            ("Tempo médio de atendimento", tm),
            ("Detalhado", detail),
            ("Auditoria", audit),
        ],
    )


def monthly_pdf(report: MonthlyReportOut) -> bytes:
    summary = [
        ["Indicador", "Valor"],
        ["Senhas emitidas", str(report.resumo.emitidas)],
        ["Senhas atendidas", str(report.resumo.atendidas)],
        ["Não compareceram", str(report.resumo.nao_compareceu)],
        ["Aguardando", str(report.resumo.aguardando)],
        ["Em atendimento", str(report.resumo.em_atendimento)],
        ["Descartadas", str(report.resumo.descartadas)],
        ["Senhas de contingência", str(report.resumo.contingencia)],
    ]
    by_type = [
        ["Tipo", "Emitidas", "Atendidas", "Não compareceram", "Aguardando", "Descartadas"]
    ]
    for item in report.por_tipo:
        by_type.append(
            [
                _type_label(item.tipo),
                str(item.emitidas),
                str(item.atendidas),
                str(item.nao_compareceu),
                str(item.aguardando),
                str(item.descartadas),
            ]
        )
    per_day = [["Dia", "Emitidas", "Atendidas", "Não compareceram", "Descartadas"]]
    for day_item in report.por_dia:
        per_day.append(
            [
                day_item.data.strftime("%d/%m/%Y"),
                str(day_item.emitidas),
                str(day_item.atendidas),
                str(day_item.nao_compareceu),
                str(day_item.descartadas),
            ]
        )
    tm = [["Tipo", "Média (min)", "Esperado (min)", "Amostra"]]
    for tm_item in report.tm_por_tipo:
        tm.append(
            [
                _type_label(tm_item.tipo),
                "" if tm_item.media_min is None else f"{tm_item.media_min:.2f}",
                f"{tm_item.esperado_min:.2f}",
                str(tm_item.amostra),
            ]
        )
    detail = [
        ["Senha", "Tipo", "Estado", "Emissão", "1ª chamada", "Início", "Fim", "Guichê", "Atendente"]
    ]
    for detail_item in report.detalhado:
        detail.append(
            [
                detail_item.numero,
                _type_label(detail_item.tipo),
                TICKET_STATE_LABELS[detail_item.estado],
                _fmt_local(detail_item.emitida_em),
                _fmt_local(detail_item.chamada_em),
                _fmt_local(detail_item.inicio_em),
                _fmt_local(detail_item.fim_em),
                "" if detail_item.guiche is None else str(detail_item.guiche),
                detail_item.atendente or "",
            ]
        )
    audit = [
        [
            "Senha",
            "Atendente",
            "Guichê",
            "1ª chamada",
            "2ª chamada",
            "Início",
            "Fim",
            "Não compareceu",
        ]
    ]
    for audit_item in report.auditoria:
        audit.append(
            [
                audit_item.senha,
                audit_item.atendente or "",
                "" if audit_item.guiche is None else str(audit_item.guiche),
                _fmt_local(audit_item.primeira_chamada),
                _fmt_local(audit_item.segunda_chamada),
                _fmt_local(audit_item.inicio),
                _fmt_local(audit_item.fim),
                _fmt_local(audit_item.nao_compareceu),
            ]
        )
    return _build_pdf(
        "Relatório mensal de atendimento",
        f"Mês: {report.mes}  |  Gerado em: {_fmt_local(now_utc())}",
        [
            ("Resumo", summary),
            ("Quantitativo por tipo de senha", by_type),
            ("Evolução diária", per_day),
            ("Tempo médio de atendimento", tm),
            ("Detalhado", detail),
            ("Auditoria", audit),
        ],
    )


__all__ = [
    "daily_csv",
    "daily_pdf",
    "get_daily_report",
    "get_monthly_report",
    "monthly_csv",
    "monthly_pdf",
    "iso_local",
]
