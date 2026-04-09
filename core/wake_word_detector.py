import re
import unicodedata


class WakeWordDetector:
    def __init__(self, wake_phrases=None):
        self.wake_phrases = wake_phrases or [
            "slysime se",
            "slysime",
            "slysime se prosim"
        ]

    def normalize(self, text: str) -> str:
        text = text.lower().strip()
        text = unicodedata.normalize("NFD", text)
        text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
        text = re.sub(r"[^a-z0-9\s]", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
        return text

    def detect(self, text: str) -> bool:
        normalized = self.normalize(text)
        return any(phrase in normalized for phrase in self.wake_phrases)

    def remove_wake_phrase(self, text: str) -> str:
        normalized_original = self.normalize(text)

        for phrase in sorted(self.wake_phrases, key=len, reverse=True):
            if phrase in normalized_original:
                cleaned_normalized = normalized_original.replace(phrase, "", 1).strip()
                return cleaned_normalized

        return normalized_original