"""Controles de seguridad HTTP para FastAPI (cabeceras, CORS y rate limit)."""

from __future__ import annotations

import logging
import math
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)

SECURITY_HEADERS: dict[str, str] = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}
NO_STORE_PATHS: frozenset[str] = frozenset({"/chat", "/health"})
DEFAULT_MAX_TRACKED_CLIENTS = 1024


class InMemoryRateLimiter:
    """Limitador de tasa por ventana deslizante acotado en memoria."""

    def __init__(
        self,
        max_requests: int = 20,
        window_seconds: int = 60,
        max_clients: int = DEFAULT_MAX_TRACKED_CLIENTS,
    ) -> None:
        """Inicializa el limitador de solicitudes por cliente.

        Args:
            max_requests: Maximo de solicitudes permitidas por ventana.
            window_seconds: Duracion de la ventana deslizante en segundos.
            max_clients: Tope de clientes rastreados para acotar memoria.
        """
        self._max_requests = max(1, max_requests)
        self._window_seconds = max(1, window_seconds)
        self._max_clients = max(1, max_clients)
        self._lock = threading.Lock()
        self._requests: OrderedDict[str, deque[float]] = OrderedDict()

    def check_allowed(self, client_id: str) -> tuple[bool, int]:
        """Evalua si un cliente puede ejecutar una nueva solicitud.

        Returns:
            Tupla ``(permitido, retry_after_segundos)``.
        """
        now = time.monotonic()
        cutoff = now - self._window_seconds
        key = client_id.strip() or "unknown"

        with self._lock:
            timestamps = self._requests.get(key)
            if timestamps is None:
                timestamps = deque()
                self._requests[key] = timestamps
            else:
                self._requests.move_to_end(key)

            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()

            if len(timestamps) >= self._max_requests:
                wait_seconds = max(
                    1,
                    math.ceil(self._window_seconds - (now - timestamps[0])),
                )
                return False, wait_seconds

            timestamps.append(now)
            while len(self._requests) > self._max_clients:
                self._requests.popitem(last=False)
            return True, 0


def _extract_client_ip(request: Request) -> str:
    """Obtiene el identificador de red del cliente para rate limiting."""
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _apply_security_headers(response: Response, path: str) -> Response:
    """Agrega cabeceras defensivas estandar a la respuesta HTTP."""
    for header_name, header_value in SECURITY_HEADERS.items():
        response.headers.setdefault(header_name, header_value)
    if path in NO_STORE_PATHS:
        response.headers.setdefault("Cache-Control", "no-store")
    return response


def configure_security_middlewares(
    api: FastAPI,
    cors_allowed_origins: tuple[str, ...],
    rate_limit_requests: int,
    rate_limit_window_seconds: int,
) -> InMemoryRateLimiter:
    """Registra CORS restrictivo, cabeceras HTTP y rate limit en /chat."""
    api.add_middleware(
        CORSMiddleware,
        allow_origins=list(cors_allowed_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Accept"],
    )

    rate_limiter = InMemoryRateLimiter(
        max_requests=rate_limit_requests,
        window_seconds=rate_limit_window_seconds,
    )

    @api.middleware("http")
    async def security_and_rate_limit_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        """Aplica control de tasa en /chat y adjunta cabeceras defensivas."""
        if request.method == "POST" and request.url.path == "/chat":
            client_ip = _extract_client_ip(request)
            allowed, retry_after = rate_limiter.check_allowed(client_ip)
            if not allowed:
                logger.warning(
                    "Rate limit excedido en POST /chat para cliente '%s'.",
                    client_ip,
                )
                blocked = JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={
                        "detail": (
                            "Demasiadas consultas al asistente en poco "
                            "tiempo. Intenta nuevamente en unos segundos."
                        )
                    },
                    headers={"Retry-After": str(retry_after)},
                )
                return _apply_security_headers(blocked, request.url.path)

        response = await call_next(request)
        return _apply_security_headers(response, request.url.path)

    return rate_limiter
