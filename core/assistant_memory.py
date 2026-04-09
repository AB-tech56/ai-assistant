import json
import os


class AssistantMemory:
    def __init__(self, path="memory/assistant_memory.json"):
        self.path = path
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.data = self.load()

    def default_data(self):
        return {
            "profile": {
                "name": "",
                "preferences": {},
                "facts": []
            },
            "session": {
                "current_topic": "",
                "last_user_goal": "",
                "notes": []
            }
        }

    def load(self):
        if not os.path.exists(self.path):
            return self.default_data()

        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            return self.default_data()

        default = self.default_data()
        default["profile"].update(data.get("profile", {}))
        default["session"].update(data.get("session", {}))
        return default

    def save(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)

    def set_current_topic(self, topic):
        self.data["session"]["current_topic"] = topic
        self.save()

    def set_last_user_goal(self, goal):
        self.data["session"]["last_user_goal"] = goal
        self.save()

    def add_session_note(self, note):
        notes = self.data["session"].setdefault("notes", [])
        notes.append(note)
        self.data["session"]["notes"] = notes[-10:]
        self.save()

    def get_session_context(self):
        return self.data["session"]

    def set_profile_name(self, name):
        self.data["profile"]["name"] = name
        self.save()

    def set_preference(self, key, value):
        prefs = self.data["profile"].setdefault("preferences", {})
        prefs[key] = value
        self.save()

    def add_fact(self, fact):
        facts = self.data["profile"].setdefault("facts", [])
        if fact not in facts:
            facts.append(fact)
        self.data["profile"]["facts"] = facts[-50:]
        self.save()

    def get_profile_context(self):
        return self.data["profile"]

    def clear_session(self):
        self.data["session"] = {
            "current_topic": "",
            "last_user_goal": "",
            "notes": []
        }
        self.save()

    def build_context_messages(self):
        messages = []

        profile = self.get_profile_context()
        session = self.get_session_context()

        profile_lines = []
        if profile.get("name"):
            profile_lines.append(f"Jméno uživatele: {profile['name']}")
        if profile.get("preferences"):
            profile_lines.append(
                f"Preference: {json.dumps(profile['preferences'], ensure_ascii=False)}"
            )
        if profile.get("facts"):
            profile_lines.append(
                "Důležitá fakta o uživateli: " + "; ".join(profile["facts"])
            )

        if profile_lines:
            messages.append({
                "role": "system",
                "content": "Profil uživatele:\n" + "\n".join(profile_lines)
            })

        session_lines = []
        if session.get("current_topic"):
            session_lines.append(f"Aktuální téma: {session['current_topic']}")
        if session.get("last_user_goal"):
            session_lines.append(f"Poslední uživatelský cíl: {session['last_user_goal']}")
        if session.get("notes"):
            session_lines.append("Poznámky k sezení: " + "; ".join(session["notes"]))

        if session_lines:
            messages.append({
                "role": "system",
                "content": "Kontext aktuální relace:\n" + "\n".join(session_lines)
            })

        return messages