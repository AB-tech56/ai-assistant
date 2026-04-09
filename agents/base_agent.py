import json
from typing import Any

from core.llm import call_llm


class BaseAgent:
    def __init__(self, system_prompt: str, model: str = "gpt-5.4-mini"):
        self.system_prompt = system_prompt.strip()
        self.model = model

    def _estimate_tokens_from_text(self, text: str) -> int:
        if not text:
            return 0
        return max(1, len(text) // 4)

    def _estimate_tokens_from_messages(self, messages: list[dict[str, Any]]) -> int:
        total = 0

        for msg in messages:
            role = str(msg.get("role", ""))
            content = str(msg.get("content", ""))

            total += 4
            total += self._estimate_tokens_from_text(role)
            total += self._estimate_tokens_from_text(content)

        total += 2
        return total

    def build_messages(
        self,
        user_input: str,
        memory: list[dict[str, Any]] | None,
    ) -> tuple[list[dict[str, str]], bool]:
        memory = memory or []

        cleaned_memory: list[dict[str, str]] = []

        for msg in memory:
            role = str(msg.get("role", "")).strip().lower()
            content = str(msg.get("content", ""))

            # důležité: nepouštět cizí system messages dál
            if role not in {"user", "assistant"}:
                continue

            cleaned_memory.append({
                "role": role,
                "content": content
            })

        messages: list[dict[str, str]] = []

        if self.system_prompt:
            messages.append({
                "role": "system",
                "content": self.system_prompt
            })

        messages.extend(cleaned_memory)

        messages.append({
            "role": "user",
            "content": str(user_input)
        })

        return messages, True

    def debug_messages(self, messages: list[dict[str, Any]], system_prompt_added: bool) -> None:
        try:
            serialized = json.dumps(messages, ensure_ascii=False)
            estimated_tokens = self._estimate_tokens_from_messages(messages)

            print("=== BASE_AGENT DEBUG START ===")
            print(f"Model: {self.model}")
            print(f"Messages count: {len(messages)}")
            print(f"Serialized chars: {len(serialized)}")
            print(f"Estimated input tokens: {estimated_tokens}")
            print(f"System prompt added by agent: {system_prompt_added}")
            print("Last 6 messages preview:")

            for msg in messages[-6:]:
                role = str(msg.get("role", ""))
                content = str(msg.get("content", ""))[:300].replace("\n", "\\n")
                print(f"- {role}: {content}")

            print("=== BASE_AGENT DEBUG END ===")
        except Exception as e:
            print(f"BASE_AGENT DEBUG ERROR: {e}")

    def run(self, user_input: str, memory: list[dict[str, Any]] | None) -> Any:
        messages, system_prompt_added = self.build_messages(user_input, memory)
        self.debug_messages(messages, system_prompt_added)

        return call_llm(
            messages,
            model=self.model,
        )