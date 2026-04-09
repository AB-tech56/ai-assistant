from agents.base_agent import BaseAgent


class ChatAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            "Jsi přátelský osobní AI asistent. Odpovídej přirozeně, stručně a užitečně.",
            model="gpt-5.4-nano"
        )