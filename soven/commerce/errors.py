"""Errors raised by SOVEN Commerce."""


class CommerceError(Exception):
    """Base class for commerce errors."""


class ConfigError(CommerceError):
    """A setting is missing, malformed or unsafe."""


class NotFound(CommerceError):
    """No record with that id."""


class InvalidTransition(CommerceError):
    """A record may not move from its current state to the requested one."""


class SensitiveData(CommerceError):
    """A credential or customer detail was about to be stored."""


class ApprovalError(CommerceError, PermissionError):
    """The owner's approval is missing, spent, expired or for something else."""
