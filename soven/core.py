from soven.config import (
    SYSTEM_NAME,
    VERSION,
    DEBUG_MODE,
    HUMAN_APPROVAL_REQUIRED,
    AI_PROVIDERS,
    DEPARTMENTS,
)


def initialize():
    print(f"{SYSTEM_NAME} system initialized.")
    print(f"Version: {VERSION}")
    print(f"Debug mode: {DEBUG_MODE}")
    print(f"Human approval required: {HUMAN_APPROVAL_REQUIRED}")
    print(f"Available AI providers: {', '.join(AI_PROVIDERS)}")
    print(f"Departments: {', '.join(DEPARTMENTS)}")


if __name__ == "__main__":
    initialize()