"""Nettoyage : transforme un document `raw` (valeurs telles qu'affichées) en document `clean` (valeurs typées).

Fonctions pures, sans accès à la base : chacune se teste avec une simple valeur (tests/test_cleaning.py).
Le lancement sur toute la collection est dans clean.py.
"""

import re
from datetime import UTC, datetime

import lxml.html

# Champs facultatifs de `clean` : s'ils manquent sur la fiche, ils sont absents du document et listés
# dans `missing_fields` (marquage) plutôt que remplacés par une valeur inventée (0 téléchargement, etc.)
OPTIONAL_FIELDS = ("downloads", "likes", "params_billions", "last_modified", "description")

# Licence non déclarée sur la fiche : une valeur explicite, filtrable dans l'interface (« licence inconnue »)
UNKNOWN_LICENSE = "unknown"

# Variantes d'écriture d'une même licence -> identifiant unique (celui de Hugging Face, en minuscules).
# Les clés sont déjà passées par la normalisation de base (minuscules, espaces remplacés par des tirets).
LICENSE_ALIASES = {
    "apache-2": "apache-2.0",
    "apache2": "apache-2.0",
    "apache-2.0-license": "apache-2.0",
    "apache-license-2.0": "apache-2.0",
    "mit-license": "mit",
    "cc-by-4": "cc-by-4.0",
    "cc-by-sa-4": "cc-by-sa-4.0",
    "cc-by-nc-4": "cc-by-nc-4.0",
    "gpl-3": "gpl-3.0",
    "gplv3": "gpl-3.0",
    "bsd-3": "bsd-3-clause",
    "none": UNKNOWN_LICENSE,
    "unknown": UNKNOWN_LICENSE,
}

# Suffixes affichés par Hugging Face pour abréger les nombres : « 1.65k », « 2.3M »
COUNT_SUFFIXES = {"": 1, "k": 1_000, "m": 1_000_000, "b": 1_000_000_000}
# Taille d'un modèle : « 0.4B params », « 137M params » -> en milliards de paramètres
PARAMS_UNITS = {"k": 1e-6, "m": 1e-3, "b": 1, "t": 1_000}

COUNT_RE = re.compile(r"^\s*([\d.,]+)\s*([kmb]?)\s*$", re.IGNORECASE)
PARAMS_RE = re.compile(r"([\d.]+)\s*([kmbt])\s*params", re.IGNORECASE)

# Balises retirées de la model card : blocs de code (exemples d'utilisation), styles, scripts, images vectorielles
REMOVED_TAGS = ("pre", "script", "style", "svg", "button")
# Balises de bloc, séparées par un espace dans le texte extrait
BLOCK_TAGS = ("p", "div", "li", "br", "h1", "h2", "h3", "h4", "h5", "h6", "td", "th", "tr", "blockquote")
# Restes de Markdown non rendu qu'on trouve parfois dans le texte : ```, ### titre, **gras**, [lien](url)
MARKDOWN_PATTERNS = [
    (re.compile(r"```.*?```", re.DOTALL), " "),  # bloc de code complet
    (re.compile(r"\[([^\]]*)\]\([^)]*\)"), r"\1"),  # [texte](url) -> texte
    (re.compile(r"(^|\s)#{1,6}\s+"), r"\1"),  # marqueurs de titre
    (re.compile(r"[*_]{2,}|`+"), ""),  # gras, italique double, code en ligne
]


def parse_count(text: str | None) -> int | None:
    """« 1,020,740 » -> 1020740 ; « 1.65k » -> 1650 ; « 2.3M » -> 2300000. None si illisible ou absent."""
    if not text:
        return None
    match = COUNT_RE.match(text)
    if not match:
        return None
    number, suffix = match.groups()
    # Les virgules sont des séparateurs de milliers (format anglais de Hugging Face)
    number = number.replace(",", "")
    try:
        return round(float(number) * COUNT_SUFFIXES[suffix.lower()])
    except ValueError:  # ex : « 1.2.3 »
        return None


def parse_params(text: str | None) -> float | None:
    """Taille du modèle en milliards de paramètres : « 0.4B params » -> 0.4 ; « 137M params » -> 0.137."""
    if not text:
        return None
    match = PARAMS_RE.search(text)
    if not match:
        return None
    number, unit = match.groups()
    try:
        # Arrondi pour éviter les artefacts de calcul (0.137000000001)
        return round(float(number) * PARAMS_UNITS[unit.lower()], 6)
    except ValueError:
        return None


def parse_date(text: str | None) -> datetime | None:
    """Date ISO (avec ou sans fuseau) -> date en UTC. Sans fuseau, on la considère déjà en UTC."""
    if not text:
        return None
    try:
        # fromisoformat accepte « 2024-02-13T18:02:05 », « …Z » et « …+02:00 » depuis Python 3.11
        date = datetime.fromisoformat(text.strip())
    except ValueError:
        return None
    if date.tzinfo is None:
        return date.replace(tzinfo=UTC)
    return date.astimezone(UTC)


