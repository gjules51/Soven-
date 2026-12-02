
"""
SOVEN Tool Registry

Central registry for tools available to specialized agents.

Every execution passes through agent authorization.
Authorization decisions and execution outcomes are
recorded in the persistent audit log.
"""

from time import perf_counter

from soven.tool_audit_log import ToolAuditLog


class ToolRegistry:

    def __init__(self, audit_log=None):
        self.tools = {}
        self.audit_log = audit_log or ToolAuditLog()

    # --------------------------------------------------
    # VALIDATION
    # --------------------------------------------------

    @staticmethod
    def _validate_name(name, field_name="Name"):
        if not isinstance(name, str) or not name.strip():
            raise ValueError(
                f"{field_name} must be a non-empty string."
            )

        return name.strip()

    # --------------------------------------------------
    # TOOL REGISTRATION
    # --------------------------------------------------

    def register_tool(
        self,
        name,
        description,
        required_action,
        handler,
        allowed_agents=None,
    ):
        """Register a trusted tool handler."""

        name = self._validate_name(name, "Tool name")
        description = self._validate_name(
            description,
            "Description",
        )
        required_action = self._validate_name(
            required_action,
            "Required action",
        )

        if name in self.tools:
            raise ValueError(f"Tool already registered: {name}")

        if not callable(handler):
            raise TypeError("Tool handler must be callable.")

        if allowed_agents is None:
            agent_scope = None
        else:
            if isinstance(allowed_agents, str):
                raise TypeError(
                    "Allowed agents must be an iterable."
                )

            try:
                agent_scope = {
                    self._validate_name(agent, "Agent ID")
                    for agent in allowed_agents
                }
            except TypeError as exc:
                raise TypeError(
                    "Allowed agents must be an iterable."
                ) from exc

        self.tools[name] = {
            "name": name,
            "description": description,
            "required_action": required_action,
            "handler": handler,
            "allowed_agents": agent_scope,
        }

        return self.get_tool_info(name)

    # --------------------------------------------------
    # TOOL DISCOVERY
    # --------------------------------------------------

    def list_tools(self):
        return sorted(self.tools.keys())

    def get_tool_info(self, name):
        """Return metadata without exposing the handler."""

        name = self._validate_name(name, "Tool name")
        tool = self.tools.get(name)

        if tool is None:
            raise ValueError(f"Unknown tool: {name}")

        return {
            "name": tool["name"],
            "description": tool["description"],
            "required_action": tool["required_action"],
            "allowed_agents": (
                sorted(tool["allowed_agents"])
                if tool["allowed_agents"] is not None
                else None
            ),
        }

    def get_all_tool_information(self):
        return {
            name: self.get_tool_info(name)
            for name in self.list_tools()
        }

    # --------------------------------------------------
    # AUDIT HELPERS
    # --------------------------------------------------

    def _record(
        self,
        agent_id,
        tool,
        authorization,
        status,
        duration_seconds=None,
        error_type=None,
    ):
        return self.audit_log.record(
            agent_id=agent_id,
            tool_name=tool["name"],
            required_action=tool["required_action"],
            authorization=authorization,
            status=status,
            duration_seconds=duration_seconds,
            error_type=error_type,
        )

    # --------------------------------------------------
    # AUTHORIZED EXECUTION
    # --------------------------------------------------

    def execute(
        self,
        name,
        agent_id,
        orchestrator,
        arguments=None,
        approved=False,
    ):
        """
        Execute a registered tool after authorization.

        Denied attempts are logged.
        Authorized attempts receive a separate authorization
        event followed by a success or failure event.
        """

        name = self._validate_name(name, "Tool name")
        agent_id = self._validate_name(agent_id, "Agent ID")

        if orchestrator is None:
            raise ValueError("Agent orchestrator is required.")

        if not isinstance(arguments, dict) and arguments is not None:
            raise TypeError(
                "Tool arguments must be a dictionary."
            )

        tool = self.tools.get(name)

        if tool is None:
            raise ValueError(f"Unknown tool: {name}")

        # Check the tool's explicit agent scope.
        allowed_agents = tool["allowed_agents"]

        if (
            allowed_agents is not None
            and agent_id not in allowed_agents
        ):
            self._record(
                agent_id=agent_id,
                tool=tool,
                authorization=False,
                status="denied",
                error_type="PermissionError",
            )

            raise PermissionError(
                f"Agent {agent_id} is not permitted "
                f"to use tool {name}."
            )

        # Enforce the agent's permission policy.
        try:
            orchestrator.authorize_action(
                agent_id=agent_id,
                action=tool["required_action"],
                approved=approved,
            )

        except PermissionError as exc:
            self._record(
                agent_id=agent_id,
                tool=tool,
                authorization=False,
                status="denied",
                error_type=type(exc).__name__,
            )
            raise

        # Record authorization before running the handler.
        self._record(
            agent_id=agent_id,
            tool=tool,
            authorization=True,
            status="authorized",
        )

        start_time = perf_counter()

        try:
            result = tool["handler"](**(arguments or {}))

        except Exception as exc:
            duration = perf_counter() - start_time

            self._record(
                agent_id=agent_id,
                tool=tool,
                authorization=True,
                status="failed",
                duration_seconds=duration,
                error_type=type(exc).__name__,
            )

            raise

        duration = perf_counter() - start_time

        self._record(
            agent_id=agent_id,
            tool=tool,
            authorization=True,
            status="succeeded",
            duration_seconds=duration,
        )

        return result

    # --------------------------------------------------
    # AUDIT ACCESS
    # --------------------------------------------------

    def get_audit_history(self, limit=None):
        return self.audit_log.get_history(limit=limit)

    def get_audit_summary(self):
        return self.audit_log.get_summary()
