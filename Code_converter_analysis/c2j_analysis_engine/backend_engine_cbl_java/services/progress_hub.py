import asyncio, json, logging
from typing import Dict, List
from fastapi import WebSocket
from starlette.websockets import WebSocketDisconnect

logger = logging.getLogger(__name__)

class ProgressHub:
    def __init__(self):
        self._clients: Dict[str, List[WebSocket]] = {}

    async def connect(self, project_id: str, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.setdefault(project_id, []).append(ws)

    def disconnect(self, project_id: str, ws: WebSocket) -> None:
        if project_id in self._clients:
            self._clients[project_id] = [c for c in self._clients[project_id] if c != ws]
            self._prune_empty_project(project_id)

    def _prune_empty_project(self, project_id: str) -> None:
        if project_id in self._clients and not self._clients[project_id]:
            del self._clients[project_id]

    def prune_stale_projects(self) -> None:
        """Remove project keys with no connected sockets (optimization #16)."""
        empty = [pid for pid, lst in self._clients.items() if not lst]
        for pid in empty:
            del self._clients[pid]

    async def emit(self, project_id: str, event: dict) -> None:
        dead = []
        for ws in self._clients.get(project_id, []):
            try:
                await ws.send_text(json.dumps(event))
            except (WebSocketDisconnect, Exception):
                dead.append(ws)
        for ws in dead:
            self.disconnect(project_id, ws)
        self.prune_stale_projects()

progress_hub = ProgressHub()   # singleton
