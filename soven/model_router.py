"""
SOVEN Model Router

Routes tasks between providers, handles fallback,
records routing decisions, and measures provider performance.
"""

from time import perf_counter

from soven.provider_manager import ProviderManager
from soven.provider_health import ProviderHealth
from soven.routing_log import RoutingLog
from soven.model_selector import ModelSelector
from soven.routing_metrics import RoutingMetrics


class ModelRouter:

    def __init__(
        self,
        provider_manager=None,
        provider_health=None,
        config=None,
        routing_log=None,
        selector=None,
        manager=None,
        health=None,
        metrics=None,
    ):
        self.provider_manager = provider_manager or manager
        self.provider_health = provider_health or health

        if self.provider_manager is None:
            raise ValueError("A provider manager is required.")

        if self.provider_health is None:
            raise ValueError("A provider health manager is required.")

        self.config = config
        self.routing_log = routing_log or RoutingLog()
        self.metrics = metrics or RoutingMetrics()
        self.selector = selector

        if self.selector is None and self.config is not None:
            self.selector = ModelSelector(
                manager=self.provider_manager,
                health=self.provider_health,
                config=self.config,
            )

        self.routing_rules = {
            "reasoning": "mock",
            "coding": "mock",
            "research": "mock",
            "social": "mock",
            "multimodal": "mock",
            "content": "mock",
        }

        if self.selector is not None or self.config is not None:
            self.capability_rules = {
                "reasoning": "text",
                "coding": "coding",
                "research": "research",
                "social": "text",
                "content": "text",
                "multimodal": "vision",
            }
        else:
            self.capability_rules = {
                task: "text" for task in self.routing_rules
            }

        self.fallback_rules = {
            "mock": "backup",
        }

        self.routing_history = []
        self.last_error = ""

    def _record(self, entry):
        self.routing_history.append(entry)

        if self.routing_log is not None:
            task = entry.get("task_type", "unknown")
            provider = entry.get("provider", "unknown")
            status = entry.get("status", "unknown")
            reason = entry.get("reason")

            if reason is None:
                reason = entry.get("error", status)

            self.routing_log.record(
                task,
                provider,
                f"{status}: {reason}",
            )

    def _record_metric(
        self,
        task,
        provider,
        success,
        latency,
        source="production",
        error=None,
    ):
        try:
            self.metrics.record_attempt(
                task=task,
                provider=provider,
                success=success,
                latency_seconds=latency,
                error=error,
                source=source,
            )
        except Exception as metric_error:
            self._record({
                "task_type": task,
                "provider": provider,
                "status": "metrics_error",
                "reason": str(metric_error),
            })

    def _get_provider_chain(self, task_type):
        if self.selector is not None:
            selection = self.selector.select(task_type)
            ranked_providers = selection.get(
                "ranked_providers",
                [],
            )

            preferred = []

            for item in ranked_providers:
                if isinstance(item, dict):
                    provider_name = item.get("provider")
                else:
                    provider_name = item

                if (
                    isinstance(provider_name, str)
                    and provider_name.strip()
                ):
                    preferred.append(provider_name.strip())

        elif self.config is not None:
            preferred = self.config.get_task_preferences(
                task_type
            )

        else:
            preferred = [self.routing_rules[task_type]]

        chain = []
        visited = set()

        def add_provider(provider_name):
            if provider_name in visited:
                return

            visited.add(provider_name)
            chain.append(provider_name)

            fallback = self.fallback_rules.get(provider_name)

            if fallback:
                add_provider(fallback)

        for provider_name in preferred:
            add_provider(provider_name)

        return chain

    def route(self, task_type, prompt):
        if task_type not in self.routing_rules:
            raise ValueError(f"Unknown task type: {task_type}")

        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("Prompt cannot be empty.")

        required_capability = self.capability_rules[task_type]
        provider_chain = self._get_provider_chain(task_type)
        self.last_error = ""

        for provider_name in provider_chain:
            generation_started = None
            provider = None

            try:
                provider = self.provider_manager.get_provider(
                    provider_name
                )

                if not self.provider_health.is_available(provider_name):
                    self._record({
                        "task_type": task_type,
                        "provider": provider_name,
                        "status": "skipped",
                        "reason": "Provider unavailable",
                    })
                    continue

                if not provider.supports(required_capability):
                    self._record({
                        "task_type": task_type,
                        "provider": provider_name,
                        "status": "skipped",
                        "reason": (
                            f"Missing capability: {required_capability}"
                        ),
                    })
                    continue

                generation_started = perf_counter()

                response = provider.generate_response(prompt)

                latency = perf_counter() - generation_started

                measurement_source = getattr(
                    provider,
                    "measurement_source",
                    "production",
                )

                self._record_metric(
                    task=task_type,
                    provider=provider_name,
                    success=True,
                    latency=latency,
                    source=measurement_source,
                )

                self.provider_health.mark_available(provider_name)

                self._record({
                    "task_type": task_type,
                    "provider": provider_name,
                    "status": "success",
                    "reason": "Response generated",
                    "latency_seconds": round(latency, 4),
                })

                return response

            except Exception as error:
                # Keep the error of a model that actually ran; a later
                # "not registered" fallback must not hide it.
                if generation_started is not None or not self.last_error:
                    self.last_error = f"{provider_name}: {error}"

                # A refusal or an empty answer is about this one prompt, not
                # the provider: keep using it for every other request. (One
                # declined Lost Sheep script on 2026-12-18 took Claude out for
                # 60 s and the five scripts written alongside it all failed.)
                if not getattr(error, "request_specific", False):
                    self.provider_health.mark_unavailable(provider_name)

                if generation_started is not None:
                    latency = perf_counter() - generation_started

                    measurement_source = getattr(
                        provider,
                        "measurement_source",
                        "production",
                    )

                    self._record_metric(
                        task=task_type,
                        provider=provider_name,
                        success=False,
                        latency=latency,
                        source=measurement_source,
                        error=str(error),
                    )

                self._record({
                    "task_type": task_type,
                    "provider": provider_name,
                    "status": "failed",
                    "error": str(error),
                })

        return "No available provider could handle this request."

    def get_persistent_history(self):
        if self.routing_log is None:
            return []

        return self.routing_log.get_entries()

    def get_provider_stats(self, provider, task=None):
        return self.metrics.get_provider_stats(
            provider,
            task=task,
        )

    def get_all_provider_stats(self, task=None):
        return self.metrics.get_all_provider_stats(
            task=task,
        )

    def get_task_stats(self):
        return self.metrics.get_task_stats()