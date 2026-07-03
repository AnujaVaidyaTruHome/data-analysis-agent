from google import genai
from google.genai import types


class GeminiProvider:
    DEFAULT_MODEL = "gemini-3.1-pro"

    def __init__(self, api_key: str, model: str) -> None:
        self._client = genai.Client(api_key=api_key)
        self._model = model or self.DEFAULT_MODEL

    def _generate(self, prompt: str, *, system: str | None = None):
        config = types.GenerateContentConfig(
            system_instruction=system,
        ) if system else None
        return self._client.models.generate_content(
            model=self._model,
            contents=prompt,
            config=config,
        )

    def call_model(self, prompt: str, *, system: str | None = None) -> str:
        return self._generate(prompt, system=system).text

    def call_model_usage(
        self, prompt: str, *, system: str | None = None
    ) -> tuple[str, dict]:
        """Return ``(text, {"tokens_in": int, "tokens_out": int})``."""
        response = self._generate(prompt, system=system)
        usage = getattr(response, "usage_metadata", None)
        tokens_in = int(getattr(usage, "prompt_token_count", 0) or 0)
        tokens_out = int(getattr(usage, "candidates_token_count", 0) or 0)
        return response.text, {"tokens_in": tokens_in, "tokens_out": tokens_out}
