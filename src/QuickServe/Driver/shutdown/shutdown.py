"""
QuickServe shutdown handler.

Author: Quintin Dunn
Date: 12/12/2026
"""

import logging
import signal
import time
from threading import Event, Thread, Lock
from typing import Callable

logger = logging.getLogger(__name__)


class Shutdown:
    def __init__(self):
        self.callbacks = []
        self.callbacks_left = 0
        self.callbacks_lock = Lock()
        self.shutdown_event: Event = Event()

        signal.signal(signal.SIGINT, self.handle_shutdown)
        signal.signal(signal.SIGTERM, self.handle_shutdown)

    def register_callback(self, func: Callable) -> None:
        self.callbacks.append(func)
        self.callbacks_left += 1

    def _execute_callback(self, callback):
        try:
            callback()
        except Exception as e:
            logger.exception("Shutdown callback failed: %s", e)
        finally:
            with self.callbacks_lock:
                self.callbacks_left -= 1

    def handle_shutdown(self, signum, frame):
        logger.info("Received shutdown signal: %d", signum)

        self.callbacks_left = len(self.callbacks)

        for callback in self.callbacks:
            Thread(
                target=self._execute_callback, args=(callback,), daemon=False
            ).start()

        while self.callbacks_left != 0:
            time.sleep(1)
        self.shutdown_event.set()
