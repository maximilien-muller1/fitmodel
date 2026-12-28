# Image de la réindexation : Python 3.12 + les dépendances déclarées en haut de reindex.py
FROM python:3.12-slim

# uv, le gestionnaire de paquets du projet, copié depuis son image officielle (même version que les autres services)
COPY --from=ghcr.io/astral-sh/uv:0.12.19 /uv /bin/uv

WORKDIR /app

COPY reindex.py ./
# Installe les dépendances du script pendant la construction de l'image, pas à chaque lancement
RUN uv sync --script reindex.py

# --offline : tout est déjà dans l'image, aucun téléchargement au démarrage
CMD ["uv", "run", "--offline", "--script", "reindex.py"]
