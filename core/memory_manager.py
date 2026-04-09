import json
import os


class MemoryManager:
    def __init__(self, path="memory/memory.json", max_messages=12):
        self.path = path
        self.max_messages = max_messages
        os.makedirs(os.path.dirname(self.path), exist_ok=True)

    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return data
                return []
        except Exception:
            return []

    def save(self, memory):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(memory, f, indent=2, ensure_ascii=False)

    def append_turn(self, role, content):
        memory = self.load()
        memory.append({"role": role, "content": content})
        self.save(memory)

    def get_recent_messages(self, limit=None):
        memory = self.load()
        actual_limit = self.max_messages if limit is None else limit
        if actual_limit <= 0:
            return []
        return memory[-actual_limit:]