# Image de l'interface : Python 3.12 (comme .python-version) + les versions exactes de uv.lock
FROM python:3.12-slim

# uv, le gestionnaire de paquets du projet, copié depuis son image officielle (même version que l'API)
COPY --from=ghcr.io/astral-sh/uv:0.12.19 /uv /bin/uv

WORKDIR /app

# 1) D'abord les fichiers de dépendances seuls : Docker réutilise cette étape tant qu'ils ne changent pas
COPY pyproject.toml uv.lock ./
# --frozen : exactement les versions de uv.lock ; --no-dev : sans pytest (inutile en production)
RUN uv sync --frozen --no-dev

# 2) Puis le code de l'interface (voir .dockerignore pour ce qui n'est pas copié)
COPY . .

# L'environnement Python créé par uv (.venv) passe en premier dans le PATH : `streamlit` est trouvé directement
ENV PATH="/app/.venv/bin:$PATH"

# Port sur lequel Streamlit écoute dans le conteneur
EXPOSE 8501

# --server.address 0.0.0.0 : accepter les connexions venant de l'extérieur du conteneur
CMD ["streamlit", "run", "app.py", "--server.address", "0.0.0.0", "--server.port", "8501"]
