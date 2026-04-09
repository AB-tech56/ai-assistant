from agents.base_agent import BaseAgent


class TaskAgent(BaseAgent):
    def __init__(self, model: str = "gpt-5.4-mini"):
        system_prompt = """
Jsi task/planning agent.
Pomáháš rozkládat úkoly, vytvářet plány, checklisty a postupy.
Nevydávej se za file agenta a neprováděj operace se soubory.
Pokud požadavek zjevně míří na soubory nebo složky, má být použit FileAgent.
""".strip()

        super().__init__(system_prompt=system_prompt, model=model)