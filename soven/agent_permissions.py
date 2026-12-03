
"""
SOVEN Agent Permissions

Defines explicit action permissions for specialized agents.
Uses deny-by-default behavior and supports human approval
for sensitive operations.
"""


class AgentPermissionManager:

    def __init__(self):
        self.policies = {}

    # --------------------------------------------------
    # VALIDATION
    # --------------------------------------------------

    @staticmethod
    def _validate_agent_id(agent_id):
        if not isinstance(agent_id, str) or not agent_id.strip():
            raise ValueError("Agent ID must be a non-empty string.")

        return agent_id.strip()

    @staticmethod
    def _validate_actions(actions):
        if actions is None:
            return set()

        if isinstance(actions, str):
            raise TypeError("Actions must be an iterable of strings.")

        try:
            validated = set(actions)
        except TypeError as exc:
            raise TypeError("Actions must be an iterable of strings.") from exc

        if any(
            not isinstance(action, str) or not action.strip()
            for action in validated
        ):
            raise ValueError("Every action must be a non-empty string.")

        return {action.strip() for action in validated}

    # --------------------------------------------------
    # POLICY MANAGEMENT
    # --------------------------------------------------

    def register_agent(
        self,
        agent_id,
        allowed_actions=None,
        approval_required_actions=None,
    ):
        """Register an agent's explicit action permissions."""

        agent_id = self._validate_agent_id(agent_id)

        if agent_id in self.policies:
            raise ValueError(
                f"Permissions already registered for agent: {agent_id}"
            )

        allowed = self._validate_actions(allowed_actions)
        approval_required = self._validate_actions(
            approval_required_actions
        )

        if not approval_required.issubset(allowed):
            raise ValueError(
                "Approval-required actions must also be allowed actions."
            )

        self.policies[agent_id] = {
            "allowed_actions": allowed,
            "approval_required_actions": approval_required,
        }

        return self.get_policy(agent_id)

    def update_agent_permissions(
        self,
        agent_id,
        allowed_actions=None,
        approval_required_actions=None,
    ):
        """Replace an agent's permission policy."""

        agent_id = self._validate_agent_id(agent_id)

        if agent_id not in self.policies:
            raise ValueError(
                f"No permission policy registered for agent: {agent_id}"
            )

        allowed = self._validate_actions(allowed_actions)
        approval_required = self._validate_actions(
            approval_required_actions
        )

        if not approval_required.issubset(allowed):
            raise ValueError(
                "Approval-required actions must also be allowed actions."
            )

        self.policies[agent_id] = {
            "allowed_actions": allowed,
            "approval_required_actions": approval_required,
        }

        return self.get_policy(agent_id)

    def get_policy(self, agent_id):
        """Return a safe copy of an agent's permission policy."""

        agent_id = self._validate_agent_id(agent_id)

        if agent_id not in self.policies:
            raise ValueError(
                f"No permission policy registered for agent: {agent_id}"
            )

        policy = self.policies[agent_id]

        return {
            "agent_id": agent_id,
            "allowed_actions": sorted(policy["allowed_actions"]),
            "approval_required_actions": sorted(
                policy["approval_required_actions"]
            ),
        }

    def list_policies(self):
        """Return all registered agent policies."""

        return {
            agent_id: self.get_policy(agent_id)
            for agent_id in sorted(self.policies)
        }

    # --------------------------------------------------
    # PERMISSION CHECKS
    # --------------------------------------------------

    def check_permission(
        self,
        agent_id,
        action,
        approved=False,
    ):
        """
        Evaluate whether an agent may perform an action.

        Unknown agents and unlisted actions are denied.
        Approval-required actions remain blocked until
        explicit approval is supplied.
        """

        agent_id = self._validate_agent_id(agent_id)

        if not isinstance(action, str) or not action.strip():
            raise ValueError("Action must be a non-empty string.")

        action = action.strip()

        if not isinstance(approved, bool):
            raise TypeError("Approved must be a boolean.")

        policy = self.policies.get(agent_id)

        if policy is None:
            return {
                "agent_id": agent_id,
                "action": action,
                "allowed": False,
                "requires_approval": False,
                "reason": "No permission policy is registered.",
            }

        if action not in policy["allowed_actions"]:
            return {
                "agent_id": agent_id,
                "action": action,
                "allowed": False,
                "requires_approval": False,
                "reason": "Action is not permitted for this agent.",
            }

        if action in policy["approval_required_actions"] and not approved:
            return {
                "agent_id": agent_id,
                "action": action,
                "allowed": False,
                "requires_approval": True,
                "reason": "Explicit approval is required.",
            }

        return {
            "agent_id": agent_id,
            "action": action,
            "allowed": True,
            "requires_approval": False,
            "reason": (
                "Action approved."
                if action in policy["approval_required_actions"]
                else "Action is permitted."
            ),
        }
