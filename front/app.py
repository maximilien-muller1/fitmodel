"""Interface web de Fitmodel (lot 8) : barre de recherche, filtres avec compteurs, résultats surlignés.

Lancement : `uv run streamlit run app.py` (dossier front/), ou le service `front` de Docker Compose.

Streamlit relance ce fichier du début à la fin à chaque action du visiteur (texte validé, filtre coché, clic).
Ce qui doit survivre d'une exécution à l'autre (filtres choisis, numéro de page) est gardé dans st.session_state,
propre à chaque visiteur.
"""

from datetime import date, timedelta
from math import ceil

import streamlit as st

from fitmodel_front import client, display

PAGE_SIZE = 10
# L'API ne pagine que les 10 000 premiers résultats (limite d'Elasticsearch, MAX_RESULT_WINDOW)
MAX_PAGES = 10_000 // PAGE_SIZE

# Filtres à compteurs : nom dans l'API -> titre affiché
FACETS = {
    "task": "Tâche",
    "license": "Licence",
    "language": "Langue",
    "library": "Librairie",
    "author": "Organisation",
}
# Titre affiché -> valeur envoyée à l'API
SORTS = {
    "Pertinence": "relevance",
    "Téléchargements": "downloads",
    "Likes": "likes",
    "Mise à jour": "last_modified",
}
# Titre affiché -> taille maximum, en milliards de paramètres
SIZES = {"Toutes": None, "1 Md": 1, "3 Md": 3, "8 Md": 8, "15 Md": 15, "35 Md": 35, "70 Md": 70}
# Titre affiché -> ancienneté maximum de la dernière mise à jour, en jours
AGES = {"Toutes": None, "Moins de 6 mois": 182, "Moins de 1 an": 365, "Moins de 2 ans": 730}


# --- Appels à l'API, gardés une minute en mémoire ---
# Streamlit relance tout le script à chaque clic, même sans rapport avec la recherche : sans ce cache, ouvrir les
# modèles similaires compterait comme une nouvelle recherche dans la limite de 60 par minute de l'API (D32).
# Une erreur (ApiProblem) n'est jamais gardée : la relance suivante réessaie.


@st.cache_data(ttl=60, max_entries=500, show_spinner="Recherche…")
def cached_search(params):
    return client.search(params)


@st.cache_data(ttl=60, max_entries=500, show_spinner="Recherche…")
def cached_similar(model_id):
    return client.similar(model_id)


# --- Réactions aux actions du visiteur (Streamlit les appelle avant de relancer le script) ---


def back_to_first_page():
    st.session_state.page = 1


def change_page(step):
    st.session_state.page += step


def widget_key(facet):
    # Le numéro de version change quand on efface les filtres : Streamlit crée alors des filtres neufs, donc vides
    return f"{facet}-{st.session_state.version}"


def save_facet(facet):
    st.session_state.selected[facet] = st.session_state[widget_key(facet)]
    back_to_first_page()


def clear_filters():
    st.session_state.selected = {facet: [] for facet in FACETS}
    st.session_state.version += 1
    st.session_state.max_size = "Toutes"
    st.session_state.max_age = "Toutes"
    back_to_first_page()


def toggle_similar(model_id):
    # Un seul résultat déplié à la fois ; un deuxième clic le replie
    st.session_state.similar_to = None if st.session_state.similar_to == model_id else model_id


# --- Morceaux de la page ---


def show_facets(facets):
    """Un filtre à choix multiples par facette, avec le nombre de modèles de chaque valeur."""
    for facet, title in FACETS.items():
        counts = {item["value"]: item["count"] for item in facets.get(facet, [])}
        selected = st.session_state.selected[facet]
        # Une valeur choisie reste proposée même si elle n'a plus aucun résultat : sinon on ne pourrait plus la retirer
        options = list(counts) + [value for value in selected if value not in counts]
        st.sidebar.multiselect(
            title,
            options,
            default=selected,
            key=widget_key(facet),
            format_func=lambda value, facet=facet, counts=counts: (
                f"{display.value_label(facet, value)} ({counts.get(value, 0)})"
            ),
            placeholder="Toutes",
            on_change=save_facet,
            args=(facet,),
        )


