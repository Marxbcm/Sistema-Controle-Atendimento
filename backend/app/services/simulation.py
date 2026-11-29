from __future__ import annotations

import asyncio
import contextlib
import logging
import random
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, ForbiddenError
from app.core.time import get_tz, now_local, now_utc, to_utc_naive, today_local
from app.models.counter import Counter
from app.models.enums import TicketState, TicketType
from app.models.queue_state import QueueState
from app.models.ticket import Ticket
from app.models.ticket_sequence import TicketSequence
from app.models.user import User
from app.repositories import counters as counters_repo
from app.repositories import tickets as tickets_repo
from app.schemas.simulation import SeedDayResponse, SimulationStatusOut
from app.services import audit_service, notifications, queue, settings_service
from app.services.domain import ticket_number

logger = logging.getLogger(__name__)

TYPE_WEIGHTS = ((TicketType.SP, 0.25), (TicketType.SG, 0.5), (TicketType.SE, 0.25))


def _choose_type(rng: random.Random) -> TicketType:
    value = rng.random()
    cumulative = 0.0
    for ticket_type, weight in TYPE_WEIGHTS:
        cumulative += weight
        if value <= cumulative:
            return ticket_type
    return TicketType.SG


def _simulated_tm(db: Session, ticket_type: TicketType, rng: random.Random) -> float:
    if ticket_type == TicketType.SP:
        low = settings_service.get_float(db, "tm_sp_min")
        high = settings_service.get_float(db, "tm_sp_max")
        return rng.uniform(low, max(low, high))
    if ticket_type == TicketType.SG:
        low = settings_service.get_float(db, "tm_sg_min")
        high = settings_service.get_float(db, "tm_sg_max")
        return rng.uniform(low, max(low, high))
    probability = settings_service.get_float(db, "tm_se_longo_probabilidade")
    if rng.random() < probability:
        return settings_service.get_float(db, "tm_se_longo_min")
    return settings_service.get_float(db, "tm_se_curto_min")


