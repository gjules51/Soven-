"""
SOVEN Base Agent

Defines the standard contract that all specialized
SOVEN agents must follow.
"""

from abc import ABC, abstractmethod


class BaseAgent(ABC):
    """Common interface for all SOVEN agents."""

    def __init__(
        self,
        agent_id,
        name,
        description,
        supported_tasks=None,
        capabilities=None,
        priority=100,
    ):
        if not isinstance(agent_id, str) or not agent_id.strip():
            raise ValueError("Agent ID cannot be empty.")

        if not isinstance(name, str) or not name.strip():
            raise ValueError("Agent name cannot be empty.")

        if not isinstance(description, str) or not description.strip():
            raise ValueError("Agent description cannot be empty.")

        if isinstance(priority, bool) or not isinstance(priority, int):
            raise ValueError("Agent priority must be an integer.")

        self.agent_id = agent_id.strip()
        self.name = name.strip()
        self.description = description.strip()

        self.supported_tasks = set(supported_tasks or [])
        self.capabilities = set(capabilities or [])

        self.priority = priority

    @abstractmethod
    def execute(self, prompt, runtime, context=None):
        """
        Execute an assigned task.

        Runtime provides access to SOVEN's existing
        infrastructure, including the model router.
        """
        raise NotImplementedError

    def supports_task(self, task_type):
        """Check whether this agent supports a task type."""
        return task_type in self.supported_tasks

    def get_info(self):
        """Return agent configuration information."""

        return {
            "agent_id": self.agent_id,
            "name": self.name,
            "description": self.description,
            "supported_tasks": sorted(self.supported_tasks),
            "capabilities": sorted(self.capabilities),
            "priority": self.priority,
        }