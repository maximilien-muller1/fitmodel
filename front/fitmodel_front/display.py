"""Mise en forme des données de l'API : nombres, dates, libellés et HTML des résultats (sans Streamlit)."""

import re
from datetime import datetime
from html import escape

# Libellés français des tâches ; une tâche absente de la liste garde son nom d'origine
TASK_LABELS = {
    "text-generation": "Génération de texte",
    "summarization": "Résumé",
    "feature-extraction": "Embeddings",
    "text-classification": "Classification de texte",
    "question-answering": "Questions-réponses",
}

# Espace insécable : "1 020 740" n'est jamais coupé en fin de ligne
NBSP = "\u00a0"


def value_label(facet, value):
    """Texte affiché pour une valeur de filtre (« summarization » -> « Résumé »)."""
    if facet == "task":
        return TASK_LABELS.get(value, value)
    if facet == "license" and value == "unknown":
        return "licence inconnue"
    return value


def number(value):
    """1020740 -> « 1 020 740 »."""
    return f"{value:,}".replace(",", NBSP)


def model_size(params_billions):
    """0.4 -> « 400 M de paramètres » ; 7.2 -> « 7,2 Md de paramètres »."""
    if params_billions < 1:
        return f"{params_billions * 1000:.0f}{NBSP}M de paramètres"
    return f"{params_billions:g}{NBSP}Md de paramètres".replace(".", ",")


def date(iso_date):
    """« 2024-02-13T18:02:05Z » -> « 13/02/2024 »."""
    return datetime.fromisoformat(iso_date).strftime("%d/%m/%Y")


def highlighted(text):
    """Extrait surligné par Elasticsearch -> HTML sans danger.

    Les fiches viennent d'Internet : leur texte peut contenir du HTML, voire un script. On neutralise donc TOUT
    le texte (escape), puis on rétablit seulement les balises <mark>, celles que l'API pose autour des mots trouvés.
    """
    return escape(text).replace("&lt;mark&gt;", "<mark>").replace("&lt;/mark&gt;", "</mark>")


def model_link(model, label_html):
    """Lien vers la fiche Hugging Face (toute autre adresse est ignorée : on affiche le nom sans lien)."""
    url = model.get("url") or ""
    if not re.match(r"https://huggingface\.co/", url):
        return label_html
    return f'<a href="{escape(url)}" target="_blank" rel="noopener">{label_html}</a>'


def result_html(model):
    """Un résultat de recherche : organisation / nom surligné, caractéristiques, extraits de la description."""
    highlight = model.get("highlight") or {}
    name = highlighted(highlight.get("name") or model.get("name") or model["model_id"])
    author = f"{escape(model['author'])} / " if model.get("author") else ""
    # Seules les informations connues sont affichées (les absentes : voir missing_fields du nettoyage, D16)
    facts = []
    if model.get("task"):
        facts.append(value_label("task", model["task"]))
    if model.get("license"):
        facts.append(value_label("license", model["license"]))
    if model.get("params_billions") is not None:
        facts.append(model_size(model["params_billions"]))
    if model.get("downloads") is not None:
        facts.append(f"{number(model['downloads'])} téléchargements par mois")
    if model.get("last_modified"):
        facts.append(f"mis à jour le {date(model['last_modified'])}")
    excerpts = " … ".join(highlighted(excerpt) for excerpt in highlight.get("description") or [])
    return (
        f'<div style="font-size:1.15rem">{model_link(model, f"{author}<strong>{name}</strong>")}</div>'
        f'<div style="opacity:.75">{" · ".join(escape(fact) for fact in facts)}</div>'
        f'<div style="margin-top:.4rem">{excerpts}</div>'
    )


def similar_html(models):
    """Liste des modèles similaires, du plus ressemblant au moins ressemblant."""
    items = []
    for model in models:
        task = f" · {escape(value_label('task', model['task']))}" if model.get("task") else ""
        items.append(f"<li>{model_link(model, escape(model['model_id']))}{task}</li>")
    return f"<ul>{''.join(items)}</ul>"
