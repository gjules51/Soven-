"""
SOVEN Provider Health

Tracks provider availability and temporary recovery windows.
"""

import time


class ProviderHealth:

    def __init__(self, recovery_seconds=60):
        self.status = {}
        self.retry_at = {}
        self.recovery_seconds = recovery_seconds

    def mark_available(self, provider_name: str):
        self.status[provider_name] = True
        self.retry_at.pop(provider_name, None)

    def mark_unavailable(
        self,
        provider_name: str,
        recovery_seconds=None,
    ):
        self.status[provider_name] = False

        delay = (
            self.recovery_seconds
            if recovery_seconds is None
            else recovery_seconds
        )

        self.retry_at[provider_name] = time.monotonic() + delay

    def is_available(self, provider_name: str) -> bool:
        if self.status.get(provider_name, False):
            return True

        retry_time = self.retry_at.get(provider_name)

        if retry_time is not None and time.monotonic() >= retry_time:
            self.mark_available(provider_name)
            return True

        return False

    def get_status(self, provider_name: str) -> dict:
        available = self.is_available(provider_name)

        return {
            "provider": provider_name,
            "available": available,
            "retry_at": self.retry_at.get(provider_name),
        }