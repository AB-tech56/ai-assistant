import re


FILE_KEYWORDS = [
    "soubor",
    "soubory",
    "fil",
    "fily",
    "file",
    "files",
    "složka",
    "složky",
    "slozka",
    "slozky",
    "folder",
    "folders",
    "adresář",
    "adresáře",
    "adresar",
    "adresare",
    "txt",
    ".txt",
    "json",
    ".json",
    "csv",
    ".csv",
    "md",
    ".md",
    "log",
    ".log",
    "xml",
    ".xml",
]

FILE_VERBS = [
    "vytvoř",
    "vytvor",
    "založ",
    "zaloz",
    "udělej",
    "udelej",
    "smaž",
    "smaz",
    "vymaž",
    "vymaz",
    "odstraň",
    "odstran",
    "přečti",
    "precti",
    "vypiš",
    "vypis",
    "ukaž",
    "ukaz",
    "seznam",
    "rename",
    "move",
    "přesuň",
    "presun",
]

FILE_QUERY_PATTERNS = [
    "jaké složky",
    "jaké soubory",
    "jaké fily",
    "jake slozky",
    "jake soubory",
    "jake fily",
    "jaké složky teď vidíš",
    "jaké soubory teď vidíš",
    "jake slozky ted vidis",
    "jake soubory ted vidis",
    "co je ve složce",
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

TASK_KEYWORDS = [
    "plán",
    "plan",
    "naplánuj",
    "naplanuj",
    "todo",
    "checklist",
    "kroky",
    "postup",
    "co mám udělat",
    "co mam udelat",
    "jak postupovat",
    "rozděl úkol",
    "rozdel ukol",
]


def looks_like_file_request(user_input: str) -> bool:
    text = user_input.strip().lower()

    if not text:
        return False

    # 1) Přímé dotazy na obsah složek/souborů
    if any(pattern in text for pattern in FILE_QUERY_PATTERNS):
        return True

    # 2) Přímé file keywordy
    if any(keyword in text for keyword in FILE_KEYWORDS):
        return True

    # 3) Sloveso + file/slžka kontext
    if any(verb in text for verb in FILE_VERBS):
        if any(word in text for word in [
            "slož",
            "sloz",
            "soubor",
            "fil",
            "adres",
            "txt",
            "json",
            "csv",
            "file",
            "folder",
        ]):
            return True

    # 4) Cesta typu folder/file.txt nebo test projekt/test.txt
    if re.search(r'[\w\-\s]+/[\w\-. ]+', text):
        return True

    # 5) Název souboru s příponou
    if re.search(r'\b[\w\-. ]+\.(txt|json|csv|md|log|xml)\b', text):
        return True

    return False


def looks_like_task_request(user_input: str) -> bool:
    text = user_input.strip().lower()

    if not text:
        return False

    return any(keyword in text for keyword in TASK_KEYWORDS)


def decide_route(user_input: str) -> str:
    # priorita: FILE > TASK > CHAT
    if looks_like_file_request(user_input):
        return "FILE"

    if looks_like_task_request(user_input):
        return "TASK"

    return "CHAT"


# zpětná kompatibilita pro starší importy:
def decide(user_input: str) -> str:
    return decide_route(user_input)