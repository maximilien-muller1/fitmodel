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
docker compose up -d              # construit les images et démarre tout, sans autre étape
docker compose ps -a              # état de chaque service
docker compose logs -f scraper    # suivre la première collecte
```

L'interface est sur http://localhost:8501. Au premier lancement, la collecte d'environ 300 modèles dure environ 15 minutes, et `docker compose up -d` ne rend la main qu'à la fin de la chaîne : **le laisser tourner**, car l'interrompre empêche le nettoyage et l'indexation de démarrer. En attendant, l'interface indique que l'index n'existe pas encore. Pour un essai rapide (30 modèles, 1 à 2 minutes), voir `SCRAPER_TASKS` et `SCRAPER_MAX_PAGES_PER_TASK` dans [`.env.example`](.env.example), à copier en `.env` pour changer un réglage.

Trois étapes s'enchaînent, chacune démarre quand la précédente a réussi, puis s'arrête :

| Étape | Rôle |
|---|---|
| `scraper` | Hugging Face → MongoDB `raw` |
| `cleaner` | MongoDB `raw` → MongoDB `clean` |
| `indexer` | MongoDB `clean` → Elasticsearch, puis vide le cache des recherches |

**Mettre les données à jour** : relancer `docker compose up -d`. Les trois étapes repartent, et seules les fiches nouvelles ou modifiées sont téléchargées. Un état `Exited (0)` est donc normal pour ces trois services. `docker compose down` arrête tout en gardant les données ; `docker compose down -v` les efface aussi.

| Service | URL |
|---|---|
| Elasticsearch | http://localhost:9200 |
| Kibana (optionnel, `docker compose --profile dev up -d`) | http://localhost:5601 |
| API (documentation interactive) | http://localhost:8000/docs |
| **Interface** | http://localhost:8501 |

## Collecte des données

Le service `scraper` démarre avec `docker compose up`. Pour chaque tâche de `SCRAPER_TASKS`, il parcourt la liste des modèles triés par téléchargements (`SCRAPER_MAX_PAGES_PER_TASK` pages de 30 modèles), visite chaque fiche et écrit le résultat dans la collection Mongo `raw`. Un modèle = un document, mis à jour à chaque passage (upsert sur `model_id`) : relancer la collecte ne crée pas de doublon.

```bash
docker compose logs -f scraper    # suivre la collecte en direct
docker compose up scraper         # relancer une collecte
docker exec fitmodel-mongo mongosh fitmodel --quiet --eval 'db.raw.countDocuments()'   # nombre de modèles en base
```

Sans Docker, depuis le dossier `scraper/` : `uv run scrapy crawl models` (Mongo doit tourner) et `uv run pytest` pour les tests.

Un document de `raw` :

| Champ | Exemple | D'où vient la valeur |
|---|---|---|
| `model_id` | `facebook/bart-large-cnn` | URL de la fiche (clé de dédoublonnage) |
| `task` | `summarization` | tâche de la liste parcourue |
| `last_modified` | `2024-02-13T18:02:05` | carte de la liste, attribut `datetime` de `<time>` |
| `downloads` | `1,020,740` | fiche, « Downloads last month » (texte brut) |
| `likes` | `1.65k` | fiche, bouton des likes (texte brut) |
| `model_size` | `0.4B params` | fiche, « Model size » (absent pour certains formats) |
| `tags` | `{license: ["mit"], language: ["en"], library: […], dataset: […], pipeline_tag: […]}` | étiquettes de la fiche |
| `card_text`, `card_html` | texte et HTML de la model card | bloc `.model-card-content` de la fiche |
| `list_card_texts` | textes visibles de la carte | page de liste (brut) |
| `url`, `http_status`, `scraped_at` | | informations sur la collecte |

En fin de collecte, Scrapy affiche ses statistiques, dont nos compteurs `fitmodel/…` : erreurs HTTP par code et champs absents par champ (voir D9 dans [`docs/decisions.md`](docs/decisions.md)).

### Collecte incrémentale et robustesse

Redis retient la date de mise à jour de chaque modèle collecté (hash `fitmodel:last_modified`). À la relance, les pages de liste sont relues, mais une fiche dont la date n'a pas changé n'est pas retéléchargée : 30 fiches en 75 s au premier passage, 0 fiche en 3 s au second.

```bash
docker compose up scraper                                            # relance : seules les fiches nouvelles ou modifiées
docker exec fitmodel-redis redis-cli HLEN fitmodel:last_modified      # nombre de modèles retenus par Redis
SCRAPER_INCREMENTAL=false docker compose up scraper                  # tout retélécharger (après l'ajout d'un champ)
```

- **Sans Redis**, la collecte continue en entier, avec un avertissement, et sans doublon grâce à l'upsert.
- **Aucune fiche vide** n'est enregistrée : une fiche sans texte, sans téléchargements et sans likes est écartée et comptée (`fitmodel/dropped/…`).
- **Changement du site** : en fin de collecte, un ERROR « Le site a probablement changé de structure » signale une première page de liste sans carte, une fiche vide écartée, ou un champ absent de plus de la moitié des fiches (sur au moins 20).

Choix et limites : D22 à D24 dans [`docs/decisions.md`](docs/decisions.md).

## Stockage (MongoDB)

Base `fitmodel`, deux collections décrites dans [`scraper/fitmodel_scraper/storage.py`](scraper/fitmodel_scraper/storage.py) (schémas et index commentés) :

| Collection | Contenu | Schéma (validateur MongoDB) |
|---|---|---|
| `raw` | la fiche telle que scrapée (texte brut : « 1.65k », « 0.4B params ») | **souple** : `model_id`, `url`, `task`, `scraped_at` obligatoires, tout autre champ accepté |
| `clean` | la fiche nettoyée, copiée ensuite dans Elasticsearch | **strict** : types imposés, aucun champ inconnu (aligné sur le mapping de l'index) |

Les collections, leurs schémas et leurs index sont créés au démarrage du scraper (et du nettoyage), ou à la main :

```bash
cd scraper && uv run python -m fitmodel_scraper.storage    # crée ou met à jour les collections, sans toucher aux documents
docker exec fitmodel-mongo mongosh fitmodel --quiet --eval 'db.getCollectionInfos({name: "clean"})[0].options.validator'   # voir le schéma
docker exec fitmodel-mongo mongosh fitmodel --quiet --eval 'db.clean.insertOne({model_id: "x"})'   # refusé : "Document failed validation"
```

Un document de `clean` :

| Champ | Type | Obligatoire | Exemple |
|---|---|---|---|
| `model_id`, `name` | texte | oui | `facebook/bart-large-cnn`, `bart-large-cnn` |
| `author` | texte | non (modèles sans organisation) | `facebook` |
| `task` | texte | oui | `summarization` |
| `license` | texte unifié, `unknown` si non déclarée | oui | `mit` |
| `languages`, `libraries`, `datasets` | listes de textes (vides si rien de déclaré) | oui | `["en"]` |
| `downloads`, `likes` | entiers ≥ 0 | non | `1020740`, `1650` |
| `params_billions` | décimal ≥ 0 | non | `0.4` |
| `last_modified` | date (type date de MongoDB) | non | `2024-02-13T18:02:05Z` |
| `description` | texte de la fiche, sans Markdown ni code | non | |
| `url` | texte | oui | `https://huggingface.co/facebook/bart-large-cnn` |
| `cleaned_at`, `missing_fields` | date, liste de textes | non | suivi du nettoyage (non indexés dans Elasticsearch) |

