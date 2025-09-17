# celmon

Celery task monitor with a web UI. Connects to a Redis-backed Celery broker, listens for task events, and streams them to a browser over WebSocket.

## What's in the box

- **Backend** (FastAPI): subscribes to Celery events, stores task history in SQLite, pushes updates to connected browsers via WebSocket
- **Frontend**: simple dashboard showing task states, timestamps, and any tracebacks

## Running it

```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --reload
```

Expects a Redis broker on `localhost:6379`. Change the URI in `main.py` if yours is elsewhere.

Open `http://localhost:8000` and watch your tasks roll in.

## Why

Flower is fine but heavy. Sometimes you just want to see what's happening without installing half the internet.
