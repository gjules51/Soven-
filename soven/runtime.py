
"""
SOVEN Runtime

Connects AI providers, task classification, model selection,
intelligent routing, persistent memory, lifecycle management,
provider performance monitoring, agent orchestration,
shared agent context, handoff history, controlled tools,
and multi-agent chain orchestration.
"""

from soven.provider_manager import ProviderManager
from soven.provider_health import ProviderHealth
from soven.provider_config import ProviderConfig
from soven.model_router import ModelRouter
from soven.memory_manager import MemoryManager
from soven.memory_lifecycle import MemoryLifecycle
from soven.task_selector import TaskSelector
from soven.model_selector import ModelSelector
from soven.agent_orchestrator import AgentOrchestrator
from soven.agent_context import AgentContextManager
from soven.handoff_history import HandoffHistory
from soven.tool_registry import ToolRegistry

from soven.openai_provider import OpenAIProvider
from soven.anthropic_provider import AnthropicProvider
from soven.gemini_provider import GeminiProvider
from soven.xai_provider import XAIProvider

from soven.mock_provider import MockProvider
from soven.backup_provider import BackupProvider

from soven.settings import settings


class SovenRuntime:

    def __init__(self, mock_only=False):
        if not isinstance(mock_only, bool):
            raise TypeError("mock_only must be a boolean.")

        self.mock_only = mock_only

        # Core infrastructure
        self.manager = ProviderManager()
        self.health = ProviderHealth()
        self.provider_config = ProviderConfig()

        # Persistent memory
        # Semantic memory turns on automatically when an OpenAI key exists.
        self.memory = MemoryManager(
            semantic_enabled=False if self.mock_only else None,
        )
        self.memory_lifecycle = MemoryLifecycle(self.memory)

        # Task classification
        self.task_selector = TaskSelector()

        # Register available providers
        self._register_providers()

        # Model selection
        self.model_selector = ModelSelector(
            manager=self.manager,
            health=self.health,
            config=self.provider_config,
            capability_requirements=(
                {
                    "reasoning": "text",
                    "coding": "text",
                    "research": "text",
                    "social": "text",
                    "content": "text",
                    "multimodal": "vision",
                }
                if self.mock_only
                else None
            ),
        )

        # Intelligent routing
        self.router = ModelRouter(
            manager=self.manager,
            health=self.health,
            config=self.provider_config,
            selector=self.model_selector,
        )

        if self.mock_only:
            self.router.capability_rules = dict(
                self.model_selector.capability_requirements
            )

        self.model_selector.metrics = self.router.metrics

        # Provider fallback chain
        self.router.fallback_rules = (
            {"mock": "backup"}
            if self.mock_only
            else {
                # Claude is primary.
                "anthropic": "openai",
                "openai": "google",
                "google": "xai",
                "xai": "mock",
                "mock": "backup",
            }
        )

        # Shared agent context
        self.agent_context = AgentContextManager()

        # Persistent handoff history uses the same database
        self.handoff_history = HandoffHistory(
            db_path=self.agent_context.db_path
        )

        # Agent orchestration
        self.agent_orchestrator = AgentOrchestrator(
            runtime=self
        )
        self.agent_orchestrator.register_default_agents()

        # Central tool registry
        self.tool_registry = ToolRegistry()

    # --------------------------------------------------
    # PROVIDER REGISTRATION
    # --------------------------------------------------

    def _register_providers(self):
        """Register providers whose credentials are configured.

        Claude (Anthropic) is the primary provider.
        """
        if self.mock_only:
            for provider_name in ("openai", "anthropic", "google", "xai"):
                self.provider_config.disable_provider(provider_name)

            self.manager.register_provider(MockProvider())
            self.manager.register_provider(BackupProvider())
            self.health.mark_available("mock")
            self.health.mark_available("backup")

            for provider_name in ("mock", "backup"):
                self.provider_config.enable_provider(provider_name)

            for task_type in ("reasoning", "coding", "research", "social", "content"):
                self.provider_config.set_task_preferences(
                    task_type,
                    ["mock", "backup"],
                )
            return

        if settings.ANTHROPIC_API_KEY:
            model = self.provider_config.get_provider(
                "anthropic"
            )["default_model"]

            self.manager.register_provider(
                AnthropicProvider(model=model)
            )

            self.provider_config.enable_provider("anthropic")
            self.health.mark_available("anthropic")
        else:
            self.provider_config.disable_provider("anthropic")

        if settings.OPENAI_API_KEY:
            # Long-form scripts need room: allow long outputs.
            self.manager.register_provider(
                OpenAIProvider(max_output_tokens=16000)
            )
            self.provider_config.enable_provider("openai")
            self.health.mark_available("openai")

        if settings.GEMINI_API_KEY:
            model = self.provider_config.get_provider(
                "google"
            )["default_model"]

            self.manager.register_provider(
                GeminiProvider(model=model)
            )

            self.provider_config.enable_provider("google")
            self.health.mark_available("google")

        if settings.XAI_API_KEY:
            model = self.provider_config.get_provider(
                "xai"
            )["default_model"]

            self.manager.register_provider(
                XAIProvider(model=model)
            )

            self.provider_config.enable_provider("xai")
            self.health.mark_available("xai")

        self.manager.register_provider(MockProvider())
        self.manager.register_provider(BackupProvider())

        self.health.mark_available("mock")
        self.health.mark_available("backup")

    # --------------------------------------------------
    # MEMORY CONTEXT
    # --------------------------------------------------

    def _add_memory_context(self, prompt):
        context = self.memory.build_context(prompt)

        if context:
            return (
                f"{context}\n\n"
                f"CURRENT REQUEST:\n{prompt}"
            )

        return prompt

    # --------------------------------------------------
    # AI REQUESTS
    # --------------------------------------------------

    def ask(self, task_type, prompt, use_memory=True):

        if self.mock_only and task_type == "multimodal":
            if not isinstance(prompt, str) or not prompt.strip():
                raise ValueError("Prompt cannot be empty.")
            return (
                "Unsupported capability: mock-only mode provides text "
                "responses only; multimodal input is not available."
            )

        if use_memory:
            prompt = self._add_memory_context(prompt)

        return self.router.route(task_type, prompt)

    def ask_auto(self, prompt, use_memory=True):

        classification = self.task_selector.classify(prompt)
        task_type = classification["task_type"]

        response = self.ask(
            task_type=task_type,
            prompt=prompt,
            use_memory=use_memory,
        )

        return {
            "task_type": task_type,
            "classification": classification,
            "response": response,
        }

    # --------------------------------------------------
    # AGENT ORCHESTRATION
    # --------------------------------------------------

    def ask_agent(
        self,
        prompt,
        task_type=None,
        use_memory=True,
        context=None,
    ):
        return self.agent_orchestrator.dispatch(
            prompt=prompt,
            task_type=task_type,
            use_memory=use_memory,
            context=context,
        )

    def list_agents(self):
        return self.agent_orchestrator.list_agents()

    def get_agent_information(self):
        return self.agent_orchestrator.get_agent_information()

    # --------------------------------------------------
    # AGENT HANDOFF
    # --------------------------------------------------

    def handoff_agent(
        self,
        task_id,
        from_agent,
        to_agent,
        prompt,
        task_type=None,
        use_memory=True,
        approved=False,
    ):
        return self.agent_orchestrator.handoff(
            task_id=task_id,
            from_agent=from_agent,
            to_agent=to_agent,
            prompt=prompt,
            task_type=task_type,
            use_memory=use_memory,
            approved=approved,
        )

    # --------------------------------------------------
    # MULTI-AGENT CHAIN
    # --------------------------------------------------

    def run_agent_chain(
        self,
        task_id,
        lead_agent,
        specialist_agent,
        original_prompt,
        specialist_prompt,
        lead_task_type="coding",
        specialist_task_type="research",
        use_memory=True,
        approved=False,
    ):
        """
        Run a controlled two-agent chain.

        The lead agent delegates specialist work, receives
        the specialist response, and resumes the original task.

        Execution is synchronous.
        """

        return self.agent_orchestrator.run_agent_chain(
            task_id=task_id,
            lead_agent=lead_agent,
            specialist_agent=specialist_agent,
            original_prompt=original_prompt,
            specialist_prompt=specialist_prompt,
            lead_task_type=lead_task_type,
            specialist_task_type=specialist_task_type,
            use_memory=use_memory,
            approved=approved,
        )

    # --------------------------------------------------
    # SHARED AGENT CONTEXT
    # --------------------------------------------------

    def create_shared_task(
        self,
        owner_agent,
        participants=None,
        initial_context=None,
    ):
        return self.agent_context.create_task(
            owner_agent=owner_agent,
            participants=participants,
            initial_context=initial_context,
        )

    def add_task_participant(
        self,
        task_id,
        owner_agent,
        agent_id,
    ):
        return self.agent_context.add_participant(
            task_id=task_id,
            owner_agent=owner_agent,
            agent_id=agent_id,
        )

    def write_task_context(
        self,
        task_id,
        agent_id,
        key,
        value,
    ):
        return self.agent_context.write(
            task_id=task_id,
            agent_id=agent_id,
            key=key,
            value=value,
        )

    def read_task_context(
        self,
        task_id,
        agent_id,
        key=None,
    ):
        return self.agent_context.read(
            task_id=task_id,
            agent_id=agent_id,
            key=key,
        )

    def add_task_note(self, task_id, agent_id, content):
        return self.agent_context.add_note(
            task_id=task_id,
            agent_id=agent_id,
            content=content,
        )

    def get_task_notes(self, task_id, agent_id):
        return self.agent_context.get_notes(
            task_id=task_id,
            agent_id=agent_id,
        )

    def update_shared_task_status(
        self,
        task_id,
        agent_id,
        status,
    ):
        return self.agent_context.update_status(
            task_id=task_id,
            agent_id=agent_id,
            status=status,
        )

    def get_shared_task(self, task_id, agent_id):
        return self.agent_context.get_task(
            task_id=task_id,
            agent_id=agent_id,
        )

    def list_shared_tasks(self, agent_id):
        return self.agent_context.list_tasks(agent_id)

    # --------------------------------------------------
    # HANDOFF HISTORY
    # --------------------------------------------------

    def get_handoff(self, handoff_id):
        return self.handoff_history.get_handoff(handoff_id)

    def get_task_handoff_history(self, task_id):
        return self.handoff_history.get_task_history(task_id)

    def get_agent_handoff_history(self, agent_id):
        return self.handoff_history.get_agent_history(agent_id)

    def get_all_handoff_history(self, limit=100):
        return self.handoff_history.get_all_history(limit=limit)

    def get_handoff_summary(self):
        return self.handoff_history.get_summary()

    # --------------------------------------------------
    # TOOL REGISTRY
    # --------------------------------------------------

    def register_tool(
        self,
        name,
        description,
        required_action,
        handler,
        allowed_agents=None,
    ):
        return self.tool_registry.register_tool(
            name=name,
            description=description,
            required_action=required_action,
            handler=handler,
            allowed_agents=allowed_agents,
        )

    def list_tools(self):
        return self.tool_registry.list_tools()

    def get_tool_information(self):
        return self.tool_registry.get_all_tool_information()

    def execute_tool(
        self,
        name,
        agent_id,
        arguments=None,
        approved=False,
    ):
        return self.tool_registry.execute(
            name=name,
            agent_id=agent_id,
            orchestrator=self.agent_orchestrator,
            arguments=arguments,
            approved=approved,
        )

    # --------------------------------------------------
    # MODEL SELECTION
    # --------------------------------------------------

    def select_model(self, task_type):
        return self.model_selector.select(task_type)

    def explain_model_selection(self, task_type):
        return self.model_selector.explain(task_type)

    # --------------------------------------------------
    # MEMORY MANAGEMENT
    # --------------------------------------------------

    def review_memories(self, limit=500):
        return self.memory_lifecycle.review(limit=limit)

    def preview_memory_deletion(self, memory_id):
        return self.memory_lifecycle.preview_deletion(memory_id)

    def delete_memory(self, memory_id, approved=False):
        return self.memory_lifecycle.delete_approved(
            memory_id,
            approved=approved,
        )

    # --------------------------------------------------
    # PROVIDER MANAGEMENT
    # --------------------------------------------------

    def list_providers(self):
        return self.manager.list_providers()

    def get_provider_information(self):
        return self.manager.get_provider_info()

    def get_enabled_providers(self):
        return self.provider_config.get_enabled_providers()

    # --------------------------------------------------
    # ROUTING HISTORY
    # --------------------------------------------------

    def get_routing_history(self):
        return self.router.routing_history.copy()

    def get_persistent_routing_history(self):
        return self.router.get_persistent_history()

    # --------------------------------------------------
    # PROVIDER PERFORMANCE
    # --------------------------------------------------

    def get_provider_stats(self, provider, task=None):
        return self.router.get_provider_stats(
            provider,
            task=task,
        )

    def get_all_provider_stats(self, task=None):
        return self.router.get_all_provider_stats(
            task=task,
        )

    def get_task_performance(self):
        return self.router.get_task_stats()

    def get_performance_history(self, source=None):
        return self.router.metrics.get_history(
            source=source
        )

    def get_performance_dashboard(self):
        return self.router.metrics.get_dashboard_data()


# ------------------------------------------------------
# RUNTIME FACTORY
# ------------------------------------------------------

def create_runtime(mock_only=False):
    return SovenRuntime(mock_only=mock_only)
