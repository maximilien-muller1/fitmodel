# Fitmodel 🔎 — find the model that fits

> **Moteur de recherche pour choisir un modèle d'IA open source adapté à un besoin professionnel.**
> Projet Data Engineering E4 DSIA (ESIEE Paris), 2026-2027. Projet fait à deux.

## Le problème

De plus en plus d'entreprises veulent utiliser un modèle d'IA générative **open source** plutôt qu'une API payante, pour la confidentialité des données et la maîtrise des coûts. Mais il existe des milliers de modèles sur Hugging Face, et les critères qui comptent en entreprise sont souvent noyés dans le texte libre des fiches de modèles (*model cards*) :

- **Licence** : usage commercial autorisé ?
- **Taille** : tourne-t-il sur notre infrastructure ?
- **Maintenance** : est-il encore mis à jour ?
- **Limites** : pour quels usages est-il déconseillé ?

Fitmodel collecte en continu les fiches des modèles d'IA générative, les nettoie, les rend cherchables et filtrables, et permet de trouver le modèle adapté à un besoin.

## Architecture

```mermaid
flowchart LR
    hf["Hugging Face<br/>listes paginées + fiches"]
    subgraph compose["docker compose up"]
        scrapy["Scrapy<br/>spider + pipelines"]
        mongo[("MongoDB<br/>raw + clean")]
        es[("Elasticsearch<br/>index models")]
        redis_seen[("Redis<br/>modèles déjà vus")]
        redis_cache[("Redis<br/>cache + rate limit")]
        api["API FastAPI"]
        front["Interface web"]
    end
    hf --> scrapy --> mongo --> es
    scrapy <--> redis_seen
    es <--> api
    api <--> redis_cache
    front <--> api
```

| Brique | Rôle dans le projet |
|---|---|
| **Scrapy** | Parcourt les listes de modèles par tâche (paginées), suit chaque fiche, gère les erreurs (404, 429, champs absents) |
| **MongoDB** | Stocke la fiche brute (`raw`) et la version nettoyée (`clean`), avec dédoublonnage par `model_id` |
| **Redis** | ① Modèles déjà vus et leur date de modification (collecte incrémentale) ② cache des recherches avec TTL + rate limiting |
| **Elasticsearch** | Index de recherche : mapping explicite, analyzer anglais, filtres, boost de popularité |
| **API FastAPI** | Routes `/search`, `/suggest`, `/similar`, `/recommend` (bonus) |
| **Interface** | Barre de recherche, résultats surlignés, filtres avec compteurs |

## Lancer le projet

Prérequis : Docker Desktop.

```bash
cp .env.example .env              # configuration locale (non versionnée)
docker compose up -d              # démarre tous les services
docker compose ps                 # vérifie que tout est "healthy"
```

| Service | URL |
|---|---|
| Elasticsearch | http://localhost:9200 |
| Kibana (optionnel, `docker compose --profile dev up -d`) | http://localhost:5601 |
| API (à venir, lot 6) | http://localhost:8000/docs |
| Interface (à venir, lot 8) | http://localhost:8501 |

## Structure du dépôt

```
.
├── docker-compose.yml     # tous les services
├── scraper/               # projet Scrapy (spiders, pipelines, nettoyage)
├── api/                   # API FastAPI
├── front/                 # interface web
├── scripts/               # scripts utilitaires (réindexation ES, test de faisabilité…)
├── docs/                  # décisions techniques, notes d'architecture
├── ROADMAP.md             # découpage en lots et avancement
└── CONTRIBUTING.md        # règles de travail en binôme
```

## Choix techniques

Les décisions importantes et leur justification sont tracées dans [`docs/decisions.md`](docs/decisions.md).

## Avancement

Voir [`ROADMAP.md`](ROADMAP.md) et le tableau GitHub Projects du dépôt.

## Équipe

Projet réalisé en binôme dans le cadre de l'unité Data Engineering (E4 DSIA, ESIEE Paris).
