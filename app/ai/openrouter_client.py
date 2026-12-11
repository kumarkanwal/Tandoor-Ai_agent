"""OpenRouter chat adapter; embeddings continue to use Cohere."""

from types import SimpleNamespace
from typing import Any

import httpx

from app.ai.cohere_client import AIConfigurationError, AIProviderError
from app.core.config import get_settings


class ToolCall:
    def __init__(self, data: dict):
        self.data = data
        self.id = data["id"]
        self.function = SimpleNamespace(**data["function"])

    def model_dump(self, **_: Any) -> dict:
        return self.data


def _openrouter_messages(messages: list[dict]) -> list[dict]:
    converted = []
    for message in messages:
        if message["role"] == "tool":
            content = message["content"]
            if isinstance(content, list):
                content = "\n".join(str(part["document"]["data"]) for part in content)
            converted.append(
                {
                    "role": "tool",
                    "tool_call_id": message["tool_call_id"],
                    "content": content,
                }
            )
        elif message["role"] == "assistant" and "tool_calls" in message:
            converted.append(
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": message["tool_calls"],
                }
            )
        else:
            converted.append(message)
    return converted


class OpenRouterClient:
    provider = "OpenRouter"
    key_setting = "openrouter_api_key"
    endpoint = "https://openrouter.ai/api/v1/chat/completions"

    async def chat(
        self, *, model: str, messages: list[dict], tools: list[dict] | None = None
    ):
        key = getattr(get_settings(), self.key_setting)
        if not key or not key.get_secret_value().strip():
            raise AIConfigurationError(f"{self.provider} API key is not configured.")
        payload = {"model": model, "messages": _openrouter_messages(messages)}
        if tools is not None:
            payload["tools"] = tools
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(
                    self.endpoint,
                    headers={"Authorization": f"Bearer {key.get_secret_value()}"},
                    json=payload,
                )
                response.raise_for_status()
                message = response.json()["choices"][0]["message"]
                content = message.get("content") or ""
                return SimpleNamespace(
                    message=SimpleNamespace(
                        content=[SimpleNamespace(type="text", text=content)],
                        tool_calls=[
                            ToolCall(call) for call in (message.get("tool_calls") or [])
                        ],
                        tool_plan=None,
                    )
                )
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            if code in (401, 403):
                detail = f"{self.provider} rejected the API key or account access (HTTP {code})."
            elif code == 429:
                detail = (
                    f"{self.provider} rate limit exceeded (HTTP 429). Try again later."
                )
            elif code in (400, 404, 422):
                detail = f"{self.provider} rejected the model or request (HTTP {code}). Check the model ID and request compatibility."
            else:
                detail = f"{self.provider} returned HTTP {code}. Try again later."
            raise AIProviderError(detail) from exc
        except httpx.RequestError as exc:
            raise AIProviderError(
                f"Could not connect to {self.provider}. Check network access and try again."
            ) from exc
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise AIProviderError(
                f"{self.provider} returned an invalid response."
            ) from exc


class GroqClient(OpenRouterClient):
    provider = "Groq"
    key_setting = "groq_api_key"
    endpoint = "https://api.groq.com/openai/v1/chat/completions"
