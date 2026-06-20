"""
event_loop_manager.py — Safely captures the main FastAPI event loop for background workers.
"""

import asyncio
from typing import Optional


class EventLoopManager:
    """Singleton to hold the primary asyncio event loop."""
    _instance = None
    _loop: Optional[asyncio.AbstractEventLoop] = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Store the running event loop."""
        self._loop = loop

    def get_loop(self) -> Optional[asyncio.AbstractEventLoop]:
        """Retrieve the stored event loop."""
        return self._loop


# Global singleton instance
event_loop_manager = EventLoopManager()