class SimulationManager:
    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._running = False
        self._interval = 20
        self._tickets = 0
        self._attendances = 0
        self._no_shows = 0
        self._last_action: str | None = None
        self._started_at: datetime | None = None
        self._rng = random.Random()

    @property
    def running(self) -> bool:
        return self._running

    def status(self) -> SimulationStatusOut:
        return SimulationStatusOut(
            running=self._running,
            interval_seconds=self._interval,
            tickets_emitidos=self._tickets,
            atendimentos=self._attendances,
            nao_compareceram=self._no_shows,
            ultima_acao=self._last_action,
            iniciado_em=self._started_at,
        )

    async def start(self, interval_seconds: int | None = None) -> SimulationStatusOut:
        if self._running:
            return self.status()
        self._running = True
        self._interval = max(5, interval_seconds or 20)
        self._started_at = now_utc()
        self._last_action = "Simulação iniciada"
        self._task = asyncio.create_task(self._run())
        return self.status()

    async def stop(self) -> SimulationStatusOut:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        self._last_action = "Simulação parada"
        return self.status()

    async def _run(self) -> None:
        while self._running:
            await asyncio.sleep(self._interval)
            if not self._running:
                break
            try:
                await asyncio.to_thread(self._tick)
            except Exception:
                logger.exception("Erro no modo de simulação")

    def _tick(self) -> None:
        from app.db.session import SessionLocal

        with SessionLocal() as db:
            if not settings_service.simulation_enabled(db):
                self._running = False
                self._last_action = "Simulação desativada nos parâmetros"
                return

            for _ in range(self._rng.randint(1, 2)):
                ticket_type = _choose_type(self._rng)
                ticket, _ = tickets_ticket_emit(db, ticket_type)
                self._tickets += 1
                self._last_action = f"Senha emitida: {ticket.numero}"

            user = db.scalar(
                select(User).where(User.ativo.is_(True)).order_by(User.id).limit(1)
            )
            if user is None:
                self._last_action = "Nenhum atendente ativo para simular"
                return

            for counter in counters_repo.list_counters(db, only_active=True):
                try:
                    self._process_counter(db, user, counter)
                except Exception:
                    logger.exception("Erro ao simular guichê %s", counter.numero)

    def _process_counter(self, db: Session, user: User, counter: Counter) -> None:
        active = counters_repo.active_ticket_for_counter(db, counter.id)
        if active is not None:
            if active.estado == TicketState.EM_ATENDIMENTO:
                queue.finish(db, ticket_id=active.id, user=user, counter_id=counter.id)
                self._attendances += 1
                self._last_action = f"Atendimento encerrado: {active.numero}"
            elif active.estado == TicketState.CHAMADA:
                if self._rng.random() < 0.5:
                    queue.recall(
                        db,
                        ticket_id=active.id,
                        user=user,
                        counter_id=counter.id,
                        ignore_expediente=True,
                    )
                    self._last_action = f"Senha chamada novamente: {active.numero}"
                else:
                    queue.start(db, ticket_id=active.id, user=user, counter_id=counter.id)
                    self._last_action = f"Atendimento iniciado: {active.numero}"
            elif active.estado == TicketState.CHAMADA_NOVAMENTE:
                if self._rng.random() < 0.05:
                    queue.no_show(db, ticket_id=active.id, user=user, counter_id=counter.id)
                    self._no_shows += 1
                    self._last_action = f"Não compareceu: {active.numero}"
                else:
                    queue.start(db, ticket_id=active.id, user=user, counter_id=counter.id)
                    self._last_action = f"Atendimento iniciado: {active.numero}"
            return

        ticket = queue.call_next(
            db,
            user=user,
            counter_id=counter.id,
            ignore_expediente=True,
        )
        if ticket is None:
            return
        self._last_action = f"Senha chamada: {ticket.numero}"
        if self._rng.random() < 0.05:
            queue.recall(
                db,
                ticket_id=ticket.id,
                user=user,
                counter_id=counter.id,
                ignore_expediente=True,
            )
            queue.no_show(db, ticket_id=ticket.id, user=user, counter_id=counter.id)
            self._no_shows += 1
            self._last_action = f"Não compareceu: {ticket.numero}"
        else:
            queue.start(db, ticket_id=ticket.id, user=user, counter_id=counter.id)


def tickets_ticket_emit(db: Session, ticket_type: TicketType) -> tuple[Ticket, int]:
    from app.services import tickets as tickets_service

    return tickets_service.emit_ticket(db, ticket_type, ignore_expediente=True)


def _local_dt(day: date, moment: time) -> datetime:
    return datetime.combine(day, moment, tzinfo=get_tz())


