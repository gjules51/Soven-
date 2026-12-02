"""
SOVEN Backup Provider

Simulates an alternative AI provider.
"""

from soven.base_provider import BaseProvider


class BackupProvider(BaseProvider):

    def __init__(self):
        super().__init__("backup")

    def generate_response(self, prompt: str) -> str:
        return f"[BACKUP RESPONSE] Alternative provider received: {prompt}"