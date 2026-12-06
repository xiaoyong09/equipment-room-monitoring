"""Realtime event helpers and WebSocket connection management."""

from typing import List

from fastapi import WebSocket


def build_alarm_event(event_type: str, alarm) -> dict:
    return {
        "type": f"alarm_{event_type}",
        "alarm": alarm.to_dict(),
    }


def build_camera_roi_update_event(camera_id: str, items: List[dict]) -> dict:
    return {
        "type": "camera_roi_update",
        "camera_id": camera_id,
        "items": items,
    }


class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, message: dict):
        disconnected = []
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except Exception:
                disconnected.append(connection)
        for connection in disconnected:
            self.disconnect(connection)
