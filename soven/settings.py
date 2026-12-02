"""
SOVEN Settings
Loads environment variables securely.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Locate the project root
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Load the root .env file
ENV_FILE = PROJECT_ROOT / ".env"
load_dotenv(ENV_FILE)


class Settings:
    SYSTEM_NAME = "SOVEN"
    ENVIRONMENT = os.getenv("SOVEN_ENV", "development")
    LOG_LEVEL = os.getenv("SOVEN_LOG_LEVEL", "INFO")

    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
    ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
    XAI_API_KEY = os.getenv("XAI_API_KEY")


settings = Settings()