"""
SOVEN Agent Registry

Registers, discovers, and manages specialized agents.
"""

from soven.base_agent import BaseAgent


class AgentRegistry:
    """Central registry for SOVEN agents."""

    def __init__(self):
        self.agents = {}

    def register_agent(self, agent):
        """Register a specialized agent."""

        if not isinstance(agent, BaseAgent):
            raise TypeError(
                "Agent must inherit from BaseAgent."
            )

        if agent.agent_id in self.agents:
            raise ValueError(
                f"Agent '{agent.agent_id}' is already registered."
            )

        self.agents[agent.agent_id] = agent

        return agent

    def get_agent(self, agent_id):
        """Retrieve an agent by its ID."""

        if agent_id not in self.agents:
            raise ValueError(
                f"Agent '{agent_id}' is not registered."
            )

        return self.agents[agent_id]

    def list_agents(self):
        """Return all registered agent IDs."""

        return list(self.agents.keys())

    def find_by_task(self, task_type):
        """Find agents capable of handling a task."""

        matching_agents = [
            agent
            for agent in self.agents.values()
            if agent.supports_task(task_type)
        ]

        return sorted(
            matching_agents,
            key=lambda agent: (
                agent.priority,
                agent.agent_id,
            ),
        )

    def get_agent_information(self):
        """Return information about every registered agent."""

        return {
            agent_id: agent.get_info()
            for agent_id, agent in self.agents.items()
        }