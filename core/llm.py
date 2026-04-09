from __future__ import annotations

import json
from typing import Any

from openai import OpenAI

from config import API_KEY, MODEL

client = OpenAI(api_key=API_KEY)

DEFAULT_INPUT_PRICE_PER_1M = 0.20
DEFAULT_OUTPUT_PRICE_PER_1M = 1.25


def _safe_get_usage_value(usage: Any, field_name: str, default: int = 0) -> int:
    try:
        value = getattr(usage, field_name, default)
        if value is None:
            return default
        return int(value)
    except Exception:
        return default


def _estimate_cost_usd(
    input_tokens: int,
    output_tokens: int,
    input_price_per_1m: float = DEFAULT_INPUT_PRICE_PER_1M,
    output_price_per_1m: float = DEFAULT_OUTPUT_PRICE_PER_1M,
) -> float:
    input_cost = (input_tokens / 1_000_000) * input_price_per_1m
    output_cost = (output_tokens / 1_000_000) * output_price_per_1m
    return input_cost + output_cost


def _preview_messages(
    messages: list[dict[str, Any]],
    max_items: int = 5,
    max_chars: int = 220,
) -> None:
    print("=== MESSAGES PREVIEW START ===")
    total = len(messages)
    start_index = max(0, total - max_items)

    for i, msg in enumerate(messages[start_index:], start=start_index + 1):
        role = str(msg.get("role", ""))
        content = str(msg.get("content", ""))
        content_preview = content[:max_chars].replace("\n", "\\n")
        print(f"[{i}/{total}] {role}: {content_preview}")

    print("=== MESSAGES PREVIEW END ===")


def _normalize_content(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    return str(content)


def call_llm(
    messages: list[dict[str, Any]],
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> str:
    selected_model = model or MODEL

    print("=== OPENAI REQUEST START ===")
    print(f"Model: {selected_model}")
    print(f"Messages count: {len(messages)}")

    try:
        serialized_chars = len(json.dumps(messages, ensure_ascii=False))
        print(f"Approx payload chars: {serialized_chars}")
        _preview_messages(messages)
    except Exception as e:
        print(f"Preview/logging error before request: {e}")

    request_kwargs: dict[str, Any] = {
        "model": selected_model,
        "messages": messages,
    }

    if temperature is not None:
        request_kwargs["temperature"] = temperature

    if max_tokens is not None:
        request_kwargs["max_tokens"] = max_tokens

    response = client.chat.completions.create(**request_kwargs)

    message = response.choices[0].message
    content = _normalize_content(message.content)

    usage = getattr(response, "usage", None)

    if usage is not None:
        input_tokens = _safe_get_usage_value(usage, "prompt_tokens", 0)
        output_tokens = _safe_get_usage_value(usage, "completion_tokens", 0)
        total_tokens = _safe_get_usage_value(
            usage,
            "total_tokens",
            input_tokens + output_tokens,
        )

        estimated_cost = _estimate_cost_usd(input_tokens, output_tokens)

        print("=== OPENAI USAGE ===")
        print(f"prompt_tokens: {input_tokens}")
        print(f"completion_tokens: {output_tokens}")
        print(f"total_tokens: {total_tokens}")
        print(f"estimated_cost_usd: {estimated_cost:.8f}")
        print("====================")
    else:
        print("=== OPENAI USAGE ===")
        print("Usage data not available in response.")
        print("====================")

    if not content.strip():
        print("=== OPENAI REQUEST END ===")
        raise ValueError("Model returned empty content.")

    print("=== OPENAI REQUEST END ===")
    return content