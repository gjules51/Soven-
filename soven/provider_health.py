"""
SOVEN Provider Health Checks
"""

class ProviderHealth:

    def __init__(self):
        self.status = {}

    def mark_available(self, provider_name: str):
        self.status[provider_name] = True

    def mark_unavailable(self, provider_name: str):
        self.status[provider_name] = False

    def is_available(self, provider_name: str) -> bool:
        return self.status.get(provider_name, False)