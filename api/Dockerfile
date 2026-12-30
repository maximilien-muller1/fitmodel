# Image de l'API : Python 3.12 (comme .python-version) + les versions exactes de uv.lock
FROM python:3.12-slim

# uv, le gestionnaire de paquets du projet, copié depuis son image officielle (même version que le scraper)
COPY --from=ghcr.io/astral-sh/uv:0.12.19 /uv /bin/uv

WORKDIR /app

# 1) D'abord les fichiers de dépendances seuls : Docker réutilise cette étape tant qu'ils ne changent pas
COPY pyproject.toml uv.lock ./
# --frozen : exactement les versions de uv.lock ; --no-dev : sans pytest ni httpx2 (inutiles en production)
RUN uv sync --frozen --no-dev

# 2) Puis le code de l'API (voir .dockerignore pour ce qui n'est pas copié)
COPY . .

# L'environnement Python créé par uv (.venv) passe en premier dans le PATH : `uvicorn` est trouvé directement
ENV PATH="/app/.venv/bin:$PATH"

# Port sur lequel l'API écoute dans le conteneur
EXPOSE 8000

# Serveur web de l'API. --host 0.0.0.0 : accepter les connexions venant de l'extérieur du conteneur
CMD ["uvicorn", "fitmodel_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
