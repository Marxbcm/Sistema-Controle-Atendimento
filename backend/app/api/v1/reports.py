from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import require_gestor
from app.core.time import today_local
from app.db.session import get_db
from app.models.user import User
from app.schemas.report import DailyReportOut, MonthlyReportOut
from app.services import reports as reports_service

router = APIRouter(prefix="/reports", tags=["Relatórios (Gestor)"])


@router.get("/daily", response_model=DailyReportOut)
def daily_report(
    data: date | None = None,
    formato: str = Query(default="json", pattern="^(json|csv|pdf)$"),
    actor: User = Depends(require_gestor),
    db: Session = Depends(get_db),
) -> DailyReportOut | Response:
    day = data or today_local()
    report = reports_service.get_daily_report(db, day)
    if formato == "csv":
        filename = f"relatorio-diario-{day.isoformat()}.csv"
        return Response(
            content=reports_service.daily_csv(report),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if formato == "pdf":
        filename = f"relatorio-diario-{day.isoformat()}.pdf"
        return Response(
            content=reports_service.daily_pdf(report),
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    return report


@router.get("/monthly", response_model=MonthlyReportOut)
def monthly_report(
    mes: str = Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
    formato: str = Query(default="json", pattern="^(json|csv|pdf)$"),
    actor: User = Depends(require_gestor),
    db: Session = Depends(get_db),
) -> MonthlyReportOut | Response:
    year, month = (int(part) for part in mes.split("-"))
    report = reports_service.get_monthly_report(db, year, month)
    if formato == "csv":
        filename = f"relatorio-mensal-{mes}.csv"
        return Response(
            content=reports_service.monthly_csv(report),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if formato == "pdf":
        filename = f"relatorio-mensal-{mes}.pdf"
        return Response(
            content=reports_service.monthly_pdf(report),
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    return report
