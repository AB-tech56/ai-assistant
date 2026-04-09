from core.memory_manager import MemoryManager
from core.router import decide
from agents.task_agent import TaskAgent
from agents.chat_agent import ChatAgent


def main():
    print("=== SPOUSTIM MAIN.PY ===")

    memory_manager = MemoryManager()
    memory = memory_manager.load()

    task_agent = TaskAgent()
    chat_agent = ChatAgent()

    if not memory:
        memory.append({
            "role": "system",
            "content": "Jsi osobní AI asistent, který si pamatuje konverzaci."
        })
        memory_manager.save(memory)

    while True:
        user_input = input("\nAI_CHAT> ").strip()

        if user_input.lower() in ["exit", "quit"]:
            print("👋 Konec")
            break

        decision = decide(user_input)
        print(f"[DECISION] {decision}")

        memory.append({"role": "user", "content": user_input})

        if decision == "TASK":
            print("[AGENT] TaskAgent")
            result = task_agent.run(user_input, memory)
        else:
            print("[AGENT] ChatAgent")
            result = chat_agent.run(user_input, memory)

        memory.append({"role": "assistant", "content": result})
        memory_manager.save(memory)

        print("\nAI:", result)


if __name__ == "__main__":
    main()