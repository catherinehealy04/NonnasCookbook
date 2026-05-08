"""HealthServer — asyncio.start_server health + metrics endpoint (DP-U2-HEALTH-01)."""
from __future__ import annotations

import asyncio
import json
from typing import Any

import structlog

from extraction_worker.metrics import generate_metrics

log = structlog.get_logger(__name__)


class HealthServer:
    def __init__(
        self,
        port: int,
        bind: str,
        redis_client: Any,
        model_mode: str,
        classifier_loaded: bool = False,
    ) -> None:
        self._port = port
        self._bind = bind
        self._redis = redis_client
        self._model_mode = model_mode
        self._classifier_loaded = classifier_loaded
        self._server: asyncio.Server | None = None

    def set_classifier_loaded(self, loaded: bool) -> None:
        self._classifier_loaded = loaded

    async def start(self) -> None:
        self._server = await asyncio.start_server(
            self._handle, self._bind, self._port
        )
        log.info("health_server_started", bind=self._bind, port=self._port)

    async def _handle(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        try:
            request_line = (await reader.readline()).decode(errors="replace")
            # consume remaining headers
            while line := await reader.readline():
                if line in (b"\r\n", b"\n", b""):
                    break

            path = "/"
            parts = request_line.split(" ")
            if len(parts) >= 2:
                path = parts[1].split("?")[0]

            if path == "/health/live":
                body = json.dumps({"status": "ok"}).encode()
                await self._write_json(writer, "200 OK", body)
            elif path == "/health/ready":
                body, status = await self._ready_check()
                await self._write_json(writer, status, body)
            elif path == "/metrics":
                body = generate_metrics()
                writer.write(
                    b"HTTP/1.1 200 OK\r\nContent-Type: text/plain; version=0.0.4\r\n\r\n"
                    + body
                )
                await writer.drain()
            else:
                body = json.dumps({"error": "not found"}).encode()
                await self._write_json(writer, "404 Not Found", body)
        except Exception:
            log.exception("health_server_handler_error")
        finally:
            writer.close()

    async def _ready_check(self) -> tuple[bytes, str]:
        try:
            await self._redis.ping()
        except Exception as exc:
            body = json.dumps({"status": "not_ready", "reason": f"redis: {exc}"}).encode()
            return body, "503 Service Unavailable"

        if self._model_mode == "strict" and not self._classifier_loaded:
            body = json.dumps(
                {"status": "not_ready", "reason": "classifier not loaded"}
            ).encode()
            return body, "503 Service Unavailable"

        return json.dumps({"status": "ready"}).encode(), "200 OK"

    @staticmethod
    async def _write_json(
        writer: asyncio.StreamWriter, status: str, body: bytes
    ) -> None:
        writer.write(
            f"HTTP/1.1 {status}\r\nContent-Type: application/json\r\n\r\n".encode()
            + body
        )
        await writer.drain()
