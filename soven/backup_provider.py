"""
SOVEN Backup Provider

Simulates an alternative AI provider for fallback testing.
"""

from soven.base_provider import BaseProvider


class BackupProvider(BaseProvider):
    """A simulated backup provider."""

    def __init__(self):
        super().__init__(
            provider_name="backup",
            model="backup-simulator",
            capabilities=["text"],
        )

        self.measurement_source = "synthetic"

    def generate_response(self, prompt: str) -> str:
        return f"[BACKUP RESPONSE] Alternative provider received: {prompt}"