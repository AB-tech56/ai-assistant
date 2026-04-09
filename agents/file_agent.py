from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any

from core.llm import call_llm
from agents.base_agent import BaseAgent


class FileAgent(BaseAgent):
    """
    Agent pro bezpečnou práci se soubory pouze uvnitř povoleného root adresáře.
    """

    ALLOWED_ACTIONS = {
        "create_folder",
        "delete_folder",
        "create_file",
        "update_file",
        "delete_file",
        "read_file",
        "list_dir",
    }

    BLOCKED_SUFFIXES = {".exe", ".bat", ".cmd", ".ps1", ".dll", ".msi", ".scr"}

    DIRECT_LIST_PATTERNS = [
        "jaké složky",
        "jaké soubory",
        "jaké fily",
        "jake slozky",
        "jake soubory",
        "jake fily",
        "co je ve složce",
        "co je ve slozce",
        "co je v adresáři",
        "co je v adresari",
        "co tam je",
        "ukaž obsah",
        "ukaz obsah",
        "vypiš obsah",
        "vypis obsah",
        "seznam souborů",
        "seznam souboru",
        "seznam složek",
        "seznam slozek",
        "co obsahuje",
        "jaký je obsah",
        "jaky je obsah",
    ]

    FOLLOWUP_LIST_PATTERNS = [
        "jsou tam",
        "je tam",
        "není tam",
        "neni tam",
        "co je tam",
        "co tam je",
        "jsou v ní",
        "jsou v ni",
        "je v ní",
        "je v ni",
        "a tam",
        "a co tam",
    ]

    def __init__(
        self,
        root_dir: str = r"C:\Users\bocek\Desktop\AI asistent\Projects",
        model: str = "gpt-4.1-mini",
    ):
        self.root_dir = Path(root_dir).resolve()
        self.root_dir.mkdir(parents=True, exist_ok=True)
        self.last_listed_path = "."

        system_prompt = f"""
Jsi agent pro práci se soubory.

Tvůj úkol je převést požadavek uživatele na bezpečný JSON objekt.

Máš povoleno pracovat POUZE uvnitř této složky:
{self.root_dir}

Důležitá pravidla:
- Nikdy nesmíš přistupovat do nadřazené složky.
- Nikdy nesmíš použít cestu mimo povolený root.
- Nikdy nesmíš vracet vysvětlení mimo JSON.
- Nevracej markdown.
- Nevracej code block.
- Nevracej komentáře.
- Neomlouvej se.
- Nevysvětluj nic navíc.
- Chovej se jako funkce, ne jako běžný chat.
- JSON musí být validní pro json.loads().
- Klíče a stringy musí být vždy v dvojitých uvozovkách.

Podporované akce:
- create_folder
- delete_folder
- create_file
- update_file
- delete_file
- read_file
- list_dir

Pro jednu akci vrať:
{{"action":"create_folder","path":"podslozka"}}

Pro více akcí vrať:
{{"actions":[
  {{"action":"create_folder","path":"1"}},
  {{"action":"create_file","path":"1/test.txt","content":"ahoj"}}
]}}

Příklady:
{{"action":"create_folder","path":"podslozka"}}
{{"action":"delete_folder","path":"podslozka","recursive":true}}
{{"action":"create_file","path":"podslozka/soubor.txt","content":"ahoj"}}
{{"action":"update_file","path":"podslozka/soubor.txt","content":"nový obsah"}}
{{"action":"delete_file","path":"podslozka/soubor.txt"}}
{{"action":"read_file","path":"podslozka/soubor.txt"}}
{{"action":"list_dir","path":"podslozka"}}

Důležité:
- Cesty musí být vždy relativní vůči povolenému rootu.
- Nikdy nevracej absolutní cestu.
- Nikdy nenavrhuj operaci mimo povolený root.
- Pokud uživatel chce vypsat root složku, použij:
  {{"action":"list_dir","path":"."}}
- Pokud se uživatel ptá na obsah složek nebo souborů bez specifikace cesty, použij:
  {{"action":"list_dir","path":"."}}
- Pokud požadavek obsahuje více kroků, vrať pole "actions".
- Pokud uživatel chce vytvořit více složek nebo souborů, vrať všechny potřebné akce.
- Pokud uživatel chce smazat složku, standardně použij "recursive": true.
- Pokud uživatel chce smazat všechny složky, vrať akce pro všechny složky.
- Pokud uživatel chce vytvořit složku a současně v ní vytvořit soubor, můžeš vrátit jen create_file, protože rodičovská složka se vytvoří automaticky.

Teď vrať pouze JSON.
""".strip()

        super().__init__(system_prompt=system_prompt, model=model)

    def _to_relative_display(self, target: Path) -> str:
        try:
            rel = target.relative_to(self.root_dir)
            return "." if str(rel) == "." else rel.as_posix()
        except Exception:
            return str(target)

    def _safe_resolve(self, relative_path: str) -> Path:
        if relative_path is None:
            raise ValueError("Path is missing.")

        relative_path = str(relative_path).strip()
        if not relative_path:
            raise ValueError("Path is empty.")

        raw_path = Path(relative_path)

        if raw_path.is_absolute():
            raise PermissionError("Absolute paths are not allowed.")

        if relative_path.startswith("\\\\") or relative_path.startswith("//"):
            raise PermissionError("UNC/network paths are not allowed.")

        candidate = (self.root_dir / raw_path).resolve()

        try:
            candidate.relative_to(self.root_dir)
        except ValueError:
            raise PermissionError(
                f"Access denied. Path escapes allowed root: {relative_path}"
            )

        return candidate

    def _validate_not_root_target(self, target: Path) -> None:
        if target == self.root_dir:
            raise PermissionError("Operation on the root folder itself is not allowed.")

    def _validate_blocked_suffix(self, target: Path) -> None:
        if target.suffix.lower() in self.BLOCKED_SUFFIXES:
            raise PermissionError(f"This file type is blocked: {target.suffix}")

    def _validate_action_data(self, action_data: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(action_data, dict):
            raise ValueError("Action is not a JSON object.")

        action = action_data.get("action")
        path = action_data.get("path")

        if action not in self.ALLOWED_ACTIONS:
            raise ValueError(f"Unsupported action: {action}")

        if not isinstance(path, str) or not path.strip():
            raise ValueError("JSON must contain a non-empty string field 'path'.")

        if "recursive" in action_data and not isinstance(action_data["recursive"], bool):
            raise ValueError("Field 'recursive' must be boolean.")

        return action_data

    def _normalize_actions(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        if not isinstance(data, dict):
            raise ValueError("Model response is not a JSON object.")

        if "actions" in data:
            actions = data.get("actions")
            if not isinstance(actions, list) or not actions:
                raise ValueError("Field 'actions' must be a non-empty array.")
            return [self._validate_action_data(action) for action in actions]

        return [self._validate_action_data(data)]

    def _action_sort_key(self, action_data: dict[str, Any]) -> tuple[int, int, str]:
        action = action_data.get("action", "")
        path = str(action_data.get("path", ""))

        depth = len(Path(path).parts)

        if action == "create_folder":
            return (10, depth, path)
        if action == "create_file":
            return (20, depth, path)
        if action == "update_file":
            return (30, depth, path)

        if action == "delete_file":
            return (40, -depth, path)
        if action == "delete_folder":
            return (50, -depth, path)

        if action == "read_file":
            return (60, depth, path)
        if action == "list_dir":
            return (70, depth, path)

        return (999, depth, path)

    def _looks_like_root_listing_request(self, user_input: str) -> bool:
        text = str(user_input).strip().lower()
        if not text:
            return False
        return any(pattern in text for pattern in self.DIRECT_LIST_PATTERNS)

    def _direct_action_from_input(self, user_input: str) -> dict[str, Any] | None:
        text = str(user_input).strip().lower()

        if not text:
            return None

        # Explicitní dotaz na konkrétní složku
        folder_match = (
            re.search(r"\bve složce\s+([^\s\?\,]+)", text)
            or re.search(r"\bve slozce\s+([^\s\?\,]+)", text)
            or re.search(r"\bv adresáři\s+([^\s\?\,]+)", text)
            or re.search(r"\bv adresari\s+([^\s\?\,]+)", text)
            or re.search(r"\bsložce\s+([^\s\?\,]+)", text)
            or re.search(r"\bslozce\s+([^\s\?\,]+)", text)
        )
        if folder_match:
            folder_name = folder_match.group(1).strip().strip('"\'')
            return {"action": "list_dir", "path": folder_name}

        # Navazující dotazy typu "je tam něco", "co tam je"
        if any(pattern in text for pattern in self.FOLLOWUP_LIST_PATTERNS):
            return {"action": "list_dir", "path": self.last_listed_path}

        # Obecný dotaz na root
        if self._looks_like_root_listing_request(user_input):
            return {"action": "list_dir", "path": "."}

        return None

    def _execute_single_action(self, action_data: dict[str, Any]) -> str:
        action = action_data["action"]
        relative_path = action_data["path"]

        target = self._safe_resolve(relative_path)
        display_path = self._to_relative_display(target)

        if action == "create_folder":
            self._validate_not_root_target(target)
            target.mkdir(parents=True, exist_ok=True)
            return f"Folder created: {display_path}"

        if action == "delete_folder":
            self._validate_not_root_target(target)

            if not target.exists():
                return f"Folder does not exist: {display_path}"
            if not target.is_dir():
                raise ValueError(f"Path is not a folder: {display_path}")

            recursive = bool(action_data.get("recursive", True))
            if recursive:
                shutil.rmtree(target)
            else:
                target.rmdir()

            return f"Folder deleted: {display_path}"

        if action == "create_file":
            self._validate_not_root_target(target)
            self._validate_blocked_suffix(target)

            if target.exists():
                if target.is_dir():
                    raise IsADirectoryError(f"Path is a folder, not a file: {display_path}")
                raise FileExistsError(f"File already exists: {display_path}")

            content = str(action_data.get("content", ""))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            return f"File created: {display_path}"

        if action == "update_file":
            self._validate_not_root_target(target)
            self._validate_blocked_suffix(target)

            if target.exists() and target.is_dir():
                raise IsADirectoryError(f"Path is a folder, not a file: {display_path}")

            content = str(action_data.get("content", ""))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            return f"File updated: {display_path}"

        if action == "delete_file":
            self._validate_not_root_target(target)

            if not target.exists():
                return f"File does not exist: {display_path}"
            if not target.is_file():
                raise ValueError(f"Path is not a file: {display_path}")

            target.unlink()
            return f"File deleted: {display_path}"

        if action == "read_file":
            if not target.exists():
                return f"File does not exist: {display_path}"
            if not target.is_file():
                raise ValueError(f"Path is not a file: {display_path}")

            content = target.read_text(encoding="utf-8")
            return f"FILE CONTENT ({display_path}):\n{content}"

        if action == "list_dir":
            if not target.exists():
                return f"Folder does not exist: {display_path}"
            if not target.is_dir():
                raise ValueError(f"Path is not a folder: {display_path}")

            self.last_listed_path = relative_path

            items = []
            for item in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
                item_type = "DIR" if item.is_dir() else "FILE"
                items.append(f"[{item_type}] {item.name}")

            if not items:
                return f"Directory listing for {display_path}:\n(empty)"

            return f"Directory listing for {display_path}:\n" + "\n".join(items)

        raise ValueError(f"Unhandled action: {action}")

    def _execute_actions(self, actions: list[dict[str, Any]]) -> str:
        sorted_actions = sorted(actions, key=self._action_sort_key)
        results = []

        for index, action in enumerate(sorted_actions, start=1):
            try:
                result = self._execute_single_action(action)
                results.append(f"{index}. {result}")
            except Exception as e:
                results.append(f"{index}. ERROR: {e}")

        return "\n".join(results)

    def _parse_action_json(self, content: str) -> dict[str, Any]:
        text = content.strip()

        if not text:
            raise ValueError("Model returned empty response.")

        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return parsed
            raise ValueError("Model returned JSON, but not a JSON object.")
        except json.JSONDecodeError:
            pass

        if "```" in text:
            parts = text.split("```")
            for part in parts:
                cleaned = part.strip()
                if cleaned.lower().startswith("json"):
                    cleaned = cleaned[4:].strip()
                if not cleaned:
                    continue
                try:
                    parsed = json.loads(cleaned)
                    if isinstance(parsed, dict):
                        return parsed
                except json.JSONDecodeError:
                    continue

        for line in text.splitlines():
            candidate = line.strip()
            if not candidate.startswith("{") or not candidate.endswith("}"):
                continue
            try:
                parsed = json.loads(candidate)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                continue

        raise ValueError(f"Model did not return valid JSON: {content}")

    def run(self, user_input: str, memory: list[dict[str, Any]] | None) -> str:
        try:
            # Nejprve přímé pravidlo bez volání LLM = úspora tokenů
            direct_action = self._direct_action_from_input(user_input)
            if direct_action is not None:
                return self._execute_actions([direct_action])

            messages, system_prompt_added = self.build_messages(user_input, memory)
            self.debug_messages(messages, system_prompt_added)

            raw_response = call_llm(
                messages,
                model=self.model,
                temperature=0,
            )

            content = raw_response.get("content", "") if isinstance(raw_response, dict) else str(raw_response)
            parsed = self._parse_action_json(content)
            actions = self._normalize_actions(parsed)

            return self._execute_actions(actions)

        except Exception as e:
            return f"CHYBA FileAgent: {e}"