def normalize_license(values: list[str] | None) -> str:
    """Première licence déclarée, écrite de façon unique (« Apache 2.0 » -> « apache-2.0 »). Sinon « unknown »."""
    for value in values or []:
        key = re.sub(r"\s+", "-", value.strip().lower())
        if key:
            return LICENSE_ALIASES.get(key, key)
    return UNKNOWN_LICENSE


def clean_list(values: list[str] | None, lower: bool = False) -> list[str]:
    """Liste sans espaces autour, sans valeur vide ni doublon, dans l'ordre d'origine."""
    cleaned = (v.strip().lower() if lower else v.strip() for v in values or [])
    return list(dict.fromkeys(v for v in cleaned if v))


def strip_markdown(text: str) -> str:
    """Retire les restes de Markdown et normalise les espaces."""
    for pattern, replacement in MARKDOWN_PATTERNS:
        text = pattern.sub(replacement, text)
    return " ".join(text.split())


def clean_description(card_html: str | None, card_text: str | None = None) -> str | None:
    """Texte de la model card sans blocs de code ni Markdown. None si la fiche n'a pas de texte.

    On part du HTML (on sait où sont les blocs de code : balises <pre>) ; à défaut, du texte brut.
    """
    text = ""
    if card_html and card_html.strip():
        tree = lxml.html.fragment_fromstring(card_html, create_parent="div")
        for element in tree.xpath(" | ".join(f"//{tag}" for tag in REMOVED_TAGS)):
            element.drop_tree()  # retire la balise et son contenu, en gardant le texte qui la suit
        # Un espace après chaque bloc (paragraphe, titre, cellule…), pour ne pas coller la fin d'un paragraphe
        # au début du suivant ; rien après les balises en ligne (<strong>, <a>…), qui sont au milieu d'une phrase
        for element in tree.iter(*BLOCK_TAGS):
            element.tail = " " + (element.tail or "")
        text = tree.text_content()
    elif card_text:
        text = card_text
    text = strip_markdown(text)
    return text or None


def split_model_id(model_id: str) -> tuple[str | None, str]:
    """« facebook/bart-large-cnn » -> (« facebook », « bart-large-cnn ») ; « gpt2 » -> (None, « gpt2 »)."""
    author, _, name = model_id.rpartition("/")
    return (author or None), name


def is_model(raw: dict) -> bool:
    """False pour un dépôt sans aucun paramètre (« 0 params ») : ce n'est pas un modèle.

    Exemple : `unslothai/repeat`, un dépôt de statistiques d'Unsloth, sans description mais très téléchargé, donc
    bien placé dans les listes de Hugging Face. Une taille absente, elle, est normale (30 % des fiches).
    """
    return (raw.get("model_size") or "").strip().lower() != "0 params"


def clean_document(raw: dict) -> dict:
    """Un document `raw` -> un document `clean` conforme au schéma de storage.py.

    Les champs facultatifs illisibles ou absents ne sont pas écrits : ils sont listés dans `missing_fields`.
    """
    model_id = raw["model_id"].strip()
    author, name = split_model_id(model_id)
    tags = raw.get("tags") or {}

    doc = {
        "model_id": model_id,
        "name": name,
        # Tâche déclarée par la fiche elle-même ; à défaut, celle de la liste où le modèle a été trouvé
        "task": (tags.get("pipeline_tag") or [raw["task"]])[0],
        "license": normalize_license(tags.get("license")),
        # Codes de langue en minuscules (« EN » et « en » sont la même langue)
        "languages": clean_list(tags.get("language"), lower=True),
        "libraries": clean_list(tags.get("library"), lower=True),
        # Les datasets gardent leur casse : c'est un identifiant Hugging Face (« LiquidAI/ifstruct-v1.0 »)
        "datasets": clean_list(tags.get("dataset")),
        "url": raw["url"],
        "cleaned_at": datetime.now(UTC),
    }
    if author:
        doc["author"] = author

    optional = {
        "downloads": parse_count(raw.get("downloads")),
        "likes": parse_count(raw.get("likes")),
        "params_billions": parse_params(raw.get("model_size")),
        "last_modified": parse_date(raw.get("last_modified")),
        "description": clean_description(raw.get("card_html"), raw.get("card_text")),
    }
    doc.update({field: value for field, value in optional.items() if value is not None})
    missing = [field for field in OPTIONAL_FIELDS if optional[field] is None]
    # La licence est toujours présente (« unknown ») mais on marque aussi qu'elle n'était pas déclarée
    if doc["license"] == UNKNOWN_LICENSE:
        missing.append("license")
    doc["missing_fields"] = missing
    return doc
