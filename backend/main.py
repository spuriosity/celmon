from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse
import asyncio
import json
from typing import List, Dict, Any
import uvicorn
from datetime import datetime

from database import TaskDatabase
from celery_monitor import CeleryTaskMonitor


class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        self.active_connections.remove(websocket)

    async def send_personal_message(self, message: str, websocket: WebSocket):
        await websocket.send_text(message)

    async def broadcast(self, message: str):
        for connection in self.active_connections.copy():
            try:
                await connection.send_text(message)
            except:
                # Connection is probably closed, remove it
                try:
                    self.active_connections.remove(connection)
                except ValueError:
                    pass


app = FastAPI(title="Celmon - Celery Monitor", version="1.0.0")

# Mount static files
app.mount("/static", StaticFiles(directory="../frontend/static"), name="static")

# Setup templates
templates = Jinja2Templates(directory="../frontend/templates")

# Global instances
db = TaskDatabase()
manager = ConnectionManager()
celery_monitor = None


@app.on_event("startup")
async def startup_event():
    """Initialize database and start Celery monitoring."""
    await db.init_db()

    # Start cleanup task
    asyncio.create_task(cleanup_old_tasks())

    # Start task processing
    asyncio.create_task(process_celery_tasks())

    # Initialize Celery monitor (you'll need to provide broker URI)
    global celery_monitor
    broker_uri = "redis://localhost:6379/0"  # Adjust as needed
    celery_monitor = CeleryTaskMonitor(broker_uri)
    celery_monitor.start_monitoring()


@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown."""
    if celery_monitor:
        celery_monitor.stop_monitoring()


async def cleanup_old_tasks():
    """Periodically cleanup old tasks."""
    while True:
        await asyncio.sleep(3600)  # Run every hour
        await db.cleanup_old_tasks(days=30)


async def process_celery_tasks():
    """Process Celery task updates and broadcast to connected clients."""
    while True:
        if celery_monitor:
            updates = celery_monitor.get_task_updates()
            for update in updates:
                # Store in database
                await db.add_task(update)

                # Broadcast to connected clients
                message = {
                    "type": "task_update",
                    "data": format_task_for_frontend(update)
                }
                await manager.broadcast(json.dumps(message))

        await asyncio.sleep(0.5)  # Check for updates every 500ms


def format_task_for_frontend(task: Dict[str, Any]) -> Dict[str, Any]:
    """Format task data for frontend consumption."""
    return {
        "uuid": task["uuid"],
        "name": task["name"],
        "args": json.dumps(task["args"]) if task["args"] else "",
        "kwargs": json.dumps(task["kwargs"]) if task["kwargs"] else "",
        "state": task["state"],
        "timestamp": task["timestamp"],
        "eta": task.get("eta"),
        "exception": task.get("exception"),
        "traceback": task.get("traceback"),
        "runtime": task.get("runtime"),
        "retries": task.get("retries", 0),
        "state_color": get_state_color(task["state"])
    }


def get_state_color(state: str) -> str:
    """Get color class for task state."""
    colors = {
        "PENDING": "pending",
        "RECEIVED": "received",
        "STARTED": "started",
        "SUCCESS": "success",
        "FAILURE": "failure",
        "RETRY": "retry",
        "REVOKED": "revoked"
    }
    return colors.get(state, "unknown")


@app.get("/", response_class=HTMLResponse)
async def root(request: Request):
    """Serve the main page."""
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/api/tasks")
async def get_tasks():
    """Get recent tasks."""
    tasks = await db.get_recent_tasks(limit=100)
    return {
        "tasks": [format_task_for_frontend(task) for task in tasks]
    }


@app.get("/api/tasks/{uuid}/history")
async def get_task_history(uuid: str):
    """Get history for a specific task."""
    history = await db.get_task_history(uuid)
    return {
        "history": [format_task_for_frontend(task) for task in history]
    }


@app.get("/api/failed-tasks")
async def get_failed_tasks():
    """Get recent failed tasks."""
    failed = await db.get_failed_tasks(limit=50)
    return {
        "tasks": [format_task_for_frontend(task) for task in failed]
    }


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket endpoint for real-time updates."""
    await manager.connect(websocket)

    # Send initial data
    try:
        tasks = await db.get_recent_tasks(limit=50)
        initial_message = {
            "type": "initial_data",
            "data": [format_task_for_frontend(task) for task in tasks]
        }
        await websocket.send_text(json.dumps(initial_message))

        # Keep connection alive
        while True:
            await websocket.receive_text()  # Wait for any message to keep connection alive

    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception as e:
        print(f"WebSocket error: {e}")
        manager.disconnect(websocket)


def main():
    """Entry point for the celmon command."""
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)


if __name__ == "__main__":
    main()