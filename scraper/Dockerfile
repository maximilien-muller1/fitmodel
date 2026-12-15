# Image du scraper : Python 3.12 (comme .python-version) + les versions exactes de uv.lock
FROM python:3.12-slim

# uv, le gestionnaire de paquets du projet, copié depuis son image officielle
COPY --from=ghcr.io/astral-sh/uv:0.12.19 /uv /bin/uv

# Dossier de travail dans le conteneur
WORKDIR /app

# 1) D'abord les fichiers de dépendances seuls : tant qu'ils ne changent pas, Docker réutilise
#    cette étape depuis son cache et ne réinstalle pas tout à chaque modification du code
COPY pyproject.toml uv.lock ./
# --frozen : exactement les versions de uv.lock ; --no-dev : sans pytest (inutile pour collecter)
RUN uv sync --frozen --no-dev

# 2) Puis le code du scraper (voir .dockerignore pour ce qui n'est pas copié)
COPY . .

# L'environnement Python créé par uv (.venv) passe en premier dans le PATH : `scrapy` est trouvé directement
ENV PATH="/app/.venv/bin:$PATH"

# Commande lancée au démarrage du conteneur : une collecte complète, puis le conteneur s'arrête
CMD ["scrapy", "crawl", "models"]
