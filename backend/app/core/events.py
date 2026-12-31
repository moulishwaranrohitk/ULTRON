"""WebSocket connection manager for task-update broadcasts (polling also works)."""
import asyncio
import json


class ConnectionManager:
    def __init__(self):
        self.connections = set()
        self.loop = None

    async def connect(self, ws):
        await ws.accept()
        self.connections.add(ws)
        self.loop = asyncio.get_running_loop()

    def disconnect(self, ws):
        self.connections.discard(ws)

    def broadcast(self, payload: dict):
        if not self.connections or not self.loop or not self.loop.is_running():
            return
        data = json.dumps(payload)
        for ws in list(self.connections):
            fut = asyncio.run_coroutine_threadsafe(ws.send_text(data), self.loop)
            fut.add_done_callback(lambda f, w=ws: self.disconnect(w) if f.exception() else None)


manager = ConnectionManager()
