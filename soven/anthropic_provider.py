"""
SOVEN Anthropic Provider

Real Claude integration using the official Anthropic Python SDK.
Claude is SOVEN's primary provider.
"""

from anthropic import Anthropic

from soven.base_provider import BaseProvider
from soven.settings import settings

DEFAULT_CLAUDE_MODEL = "claude-opus-5-5"


class RequestSpecificError(RuntimeError):
    """Claude answered, but not usably, for this one prompt.

    The router keeps Claude available for other requests.
    """

    request_specific = True


class AnthropicProvider(BaseProvider):

    def __init__(
        self,
        model: str = DEFAULT_CLAUDE_MODEL,
        max_tokens: int = 16000,
        effort: str = "medium",
    ):
        if not settings.ANTHROPIC_API_KEY:
            raise RuntimeError(
                "ANTHROPIC_API_KEY is missing. "
                "Check the project root .env file."
            )

        super().__init__(
            provider_name="anthropic",
            model=model,
            capabilities=[
                "text",
                "reasoning",
                "coding",
                "research",
            ],
        )

        self.max_tokens = max_tokens
        self.effort = effort

        # The SDK retries transient errors (rate limits, overload) itself.
        # A long video's script (about 2,000 words plus scenes) takes several
        # minutes to write; 120 seconds cut it off and the run fell back to
        # another model.
        self.client = Anthropic(
            api_key=settings.ANTHROPIC_API_KEY,
            timeout=600.0,
            max_retries=2,
        )

    def generate_response(self, prompt: str) -> str:
        if not prompt or not prompt.strip():
            raise ValueError("Prompt cannot be empty.")

        # Server-side fallback: if Claude declines on a safety classifier,
        # the API re-runs the request on a fallback Claude model.
        response = self.client.beta.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            output_config={"effort": self.effort},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
        )

        from soven import usage
        usage.record_claude(response, purpose="router")

        if response.stop_reason == "refusal":
            raise RequestSpecificError("Claude declined this request.")

        text_blocks = [
            block.text
            for block in response.content
            if getattr(block, "type", None) == "text"
        ]

        if not text_blocks:
            raise RequestSpecificError(
                "Anthropic returned no text content."
            )

        return "\n".join(text_blocks)
