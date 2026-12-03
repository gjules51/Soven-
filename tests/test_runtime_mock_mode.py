import pytest

import soven.runtime as runtime_module
from soven.agent_context import AgentContextManager
from soven.memory import SovenMemory
from soven.memory_manager import MemoryManager
from soven.routing_log import RoutingLog
from soven.routing_metrics import RoutingMetrics
from soven.tool_audit_log import ToolAuditLog
from soven.tool_registry import ToolRegistry


@pytest.fixture
def offline_runtime(monkeypatch, tmp_path):
    memory_database = tmp_path / "memory.db"
    context_database = tmp_path / "agent_context.db"
    audit_path = tmp_path / "tools.jsonl"
    routing_path = tmp_path / "routing.jsonl"
    metrics_path = tmp_path / "metrics.jsonl"
    memory_options = []

    def make_memory_manager(**kwargs):
        memory_options.append(kwargs.copy())
        return MemoryManager(
            database_path=memory_database,
            **kwargs,
        )

    monkeypatch.setattr(runtime_module, "MemoryManager", make_memory_manager)
    monkeypatch.setattr(
        runtime_module,
        "AgentContextManager",
        lambda: AgentContextManager(db_path=context_database),
    )
    monkeypatch.setattr(
        runtime_module,
        "ToolRegistry",
        lambda: ToolRegistry(audit_log=ToolAuditLog(audit_path)),
    )
    monkeypatch.setattr(
        "soven.model_router.RoutingLog",
        lambda: RoutingLog(log_path=routing_path),
    )
    monkeypatch.setattr(
        "soven.model_router.RoutingMetrics",
        lambda: RoutingMetrics(metrics_path=metrics_path),
    )

    def forbidden_provider(*args, **kwargs):
        raise AssertionError("A live provider was initialized in mock-only mode.")

    for provider_name in (
        "OpenAIProvider",
        "AnthropicProvider",
        "GeminiProvider",
        "XAIProvider",
    ):
        monkeypatch.setattr(runtime_module, provider_name, forbidden_provider)
    for key_name in (
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "GEMINI_API_KEY",
        "XAI_API_KEY",
    ):
        monkeypatch.setattr(runtime_module.settings, key_name, None)
    monkeypatch.setattr(
        "soven.semantic_memory.OpenAIEmbeddingProvider",
        forbidden_provider,
    )

    runtime = runtime_module.SovenRuntime(mock_only=True)
    assert memory_options == [{"semantic_enabled": False}]
    assert runtime.memory.semantic_memory is None
    assert runtime.memory.memory.database_path == memory_database
    assert runtime.agent_context.db_path == context_database
    return runtime


def test_mock_only_runtime_routes_supported_text_tasks_offline(offline_runtime):
    runtime = offline_runtime

    assert set(runtime.list_providers()) == {"mock", "backup"}
    assert set(runtime.get_enabled_providers()) == {"mock", "backup"}
    for task_type in ("reasoning", "coding", "research", "social"):
        response = runtime.ask(
            task_type=task_type,
            prompt=f"Handle a {task_type} task",
            use_memory=False,
        )
        assert response.startswith("[MOCK AI RESPONSE]")


def test_mock_only_mode_clearly_rejects_multimodal(offline_runtime):
    runtime = offline_runtime

    response = runtime.ask(
        task_type="multimodal",
        prompt="Analyze this image",
        use_memory=False,
    )

    assert "Unsupported capability" in response
    assert "text responses only" in response
    assert "[MOCK AI RESPONSE]" not in response
    assert runtime.select_model("multimodal")["primary"] is None

    with pytest.raises(ValueError, match="Prompt cannot be empty"):
        runtime.ask("multimodal", " ", use_memory=False)


def test_mock_only_mode_falls_back_to_backup(offline_runtime):
    runtime = offline_runtime

    def fail_mock(_prompt):
        raise RuntimeError("simulated mock failure")

    runtime.manager.get_provider("mock").generate_response = fail_mock

    response = runtime.ask(
        task_type="reasoning",
        prompt="Check fallback",
        use_memory=False,
    )

    assert response.startswith("[BACKUP RESPONSE]")


def test_mock_only_factory_and_agent_dispatch(offline_runtime):
    runtime = offline_runtime

    response = runtime.ask_agent(
        prompt="Analyze this picture",
        task_type="multimodal",
        use_memory=False,
    )

    assert response["response"].startswith("Unsupported capability")
    assert response["agent_id"] == "multimodal"


def test_mock_only_argument_must_be_boolean():
    with pytest.raises(TypeError, match="mock_only must be a boolean"):
        runtime_module.SovenRuntime(mock_only="true")


def test_runtime_factory_accepts_mock_only(monkeypatch):
    created = []

    class MockOnlyRuntime:
        def __init__(self, mock_only=False):
            created.append(mock_only)

    monkeypatch.setattr(runtime_module, "SovenRuntime", MockOnlyRuntime)

    runtime_module.create_runtime(mock_only=True)

    assert created == [True]


def test_mock_only_memory_uses_test_scoped_database_without_embeddings(
    offline_runtime,
):
    assert isinstance(offline_runtime.memory.memory, SovenMemory)
