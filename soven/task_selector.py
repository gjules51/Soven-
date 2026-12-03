
"""
SOVEN Task Selector

Classifies requests using weighted keyword matching,
phrase detection, confidence scoring, and secondary task detection.
"""


class TaskSelector:

    TASK_KEYWORDS = {
        "coding": {
            "high": [
                "write code",
                "debug",
                "fix this bug",
                "build an application",
                "write a python function",
                "create a script",
                "refactor",
                "implement an api",
            ],
            "normal": [
                "python",
                "javascript",
                "program",
                "function",
                "database",
                "algorithm",
                "software",
                "terminal",
                "compile",
                "developer",
            ],
        },

        "research": {
            "high": [
                "conduct research",
                "find reliable sources",
                "investigate",
                "compare the evidence",
                "research the history",
                "market research",
            ],
            "normal": [
                "research",
                "statistics",
                "historical",
                "evidence",
                "sources",
                "report",
                "current events",
            ],
        },

        "social": {
            "high": [
                "write social media captions",
                "create instagram captions",
                "create tiktok content",
                "generate hashtags",
                "content calendar",
                "youtube shorts",
                "marketing campaign",
            ],
            "normal": [
                "caption",
                "hashtag",
                "instagram",
                "tiktok",
                "youtube",
                "streamer",
                "audience",
                "engagement",
                "viral",
                "marketing",
            ],
        },

        "multimodal": {
            "high": [
                "analyze this image",
                "describe this picture",
                "analyze this screenshot",
                "transcribe this audio",
                "analyze this video",
            ],
            "normal": [
                "image",
                "picture",
                "photo",
                "screenshot",
                "visual",
                "video",
                "diagram",
                "audio",
                "voice",
            ],
        },

        "reasoning": {
            "high": [
                "evaluate these options",
                "think through this problem",
                "develop a strategy",
                "help me make a decision",
                "solve this problem",
                "analyze this situation",
            ],
            "normal": [
                "reason",
                "strategy",
                "decision",
                "explain",
                "plan",
                "problem",
                "recommend",
                "logic",
                "analyze",
            ],
        },
    }

    TASK_PRIORITY = [
        "coding",
        "research",
        "social",
        "multimodal",
        "reasoning",
    ]

    def classify(self, prompt):
        """Return primary task, secondary tasks, and confidence."""

        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("A non-empty prompt is required.")

        normalized = " ".join(prompt.lower().split())

        scores = {}
        matches = {}

        for task, groups in self.TASK_KEYWORDS.items():
            high_matches = [
                phrase
                for phrase in groups["high"]
                if phrase in normalized
            ]

            normal_matches = [
                word
                for word in groups["normal"]
                if word in normalized
            ]

            scores[task] = (
                len(high_matches) * 3
                + len(normal_matches)
            )

            matches[task] = {
                "high": high_matches,
                "normal": normal_matches,
            }

        ranked = sorted(
            self.TASK_PRIORITY,
            key=lambda task: (
                scores[task],
                -self.TASK_PRIORITY.index(task),
            ),
            reverse=True,
        )

        primary_task = ranked[0]

        if scores[primary_task] == 0:
            primary_task = "reasoning"

        secondary_tasks = [
            task
            for task in ranked
            if task != primary_task and scores[task] > 0
        ]

        total_score = sum(scores.values())

        confidence = (
            scores[primary_task] / total_score
            if total_score > 0
            else 0.0
        )

        return {
            "task_type": primary_task,
            "secondary_tasks": secondary_tasks,
            "confidence": round(confidence, 3),
            "scores": scores,
            "matched_keywords": matches,
            "classification_method": "weighted_rule_based",
        }