def _seed_specs(
    db: Session, day: date, quantidade: int, rng: random.Random
) -> tuple[list[dict], date]:
    now = now_local()
    if day > now.date():
        raise ConflictError("Não é possível simular uma data futura.", code="data_futura")
    end_local = datetime.combine(day, time(17, 0), tzinfo=get_tz())
    if day == now.date():
        end_local = min(end_local, now - timedelta(minutes=5))
    start_local = datetime.combine(day, time(7, 0), tzinfo=get_tz())
    latest_emit = end_local - timedelta(minutes=45)
    if latest_emit <= start_local:
        raise ConflictError(
            "Não há janela de tempo suficiente para simular esta data. "
            "Tente novamente após as 08:00 ou use uma data passada.",
            code="janela_insuficiente",
        )

    no_show_probability = settings_service.get_float(db, "no_show_probabilidade")
    recall_interval = settings_service.get_int(db, "recall_interval_seconds")
    specs: list[dict] = []
    for _ in range(quantidade):
        ticket_type = _choose_type(rng)
        span = (latest_emit - start_local).total_seconds()
        emit_local = start_local + timedelta(seconds=rng.uniform(0, span))
        emit_utc = to_utc_naive(emit_local)
        wait_minutes = rng.uniform(1, 25)
        chamada_local = emit_local + timedelta(minutes=wait_minutes)
        if chamada_local > end_local:
            chamada_local = end_local
        chamada_utc = to_utc_naive(chamada_local)

        waiting = day == today_local() and rng.random() < 0.08
        if waiting:
            specs.append(
                {
                    "tipo": ticket_type,
                    "emit_local": emit_local,
                    "emit_utc": emit_utc,
                    "state": TicketState.AGUARDANDO,
                    "chamada_utc": None,
                    "chamada2_utc": None,
                    "inicio_utc": None,
                    "fim_utc": None,
                }
            )
            continue

        no_show = rng.random() < no_show_probability
        if no_show:
            second_local = chamada_local + timedelta(seconds=recall_interval)
            if second_local > end_local:
                second_local = end_local
            specs.append(
                {
                    "tipo": ticket_type,
                    "emit_local": emit_local,
                    "emit_utc": emit_utc,
                    "state": TicketState.NAO_COMPARECEU,
                    "chamada_utc": chamada_utc,
                    "chamada2_utc": to_utc_naive(second_local),
                    "inicio_utc": None,
                    "fim_utc": None,
                }
            )
            continue

        attendance_start_local = chamada_local + timedelta(minutes=rng.uniform(0, 2))
        duration = _simulated_tm(db, ticket_type, rng)
        finish_local = attendance_start_local + timedelta(minutes=duration)
        if finish_local > end_local:
            finish_local = end_local
            attendance_start_local = min(attendance_start_local, finish_local)
        specs.append(
            {
                "tipo": ticket_type,
                "emit_local": emit_local,
                "emit_utc": emit_utc,
                "state": TicketState.ATENDIDA,
                "chamada_utc": chamada_utc,
                "chamada2_utc": None,
                "inicio_utc": to_utc_naive(attendance_start_local),
                "fim_utc": to_utc_naive(finish_local),
            }
        )
    specs.sort(key=lambda spec: spec["emit_local"])
    return specs, end_local.date()


