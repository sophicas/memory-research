"""Read-only localhost FastAPI backend for the Global Memory Industry Intelligence System."""

from memory_intel.api.app import app, create_app

__all__ = ["app", "create_app"]