**Index** : un seul par collection, unique sur `model_id` (pas de doublon, et c'est lui que chaque upsert utilise). Aucun autre : les recherches et les filtres passent par Elasticsearch, et MongoDB n'est lu qu'en entier (nettoyage, réindexation). Justification : D15.

Tests du stockage sur une vraie base (ignorés si MongoDB ne tourne pas) : `docker compose up -d mongo`, puis `cd scraper && uv run pytest`.

## Nettoyage (`raw` → `clean`)

Le service `cleaner` démarre tout seul quand la collecte est terminée (`docker compose up`). Il relit toute la collection `raw` et réécrit chaque modèle dans `clean` (remplacement + upsert sur `model_id`) : on peut corriger une règle et relancer sans re-scraper, sans doublon. Les règles sont dans [`scraper/fitmodel_scraper/cleaning.py`](scraper/fitmodel_scraper/cleaning.py) (fonctions pures, testées une par une).

```bash
docker compose up cleaner                     # relancer le nettoyage seul
docker compose logs cleaner                   # bilan : fiches nettoyées, échecs, champs absents
cd scraper && uv run python -m fitmodel_scraper.clean    # sans Docker (Mongo doit tourner)
```

| Champ `raw` | Champ `clean` | Règle |
|---|---|---|
| `downloads` « 1,020,740 », `likes` « 1.65k » | entiers `1020740`, `1650` | séparateurs retirés, suffixes k / M / B convertis |
| `model_size` « 0.4B params », « 137M params » | `params_billions` `0.4`, `0.137` | converti en milliards de paramètres |
| `last_modified` « 2024-02-13T18:02:05 » | date `2024-02-13T18:02:05Z` | date MongoDB, en UTC |
| `tags.license` « Apache 2.0 », « MIT », rien | `license` `apache-2.0`, `mit`, `unknown` | minuscules, tirets, variantes regroupées |
| `tags.language`, `tags.library`, `tags.dataset` | `languages`, `libraries`, `datasets` | sans doublon ni valeur vide (langues et librairies en minuscules) |
| `card_html` | `description` | texte sans blocs de code (`<pre>`) ni restes de Markdown |
| `model_id` | `author`, `name` | découpé sur le `/` |

**Champs manquants** : un champ facultatif absent ou illisible n'est **pas inventé** (pas de « 0 téléchargement ») : il est absent du document et listé dans `missing_fields`, comme une licence non déclarée (`license: "unknown"`). Le bilan du nettoyage affiche le nombre de fiches par champ manquant. Justifications : D16 à D18.

## Structure du dépôt

```
.
├── docker-compose.yml     # tous les services
├── scraper/               # projet Scrapy (spiders, pipelines, nettoyage)
├── api/                   # API FastAPI
├── front/                 # interface web
├── scripts/               # réindexation Elasticsearch (service indexer), test de faisabilité…
├── docs/                  # décisions techniques, notes d'architecture
├── ROADMAP.md             # découpage en lots et avancement
└── CONTRIBUTING.md        # règles de travail en binôme
```

## Indexation (Elasticsearch)

L'index `models` est une copie cherchable de la collection Mongo `clean`. Son mapping (le type de chaque champ, commenté) est dans [`scripts/reindex.py`](scripts/reindex.py) ; les choix sont justifiés dans `docs/decisions.md` (D12, D13).

```bash
docker compose up --no-deps indexer        # supprime l'index et le reconstruit depuis clean, sans re-scraper
uv run scripts/reindex.py                  # la même chose sans Docker
curl -s localhost:9200/models/_count       # nombre de documents indexés
curl -s "localhost:9200/models/_search?q=description:summarizing&pretty"    # recherche plein texte
curl -s -XPOST localhost:9200/models/_analyze -H 'Content-Type: application/json' -d '{"field": "description", "text": "Summarizing engineers"}'    # ce que l'analyzer fait des mots
```

Pour essayer avant que `clean` soit rempli par le nettoyage (lot 3), on peut y charger les 5 documents d'exemple de [`scripts/exemples_clean.json`](scripts/exemples_clean.json) :

```bash
docker exec -i fitmodel-mongo mongoimport --db fitmodel --collection clean --jsonArray --mode upsert --upsertFields model_id < scripts/exemples_clean.json
```

Le format d'un document `clean` est décrit dans la section [Stockage (MongoDB)](#stockage-mongodb) : MongoDB refuse tout document qui ne le respecte pas.

## API de recherche (FastAPI)

Le service `api` démarre avec `docker compose up` et cherche dans l'index Elasticsearch `models` (rempli par le service `indexer`). Code : [`api/fitmodel_api/`](api/fitmodel_api/) (`search.py` construit la requête Elasticsearch, `main.py` définit les routes). La documentation interactive, générée par FastAPI, permet d'essayer chaque route : http://localhost:8000/docs.

| Route | Rôle |
|---|---|
| `GET /search` | recherche plein texte + filtres + tri + pagination, avec compteurs par filtre et surlignage |
| `GET /suggest?q=bart lar` | autocomplétion : les modèles dont le nom commence par le texte tapé, les plus téléchargés d'abord (lot 9) |
| `GET /similar/{model_id}` | les modèles qui ressemblent à un modèle donné (`more_like_this`, lot 9) |
| `GET /health` | état de l'API et nombre de documents dans l'index (503 si l'index est absent ou si Elasticsearch ne répond pas) |

Paramètres de `/search` (tous facultatifs) :

| Paramètre | Exemple | Effet |
|---|---|---|
| `q` | `summarize news` | texte cherché dans le nom (poids ×3) et la description (analyzer anglais) |
| `task`, `license`, `language`, `library`, `author` | `license=mit&license=apache-2.0` | filtres exacts ; plusieurs valeurs d'un filtre = OU, filtres différents = ET |
| `max_params` | `8` | taille maximum en milliards de paramètres (les tailles inconnues sont exclues) |
| `updated_after` | `2025-01-01` | modèles mis à jour depuis cette date |
| `sort` | `relevance` (défaut), `downloads`, `likes`, `last_modified` | ordre des résultats |
| `page`, `size` | `page=2&size=20` | pagination (50 résultats par page au maximum) |

```bash
curl -s "localhost:8000/search?q=summarizing"                                        # recherche plein texte
curl -s "localhost:8000/search?task=text-generation&license=apache-2.0&max_params=8&sort=downloads"   # filtres + tri
curl -s localhost:8000/health
```

La réponse contient `total`, les `results` de la page (avec `highlight` : nom et extraits de la description, mots trouvés entourés de `<mark>`) et `facets` : pour chaque filtre, les valeurs et leur nombre de modèles. Le compteur d'un filtre ignore ses propres valeurs choisies (facettes « disjonctives », D20) : avec `license=mit`, le compteur des licences continue d'afficher `apache-2.0 (35)` pour pouvoir l'ajouter.

Tests (dans `api/`) : `uv run pytest` (44 tests sans Elasticsearch, dont 10 sur le cache et la limite de requêtes avec un faux Redis en mémoire ; 15 sur un vrai Elasticsearch, ignorés s'il ne tourne pas : `docker compose up -d elasticsearch`).

### Pertinence et fonctions avancées (Elasticsearch)

- **Fautes de frappe** : « sumarization » trouve « summarization ». Aucune faute permise sous 5 lettres (« bart » ne doit pas trouver « bert »), 1 de 5 à 7 lettres, 2 au-delà (D28).
- **Popularité** : à pertinence proche, le modèle le plus téléchargé passe devant ; sans texte cherché, les plus téléchargés arrivent en premier. Le bonus est volontairement doux (×1,3 pour 1 000 téléchargements, ×1,6 pour 1 million), réglé en comparant plusieurs poids sur les 300 modèles (D29).
- **Autocomplétion** : `/suggest` s'appuie sur le sous-champ `name.suggest` (`search_as_you_type`), qui indexe les débuts de mots du nom (D27).
- **Modèles similaires** : `/similar` cherche les fiches qui partagent le plus de mots caractéristiques avec celle du modèle de départ (D30).

```bash
curl -s "localhost:8000/search?q=sumarization&size=3"          # faute de frappe rattrapée
curl -s "localhost:8000/suggest?q=bart%20lar"                  # bart-large-cnn, bart-large-xsum…
curl -s "localhost:8000/similar/Qwen/Qwen3-8B"                 # Qwen3-4B, Qwen3-14B…
```

### Cache et limite de requêtes (Redis)

L'API garde chaque réponse de `/search` dans Redis pendant 10 minutes : la même recherche est ensuite servie sans interroger Elasticsearch (essai sur 300 modèles : 15,9 ms, puis 2,3 ms). L'en-tête `X-Cache` dit d'où vient la réponse : `MISS` pour Elasticsearch, `HIT` pour le cache. La clé ignore l'ordre des valeurs d'un filtre et les majuscules du texte. `uv run scripts/reindex.py` vide ce cache, qui décrit l'ancien index.

Au-delà de 60 recherches par minute depuis la même adresse IP, l'API répond `429 Too Many Requests`, avec l'en-tête `Retry-After`.

```bash
curl -s -o /dev/null -D - "localhost:8000/search?q=summarizing" | grep -i x-cache   # MISS, puis HIT la 2e fois
docker exec fitmodel-redis redis-cli --scan --pattern 'fitmodel:search:*'          # recherches en cache
docker compose stop redis                                                          # l'API répond toujours, sans cache
```

Si Redis ne répond pas, la recherche continue sans cache et sans limite (D25, D26). Réglages : `SEARCH_CACHE_TTL_SECONDS` et `RATE_LIMIT_PER_MINUTE` dans `.env`.

## Interface web (Streamlit)

Le service `front` démarre avec `docker compose up` : http://localhost:8501. Code : [`front/`](front/) (`app.py` est la page, `fitmodel_front/client.py` appelle l'API, `fitmodel_front/display.py` met les résultats en forme).

- **Recherche** dans le nom et la description, mots trouvés surlignés, petites fautes de frappe tolérées. Les fiches sont en anglais : chercher avec des mots anglais.
- **Filtres** par tâche, licence, langue, librairie et organisation, avec le nombre de modèles de chaque valeur ; plus la taille maximum et la date de mise à jour.
- **Tri** par pertinence, téléchargements, likes ou date de mise à jour, et 10 résultats par page.
- **Modèles similaires** sous chaque résultat.

L'interface ne parle qu'à l'API, jamais directement à Elasticsearch, MongoDB ou Redis. Si l'API est arrêtée, si l'index n'existe pas encore ou si la limite de requêtes est atteinte, un message l'explique. Choix et limites : D31 et D32 dans [`docs/decisions.md`](docs/decisions.md).

```bash
docker compose up -d --build front         # reconstruire l'interface après une modification
cd front && uv run streamlit run app.py    # sans Docker (l'API doit tourner sur localhost:8000)
cd front && uv run pytest                  # tests, avec une fausse API
```

## Choix techniques

Les décisions importantes et leur justification sont tracées dans [`docs/decisions.md`](docs/decisions.md).

## Avancement

Voir [`ROADMAP.md`](ROADMAP.md) et le tableau GitHub Projects du dépôt.

## Équipe

Projet réalisé en binôme dans le cadre de l'unité Data Engineering (E4 DSIA, ESIEE Paris).