def seed_day(db: Session, day: date | None = None, quantidade: int = 60) -> SeedDayResponse:
    if not settings_service.simulation_enabled(db):
        raise ForbiddenError(
            "O modo de simulação está desabilitado.", code="simulacao_desabilitada"
        )
    day = day or today_local()
    if tickets_repo.list_for_day(db, day):
        raise ConflictError(
            "Já existem senhas para esta data. Escolha outra data para simular.",
            code="data_com_dados",
        )
    counters = counters_repo.list_counters(db, only_active=True)
    users = list(db.scalars(select(User).where(User.ativo.is_(True)).order_by(User.id)))
    if not counters:
        raise ConflictError("Cadastre ao menos um guichê ativo.", code="sem_guiches")
    if not users:
        raise ConflictError("Cadastre ao menos um atendente ativo.", code="sem_atendentes")

    rng = random.Random()
    specs, _ = _seed_specs(db, day, quantidade, rng)
    sequences: dict[TicketType, int] = {ticket_type: 0 for ticket_type in TicketType}
    last_called: tuple[datetime, TicketType] | None = None
    attended = 0
    no_shows = 0
    waiting = 0

    try:
        for spec in specs:
            ticket_type = spec["tipo"]
            sequences[ticket_type] += 1
            sequence = sequences[ticket_type]
            counter = rng.choice(counters)
            user = rng.choice(users)
            ticket = Ticket(
                numero=ticket_number(day, ticket_type, sequence),
                tipo=ticket_type,
                sequencia=sequence,
                data=day,
                estado=spec["state"],
                emitida_em=spec["emit_utc"],
                chamada_em=spec["chamada_utc"],
                chamada2_em=spec["chamada2_utc"],
                inicio_em=spec["inicio_utc"],
                fim_em=spec["fim_utc"],
                counter_id=counter.id if spec["state"] != TicketState.AGUARDANDO else None,
                user_id=user.id if spec["state"] != TicketState.AGUARDANDO else None,
            )
            db.add(ticket)
            db.flush()

            audit_service.record(
                db,
                "EMISSAO",
                ticket=ticket,
                estado_novo=TicketState.AGUARDANDO.value,
                detalhes={"simulacao": True, "tipo": ticket_type.value},
                timestamp=spec["emit_utc"],
                correlation_id="simulacao",
            )
            if spec["state"] == TicketState.AGUARDANDO:
                waiting += 1
                continue

            audit_service.record(
                db,
                "CHAMADA",
                ticket=ticket,
                user=user,
                counter=counter,
                estado_anterior=TicketState.AGUARDANDO.value,
                estado_novo=TicketState.CHAMADA.value,
                detalhes={"simulacao": True},
                timestamp=spec["chamada_utc"],
                correlation_id="simulacao",
            )
            if last_called is None or spec["chamada_utc"] > last_called[0]:
                last_called = (spec["chamada_utc"], ticket_type)
            if spec["state"] == TicketState.NAO_COMPARECEU:
                audit_service.record(
                    db,
                    "CHAMADA_NOVAMENTE",
                    ticket=ticket,
                    user=user,
                    counter=counter,
                    estado_anterior=TicketState.CHAMADA.value,
                    estado_novo=TicketState.CHAMADA_NOVAMENTE.value,
                    detalhes={"simulacao": True},
                    timestamp=spec["chamada2_utc"],
                    correlation_id="simulacao",
                )
                audit_service.record(
                    db,
                    "NAO_COMPARECEU",
                    ticket=ticket,
                    user=user,
                    counter=counter,
                    estado_anterior=TicketState.CHAMADA_NOVAMENTE.value,
                    estado_novo=TicketState.NAO_COMPARECEU.value,
                    detalhes={"simulacao": True},
                    timestamp=spec["chamada2_utc"],
                    correlation_id="simulacao",
                )
                no_shows += 1
                continue

            audit_service.record(
                db,
                "INICIO_ATENDIMENTO",
                ticket=ticket,
                user=user,
                counter=counter,
                estado_anterior=TicketState.CHAMADA.value,
                estado_novo=TicketState.EM_ATENDIMENTO.value,
                detalhes={"simulacao": True},
                timestamp=spec["inicio_utc"],
                correlation_id="simulacao",
            )
            audit_service.record(
                db,
                "FIM_ATENDIMENTO",
                ticket=ticket,
                user=user,
                counter=counter,
                estado_anterior=TicketState.EM_ATENDIMENTO.value,
                estado_novo=TicketState.ATENDIDA.value,
                detalhes={"simulacao": True},
                timestamp=spec["fim_utc"],
                correlation_id="simulacao",
            )
            attended += 1

        queue_state = db.get(QueueState, day)
        if queue_state is None:
            queue_state = QueueState(data=day)
            db.add(queue_state)
        if last_called is not None:
            queue_state.ultima_prioridade_chamada = last_called[1].value

        for ticket_type, last_sequence in sequences.items():
            row = db.get(TicketSequence, (day, ticket_type.value))
            if row is None:
                db.add(
                    TicketSequence(data=day, tipo=ticket_type.value, ultimo=last_sequence)
                )
            else:
                row.ultimo = max(row.ultimo, last_sequence)

        db.commit()
    except Exception:
        db.rollback()
        raise

    if day == today_local():
        notifications.notify_panel()
    return SeedDayResponse(
        data=day,
        tickets_criados=len(specs),
        atendidos=attended,
        nao_compareceram=no_shows,
        aguardando=waiting,
        mensagem=(
            "Dia simulado gerado com sucesso. Os relatórios e o dashboard já refletem os dados."
        ),
    )


simulation_manager = SimulationManager()
