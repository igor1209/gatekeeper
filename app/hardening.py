"""Proteção de todas as rotas: cabeçalhos em toda resposta, sem /docs nem /openapi, erros genéricos,
limite por IP contra varredura e (opcional) lista de hosts aceitos.

O que isto fecha: página de erro que entrega detalhe da validação ou do framework, documentação
da API aberta, cache de resposta privada, indexação por buscador, abrir o painel dentro de outro site,
servidor que anuncia nome e versão. Dados de cliente nunca saem em rota sem login.
shortcut: contadores em memória (zeram ao reiniciar, valem por máquina); com mais de uma máquina
o limite passa a ser por máquina. Subir para um banco ou proxy quando houver mais de uma.
"""
import logging
import time
from collections import defaultdict, deque

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("bot")

HEADERS = {
    "Strict-Transport-Security": "max-age=63072000; includeSubDomains",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "X-Robots-Tag": "noindex, nofollow, noarchive",
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
}
GENERIC = {400: "pedido inválido", 401: "não autorizado", 403: "negado", 404: "não encontrado",
           405: "método não permitido", 413: "pedido grande demais", 421: "não encontrado", 429: "muitas requisições"}
OPEN = ("/health", "/robots.txt")                    # nunca limitadas nem bloqueadas
SIGNED = ("/webhook", "/whatsapp/webhook")           # a Meta chama; quem protege é a assinatura
SENSITIVE = ("/admin", "/connect", "/painel")                 # painel e conexão: limite por IP
WINDOW, SENSITIVE_MAX = 60, 60                       # 60 pedidos por minuto por IP
SCAN_MAX, BLOCK_S = 20, 600                          # 20 respostas 404/405 em 1 min: IP bloqueado por 10 min
CAP = 5000                                           # IPs guardados; passou disso, esquece (memória limitada)


def _with_headers(resp, extra: dict | None = None):
    for k, v in {**HEADERS, **(extra or {})}.items():
        resp.headers.setdefault(k, v)
    return resp


def _error(status: int, headers: dict | None = None) -> JSONResponse:
    return _with_headers(JSONResponse({"error": GENERIC.get(status, "erro")}, status, headers=headers))


def client_ip(request: Request) -> str:
    return request.headers.get("fly-client-ip") or (request.client.host if request.client else "")  # Fly define o cabeçalho


def add_hardening(app: FastAPI, allowed_hosts: list[str] | None = None) -> None:
    hits: dict[str, deque] = defaultdict(deque)      # pedidos às rotas sensíveis
    misses: dict[str, deque] = defaultdict(deque)    # 404 e 405 (varredura)
    blocked: dict[str, float] = {}
    hosts = {h.lower() for h in (allowed_hosts or []) if h}

    def trim(q: deque, now: float) -> None:
        while q and now - q[0] > WINDOW:
            q.popleft()

    @app.middleware("http")
    async def guard(request: Request, call_next):
        path, now = request.url.path, time.monotonic()
        if hosts and path not in OPEN and request.headers.get("host", "").split(":")[0].lower() not in hosts:
            return _error(404)
        if path not in OPEN and path not in SIGNED:
            ip = client_ip(request)
            if blocked.get(ip, 0) > now:
                return _error(429, {"Retry-After": str(BLOCK_S)})
            if path.startswith(SENSITIVE):
                q = hits[ip]
                trim(q, now)
                if len(q) >= SENSITIVE_MAX:
                    return _error(429, {"Retry-After": str(WINDOW)})
                q.append(now)
        resp = await call_next(request)
        if resp.status_code in (404, 405) and path not in OPEN and path not in SIGNED:
            ip = client_ip(request)
            q = misses[ip]
            trim(q, now)
            q.append(now)
            if len(q) > SCAN_MAX:
                blocked[ip] = now + BLOCK_S
                log.warning("varredura de rotas: IP bloqueado por %d s", BLOCK_S)
        for d in (hits, misses, blocked):
            if len(d) > CAP:
                d.clear()
        return _with_headers(resp)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_request: Request, exc: StarletteHTTPException):
        return _error(exc.status_code, dict(exc.headers or {}))  # sem o detail: nada de "assinatura inválida" nem de rota

    @app.exception_handler(RequestValidationError)
    async def invalid(_request: Request, _exc: RequestValidationError):
        return _error(400)  # o erro padrão devolve o campo e o valor recebidos

    @app.exception_handler(Exception)
    async def crash(_request: Request, exc: Exception):
        log.error("erro interno: %s", type(exc).__name__)  # só o tipo: a mensagem pode ter dado de cliente
        return _with_headers(JSONResponse({"error": "erro interno"}, 500))

    @app.get("/robots.txt", include_in_schema=False)
    def robots():
        return PlainTextResponse("User-agent: *\nDisallow: /\n")
