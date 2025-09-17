import asyncio
import json
import time
from typing import Dict, Any, Set, Optional
from celery import Celery
from celery.events.state import State
from celery.events import EventReceiver
from datetime import datetime
import threading
import queue


class CeleryTaskMonitor:
    def __init__(self, broker_uri: str):
        self.broker_uri = broker_uri
        self.celery_app = Celery('celmon', broker=broker_uri)
        self.state = State()
        self.task_queue = queue.Queue()
        self._monitoring = False
        self._monitor_thread = None

    def start_monitoring(self):
        """Start monitoring Celery tasks in a separate thread."""
        if self._monitoring:
            return

        # Enable events via management command
        try:
            self.celery_app.control.enable_events()
            print("Enabled Celery events")
        except Exception as e:
            print(f"Could not enable events (this is normal if no workers are running): {e}")

        self._monitoring = True
        self._monitor_thread = threading.Thread(target=self._monitor_loop, daemon=True)
        self._monitor_thread.start()

    def stop_monitoring(self):
        """Stop monitoring Celery tasks."""
        self._monitoring = False
        if self._monitor_thread:
            self._monitor_thread.join(timeout=5)

    def _monitor_loop(self):
        """Main monitoring loop that runs in a separate thread."""
        try:
            with self.celery_app.connection() as connection:
                recv = EventReceiver(connection, handlers={
                    '*': self._on_event,
                })

                print("Connected to broker, monitoring for events...")
                retry_count = 0
                max_retries = 5

                while self._monitoring:
                    try:
                        recv.capture(limit=None, timeout=2.0, wakeup=True)
                        retry_count = 0  # Reset on successful capture
                    except Exception as e:
                        if "Connection refused" in str(e):
                            retry_count += 1
                            if retry_count <= max_retries:
                                print(f"No events available, retrying ({retry_count}/{max_retries})...")
                                time.sleep(5)
                            else:
                                print("No Celery workers with events enabled found. Monitor will wait for workers to start.")
                                time.sleep(30)  # Wait longer when no workers
                                retry_count = 0  # Reset for next attempt
                        else:
                            print(f"Error in monitoring loop: {e}")
                            time.sleep(1)
        except Exception as e:
            print(f"Failed to connect to broker: {e}")
            print("Make sure Redis is running and broker URI is correct")

    def _on_event(self, event: Dict[str, Any]):
        """Handle incoming Celery events."""
        try:
            # Update internal state
            self.state.event(event)

            # Extract task information
            task_data = self._extract_task_data(event)
            if task_data:
                # Put task data in queue for async processing
                self.task_queue.put(task_data)

        except Exception as e:
            print(f"Error processing event: {e}")

    def _extract_task_data(self, event: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Extract relevant task data from Celery event."""
        event_type = event.get('type', '')

        # We're interested in task events
        if not event_type.startswith('task-'):
            return None

        uuid = event.get('uuid')
        if not uuid:
            return None

        # Get task from state
        task = self.state.tasks.get(uuid)
        if not task:
            return None

        return {
            'uuid': uuid,
            'name': task.name or event.get('name', 'unknown'),
            'args': task.args or [],
            'kwargs': task.kwargs or {},
            'state': task.state or 'UNKNOWN',
            'timestamp': event.get('timestamp', datetime.now().timestamp()),
            'eta': task.eta.isoformat() if task.eta else None,
            'exception': getattr(task, 'exception', None),
            'traceback': getattr(task, 'traceback', None),
            'result': getattr(task, 'result', None),
            'runtime': getattr(task, 'runtime', None),
            'retries': getattr(task, 'retries', 0),
        }

    def get_task_updates(self) -> list:
        """Get any new task updates from the queue."""
        updates = []
        while not self.task_queue.empty():
            try:
                updates.append(self.task_queue.get_nowait())
            except queue.Empty:
                break
        return updates

    def get_current_tasks(self) -> Dict[str, Any]:
        """Get current state of all tasks."""
        tasks = {}
        for uuid, task in self.state.tasks.items():
            tasks[uuid] = {
                'uuid': uuid,
                'name': task.name,
                'args': task.args or [],
                'kwargs': task.kwargs or {},
                'state': task.state,
                'timestamp': task.timestamp,
                'eta': task.eta.isoformat() if task.eta else None,
                'exception': getattr(task, 'exception', None),
                'traceback': getattr(task, 'traceback', None),
                'result': getattr(task, 'result', None),
                'runtime': getattr(task, 'runtime', None),
                'retries': getattr(task, 'retries', 0),
            }
        return tasks