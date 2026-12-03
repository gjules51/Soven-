
"""
SOVEN Model Selection Engine

Ranks providers using:
- Task preferences
- Provider availability
- Supported capabilities
- Provider configuration
- Verified production performance

Synthetic and evaluation measurements never influence
production model rankings.
"""

from soven.provider_manager import ProviderManager
from soven.provider_health import ProviderHealth
from soven.provider_config import ProviderConfig


class ModelSelector:

    CAPABILITY_REQUIREMENTS = {
        "reasoning": "text",
        "coding": "coding",
        "research": "research",
        "social": "text",
        "content": "text",
        "multimodal": "vision",
    }

    MINIMUM_ATTEMPTS = 5
    MAX_PERFORMANCE_BONUS = 20
    MAX_LATENCY_PENALTY = 10

    def __init__(
        self,
        manager: ProviderManager,
        health: ProviderHealth,
        config: ProviderConfig,
        metrics=None,
        capability_requirements=None,
    ):
        self.manager = manager
        self.health = health
        self.config = config
        self.metrics = metrics
        self.capability_requirements = dict(
            capability_requirements or self.CAPABILITY_REQUIREMENTS
        )

    def _performance_adjustment(self, provider_name, task_type):

        if self.metrics is None:
            return {
                "adjustment": 0,
                "data_used": False,
                "reason": "Performance metrics not connected",
                "source": "production",
            }

        stats = self.metrics.get_provider_stats(
            provider=provider_name,
            task=task_type,
            source="production",
        )

        attempts = stats["total_attempts"]

        if attempts < self.MINIMUM_ATTEMPTS:
            return {
                "adjustment": 0,
                "data_used": False,
                "reason": (
                    f"Insufficient production data: "
                    f"{attempts}/{self.MINIMUM_ATTEMPTS} attempts"
                ),
                "attempts": attempts,
                "source": "production",
            }

        success_rate = stats["success_rate"]
        average_latency = stats["average_latency_seconds"]

        reliability_bonus = (
            success_rate * self.MAX_PERFORMANCE_BONUS
        )

        latency_penalty = min(
            average_latency,
            self.MAX_LATENCY_PENALTY,
        )

        adjustment = reliability_bonus - latency_penalty

        return {
            "adjustment": round(adjustment, 2),
            "data_used": True,
            "reason": "Production performance history applied",
            "attempts": attempts,
            "success_rate": success_rate,
            "average_latency_seconds": average_latency,
            "reliability_bonus": round(reliability_bonus, 2),
            "latency_penalty": round(latency_penalty, 2),
            "source": "production",
        }

    def select(self, task_type):

        if task_type not in self.capability_requirements:
            raise ValueError(
                f"Unknown task type: {task_type}"
            )

        required_capability = self.capability_requirements[
            task_type
        ]

        preferences = self.config.get_task_preferences(
            task_type
        )

        ranked = []
        excluded = []

        for priority, provider_name in enumerate(preferences):

            provider_config = self.config.get_provider(
                provider_name
            )

            if not provider_config["enabled"]:
                excluded.append({
                    "provider": provider_name,
                    "reason": "disabled",
                })
                continue

            try:
                provider = self.manager.get_provider(
                    provider_name
                )
            except KeyError:
                excluded.append({
                    "provider": provider_name,
                    "reason": "not_registered",
                })
                continue

            if not self.health.is_available(provider_name):
                excluded.append({
                    "provider": provider_name,
                    "reason": "unavailable",
                })
                continue

            if not provider.supports(required_capability):
                excluded.append({
                    "provider": provider_name,
                    "reason": "unsupported_capability",
                })
                continue

            preference_score = max(
                1,
                100 - priority * 10,
            )

            performance = self._performance_adjustment(
                provider_name,
                task_type,
            )

            final_score = max(
                1,
                round(
                    preference_score
                    + performance["adjustment"],
                    2,
                ),
            )

            ranked.append({
                "provider": provider_name,
                "model": provider.model,
                "priority": priority + 1,
                "capability": required_capability,
                "preference_score": preference_score,
                "performance_adjustment": performance["adjustment"],
                "performance": performance,
                "score": final_score,
                "reason": (
                    "Ranked using configured preferences "
                    "and production performance"
                ),
            })

        ranked.sort(
            key=lambda item: (
                item["score"],
                -item["priority"],
            ),
            reverse=True,
        )

        return {
            "task_type": task_type,
            "required_capability": required_capability,
            "primary": ranked[0] if ranked else None,
            "alternatives": ranked[1:],
            "ranked_providers": ranked,
            "excluded_providers": excluded,
            "selection_method": "production_performance_aware",
            "performance_source": "production",
        }

    def explain(self, task_type):

        result = self.select(task_type)

        if result["primary"] is None:
            return (
                f"No eligible provider found for {task_type}."
            )

        primary = result["primary"]
        performance = primary["performance"]

        explanation = (
            f"Selected {primary['provider']} "
            f"({primary['model']}) for {task_type}. "
            f"Final score: {primary['score']}. "
            f"Preference score: {primary['preference_score']}."
        )

        if performance["data_used"]:
            explanation += (
                f" Production performance adjustment: "
                f"{performance['adjustment']}. "
                f"Based on {performance['attempts']} attempts."
            )
        else:
            explanation += (
                f" Performance adjustment not applied: "
                f"{performance['reason']}."
            )

        explanation += (
            f" {len(result['alternatives'])} alternative(s) available."
        )

        return explanation
