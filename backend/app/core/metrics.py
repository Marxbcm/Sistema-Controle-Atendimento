from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

tickets_issued_total = Counter(
    "atendimento_senhas_emitidas_total",
    "Total de senhas emitidas",
    ["tipo"],
)

tickets_called_total = Counter(
    "atendimento_senhas_chamadas_total",
    "Total de chamadas de senhas",
)

tickets_attended_total = Counter(
    "atendimento_senhas_atendidas_total",
    "Total de senhas atendidas",
    ["tipo"],
)

tickets_no_show_total = Counter(
    "atendimento_senhas_nao_compareceu_total",
    "Total de senhas não comparecidas",
    ["tipo"],
)

queue_size_gauge = Gauge(
    "atendimento_fila_tamanho",
    "Tamanho atual da fila por tipo",
    ["tipo"],
)

http_requests_total = Counter(
    "atendimento_http_requests_total",
    "Requisições HTTP",
    ["method", "path", "status"],
)

http_request_duration_seconds = Histogram(
    "atendimento_http_request_duration_seconds",
    "Duração das requisições HTTP",
    ["method", "path"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.3, 0.5, 1.0, 2.5, 5.0),
)
