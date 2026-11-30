"""WebSocket connection registry for workers and dashboard UI clients."""

import asyncio
from collections import defaultdict
from typing import Any

from fastapi import WebSocket


class ConnectionHub:
    """Tracks live worker and UI WebSocket connections."""

    def __init__(self) -> None:
        self._worker_sockets: dict[str, WebSocket] = {}
        self._ui_sockets: dict[str, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def register_worker(self, node_id: str, websocket: WebSocket) -> None:
        async with self._lock:
            previous = self._worker_sockets.get(node_id)
            self._worker_sockets[node_id] = websocket
        if previous is not None and previous is not websocket:
            try:
                await previous.close(code=4000)
            except Exception:
                pass

    def is_worker_connected_sync(self, node_id: str) -> bool:
        return node_id in self._worker_sockets

    async def unregister_worker(self, node_id: str, websocket: WebSocket | None = None) -> None:
        async with self._lock:
            current = self._worker_sockets.get(node_id)
            if current is not None and (websocket is None or current is websocket):
                self._worker_sockets.pop(node_id, None)

    async def get_connected_worker_ids(self) -> list[str]:
        async with self._lock:
            return list(self._worker_sockets.keys())

    async def send_to_worker(self, node_id: str, message: dict[str, Any]) -> bool:
        async with self._lock:
            ws = self._worker_sockets.get(node_id)
        if ws is None:
            return False
        try:
            await ws.send_json(message)
            return True
        except Exception:
            await self.unregister_worker(node_id, ws)
            return False

    async def register_ui(self, user_id: str, websocket: WebSocket) -> None:
        async with self._lock:
            self._ui_sockets[user_id].add(websocket)

    async def unregister_ui(self, user_id: str, websocket: WebSocket) -> None:
        async with self._lock:
            sockets = self._ui_sockets.get(user_id)
            if sockets and websocket in sockets:
                sockets.remove(websocket)
                if not sockets:
                    self._ui_sockets.pop(user_id, None)

    async def broadcast_to_user(self, user_id: str, event: dict[str, Any]) -> None:
        async with self._lock:
            targets = list(self._ui_sockets.get(user_id, set()))
        for ws in targets:
            try:
                await ws.send_json(event)
            except Exception:
                await self.unregister_ui(user_id, ws)

    async def broadcast_all_ui(self, event: dict[str, Any]) -> None:
        async with self._lock:
            pairs = [
                (uid, ws)
                for uid, sockets in self._ui_sockets.items()
                for ws in sockets
            ]
        for uid, ws in pairs:
            try:
                await ws.send_json(event)
            except Exception:
                await self.unregister_ui(uid, ws)


hub = ConnectionHub()

