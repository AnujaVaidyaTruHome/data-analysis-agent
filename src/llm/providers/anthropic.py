import anthropic as _sdk


class AnthropicProvider:
    DEFAULT_MODEL = "claude-sonnet-4-6"

    def __init__(self, api_key: str, model: str) -> None:
        self._client = _sdk.Anthropic(api_key=api_key)
        self._model = model or self.DEFAULT_MODEL

    def _create(self, prompt: str, *, system: str | None = None):
        kwargs: dict = dict(
            model=self._model,
            max_tokens=1024,
            messages=[{"role": "user", "content": prompt}],
        )
        if system:
            kwargs["system"] = system
        return self._client.messages.create(**kwargs)

    def call_model(self, prompt: str, *, system: str | None = None) -> str:
        return self._create(prompt, system=system).content[0].text

    def call_model_usage(
        self, prompt: str, *, system: str | None = None
    ) -> tuple[str, dict]:
        """Return ``(text, {"tokens_in": int, "tokens_out": int})``."""
        msg = self._create(prompt, system=system)
        usage = getattr(msg, "usage", None)
        tokens_in = int(getattr(usage, "input_tokens", 0) or 0)
        tokens_out = int(getattr(usage, "output_tokens", 0) or 0)
        return msg.content[0].text, {"tokens_in": tokens_in, "tokens_out": tokens_out}