def show_result(model):
    with st.container(border=True):
        # st.html nettoie aussi le HTML qu'il reçoit : deuxième protection après display.highlighted
        st.html(display.result_html(model))
        model_id = model["model_id"]
        is_open = st.session_state.similar_to == model_id
        st.button(
            "Masquer les modèles similaires" if is_open else "Modèles similaires",
            key=f"similar-{model_id}",
            on_click=toggle_similar,
            args=(model_id,),
        )
        if is_open:
            try:
                models = cached_similar(model_id)
            except client.ApiProblem as problem:
                st.warning(str(problem))
            else:
                st.html(display.similar_html(models)) if models else st.caption("Aucun modèle assez ressemblant.")


def show_pagination(total):
    pages = min(ceil(total / PAGE_SIZE), MAX_PAGES)
    if pages <= 1:
        return
    page = st.session_state.page
    previous, current, following = st.columns([1, 2, 1])
    previous.button("← Précédente", on_click=change_page, args=(-1,), disabled=page <= 1, width="stretch")
    current.markdown(f"Page {page} sur {pages}", text_alignment="center")
    following.button("Suivante →", on_click=change_page, args=(1,), disabled=page >= pages, width="stretch")


# --- La page ---

st.set_page_config(page_title="Fitmodel", page_icon="🔎", layout="wide")
# Mots trouvés : un jaune plus doux que celui du navigateur, lisible en thème clair comme en thème sombre
st.html("<style>mark { background: #ffe08a; color: #1f1f1f; border-radius: 3px; padding: 0 2px; }</style>")

# Première visite : valeurs de départ
st.session_state.setdefault("page", 1)
st.session_state.setdefault("version", 0)
st.session_state.setdefault("similar_to", None)
st.session_state.setdefault("selected", {facet: [] for facet in FACETS})

st.title("Fitmodel")
st.caption("Trouver le modèle d'IA open source adapté à un besoin professionnel")

search_column, sort_column = st.columns([3, 1])
# 200 caractères au maximum : la limite de l'API pour q
query = search_column.text_input(
    "Rechercher un modèle",
    placeholder="summarize news articles",
    help="Les fiches sont en anglais : chercher avec des mots anglais. Les petites fautes de frappe sont tolérées.",
    max_chars=200,
    key="query",
    on_change=back_to_first_page,
)
sort = sort_column.selectbox("Trier par", SORTS, key="sort", on_change=back_to_first_page)

st.sidebar.header("Filtres")
max_size = st.sidebar.selectbox(
    "Taille maximum",
    SIZES,
    key="max_size",
    on_change=back_to_first_page,
    help="En milliards de paramètres. Un modèle dont la taille est inconnue n'est pas affiché quand ce filtre sert.",
)
max_age = st.sidebar.selectbox("Dernière mise à jour", AGES, key="max_age", on_change=back_to_first_page)

params = {
    "q": query.strip() or None,
    "sort": SORTS[sort],
    "max_params": SIZES[max_size],
    "updated_after": (date.today() - timedelta(days=AGES[max_age])).isoformat() if AGES[max_age] else None,
    "page": st.session_state.page,
    "size": PAGE_SIZE,
    **st.session_state.selected,
}

try:
    found = cached_search(params)
except client.ApiProblem as problem:
    st.error(str(problem))
    st.button("Réessayer")  # un clic relance le script, donc la recherche
    st.stop()

show_facets(found["facets"])
st.sidebar.button("Effacer les filtres", on_click=clear_filters, width="stretch")

total = found["total"]
if total == 0:
    st.info("Aucun modèle ne correspond. Essayer d'autres mots, ou retirer un filtre.")
else:
    st.markdown(f"**{display.number(total)} modèle{'s' if total > 1 else ''}**")
for result in found["results"]:
    show_result(result)
show_pagination(total)
