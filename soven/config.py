"""
SOVEN Configuration
Central settings for the system.
"""

SYSTEM_NAME = "SOVEN"
VERSION = "0.1.0"

# Operating settings
DEBUG_MODE = True
HUMAN_APPROVAL_REQUIRED = True

# AI providers (not connected yet)
AI_PROVIDERS = [
    "openai",
    "anthropic",
    "google",
    "xai"
]

# System departments
DEPARTMENTS = [
    "content_operations",
    "research",
    "software_development",
    "business_operations",
    "finance"
]