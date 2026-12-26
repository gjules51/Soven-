"""
Lost Sheep's AI: Claude, and OpenAI when Claude can't.

The shared router (soven/runtime.py) ends its list with a simulated AI made
for tests, and gives OpenAI 30 seconds and one try. When Claude declined a
subject and OpenAI was slow, the simulated answer hid both reasons and the
script was lost (2026-12-18, 23 and 24). Here only real AIs answer, OpenAI
gets the time a script takes, and a failure says why. The other channel keeps
the shared router as it is.
"""

import re

from soven.anthropic_provider import AnthropicProvider, RequestSpecificError
from soven.openai_provider import OpenAIProvider

SIMULATED = ("mock", "backup")
SECONDS = 240.0      # a script took 21 s when measured; a long one takes minutes


class PatientOpenAI(OpenAIProvider):
    """OpenAI with time to finish; an unfinished answer is a failure."""

    def __init__(self, **options):
        super().__init__(max_output_tokens=16000, **options)
        self.client = self.client.with_options(timeout=SECONDS, max_retries=1)

    def generate_response(self, prompt: str) -> str:
        if not prompt or not prompt.strip():
            raise ValueError("Prompt cannot be empty.")
        response = self.client.responses.create(
            model=self.model, input=prompt, max_output_tokens=self.max_output_tokens)
        if getattr(response, "status", "completed") != "completed":
            why = getattr(getattr(response, "incomplete_details", None), "reason", "") or "no reason"
            raise RequestSpecificError(f"the answer wasn't finished ({why})")
        if not (response.output_text or "").strip():
            raise RequestSpecificError("the answer was empty")
        return response.output_text


class WholeClaude(AnthropicProvider):
    """A blank answer is a failure too, so OpenAI is asked."""

    def generate_response(self, prompt: str) -> str:
        reply = super().generate_response(prompt)
        if not reply.strip():
            raise RequestSpecificError("the answer was empty")
        return reply


OWN = re.compile(r"Claude declined this request\.|Anthropic returned no text content\.|"
                 r"the answer was empty|the answer wasn't finished \([a-z_ ]{1,30}\)")
CAUSES = (("timed out", "timed out"), ("credit", "out of credit"), ("quota", "out of credit"), ("billing", "out of credit"),
          ("rate limit", "too many requests"), ("overloaded", "overloaded"),
          ("api key", "the key was refused"), ("authentication", "the key was refused"),
          ("connection", "no connection"))


def plain(error: Exception) -> str:
    """A failure without the service's own words: the journal and the logs
    are public, and those can hold a part of a key."""

    text = str(error)
    if OWN.fullmatch(text):
        return text
    code = re.search(r"Error code: (\d{3})", text)
    cause = next((said for word, said in CAUSES if word in text.lower()),
                 type(error).__name__)
    return cause + (f" ({code[1]})" if code else "")


def careful(ask):
    """ask, with plain() failures: before the shared router writes them to
    its logs."""

    def answer(prompt):
        try:
            return ask(prompt)
        except Exception as error:
            failure = RuntimeError(plain(error))
            failure.request_specific = getattr(error, "request_specific", False)
        raise failure
    return answer


class RealAnswers:
    """The router, with every AI's own last reason when none of them answered
    (a failed one rests for a minute, so it may not have been asked)."""

    def __init__(self, router):
        self._router, self._reasons = router, {}

    def __getattr__(self, name):
        return getattr(self._router, name)

    @property
    def last_error(self) -> str:
        return "; ".join(f"{name}: {reason}" for name, reason in self._reasons.items())

    def route(self, task_type, prompt):
        before = len(self._router.routing_history)
        reply = self._router.route(task_type, prompt)
        for call in self._router.routing_history[before:]:
            if call.get("status") == "success":
                self._reasons.pop(call["provider"], None)
            elif call.get("error") and "is not registered" not in str(call["error"]):
                self._reasons[call["provider"]] = str(call["error"])
        return reply


def router(openai_key: str = ""):
    """openai_key: for a job whose OPENAI_API_KEY isn't set because the other
    channel's part of that job must not have it (the nightly review)."""

    from soven import runtime as shared
    from soven.settings import settings

    runtime = shared.create_runtime()
    providers = runtime.manager.providers
    for name in SIMULATED:
        providers.pop(name, None)
    if "anthropic" in providers:
        providers["anthropic"] = WholeClaude(model=providers["anthropic"].model)
    if openai_key and not settings.OPENAI_API_KEY:
        providers["openai"] = _with_key(openai_key)
        runtime.provider_config.enable_provider("openai")
        runtime.health.mark_available("openai")
    elif "openai" in providers:
        providers["openai"] = PatientOpenAI()
    for provider in providers.values():
        provider.generate_response = careful(provider.generate_response)
    return RealAnswers(runtime.router)


def _with_key(key: str) -> PatientOpenAI:
    """The provider reads its key from the settings: lend it, then take it back."""

    from soven.settings import settings

    before, settings.OPENAI_API_KEY = settings.OPENAI_API_KEY, key
    try:
        return PatientOpenAI()
    finally:
        settings.OPENAI_API_KEY = before
