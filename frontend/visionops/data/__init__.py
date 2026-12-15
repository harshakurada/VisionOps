"""Data access. Screens call get_provider() and never talk to a service directly."""
from .provider import ApiError, NotConnected, get_provider

__all__ = ["ApiError", "NotConnected", "get_provider"]
