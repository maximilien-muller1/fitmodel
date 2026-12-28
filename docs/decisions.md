# Journal des décisions techniques

Chaque décision importante est notée ici avec sa justification. C'est notre base pour répondre aux questions du jury (« pourquoi ce choix ? »).

Format : **contexte → décision → justification → alternatives écartées**.

---

## D1 – Source de données : Hugging Face (fiches de modèles)

- **Contexte** : il faut une source paginée, avec au moins 100 documents contenant du texte libre, non bloquée et sans connexion.
- **Décision** : scraper les pages de liste de modèles (par tâche, triées par téléchargements) et les fiches de modèles de Hugging Face.
- **Justification** : test de faisabilité réalisé (`scripts/test_faisabilite.py`) : robots.txt autorise les pages, status 200, contenu présent dans le HTML, pagination fonctionnelle (`?p=`), fiches en texte libre.
- **Remarque** : Hugging Face propose une API officielle ; le scraping a été confirmé comme acceptable par l'enseignant, l'objectif étant de construire un pipeline de collecte.
- **Plan B** : publications IA (arXiv, actes de NeurIPS), également testées.

## D2 – Périmètre : IA générative en contexte professionnel

- **Décision** : tâches `text-generation`, `summarization`, `feature-extraction`, `text-classification`, `question-answering` ; modèles les plus téléchargés.
- **Justification** : volume maîtrisable, pertinence métier.

## D3 – Stockage brut + nettoyé dans MongoDB

- **Décision** : collection `raw` (données telles que scrapées) et collection `clean` (données normalisées).
- **Justification** : on peut corriger le nettoyage et le rejouer sans re-scraper ; Mongo accepte des documents de structure variable (fiches hétérogènes).

## D4 – Clé de dédoublonnage : `model_id` (organisation/nom)

- **Justification** : identifiant unique et stable sur Hugging Face ; une relance met à jour le document au lieu d'en créer un nouveau.

## D5 – Analyzer anglais dans Elasticsearch

- **Justification** : les fiches sont très majoritairement rédigées en anglais ; l'analyzer `english` gère les pluriels et les mots vides (« models » → « model »).

## D6 – Repérer les valeurs par leur libellé affiché plutôt que par les classes CSS (lot 1)

- **Contexte** : le HTML de Hugging Face est généré (classes de mise en forme comme `px-1.5 text-gray-400`) et change sans prévenir. Constaté le 15/12/2026 : la licence et les datasets, qui étaient des liens `/models?license=…`, ne le sont plus → le spider renvoyait des listes vides.
- **Décision** : chaque valeur est repérée par le texte visible à côté d'elle, avec XPath : « License: », « Downloads last month », « Model size », bouton « See users who liked this repository ». On ne garde des classes CSS que lorsqu'elles ont un nom métier stable (`overview-card-wrapper`, `model-card-content`).
- **Justification** : un libellé affiché à l'utilisateur change beaucoup plus rarement qu'une classe de mise en forme, et le sélecteur se lit comme une phrase (« le texte juste après "License:" »).
- **Alternative écartée** : lire les données JSON cachées dans la page (attribut `data-props`) : plus complet, mais c'est un format interne non documenté de Hugging Face, et le but du projet est de pratiquer l'extraction HTML.

## D7 – La date de mise à jour est lue sur la page de liste (lot 1)

- **Décision** : `last_modified` vient de la carte du modèle dans la liste (`<time datetime="2024-02-13T18:02:05">`) et est transmis à la fiche via `cb_kwargs`.
- **Justification** : la date est déjà au format ISO dans l'attribut `datetime` (pas de « Feb 13, 2024 » à convertir), et elle est connue **avant** de télécharger la fiche : c'est ce qui permettra de ne pas re-télécharger une fiche inchangée (lot 4).

## D8 – `raw` garde les valeurs telles qu'affichées (lot 1)

- **Décision** : `downloads` (« 1,020,740 »), `likes` (« 1.65k »), `model_size` (« 0.4B params ») sont stockés en texte dans `raw`. La conversion en nombres se fait au nettoyage (lot 3, collection `clean`).
- **Justification** : si la conversion a un bug, on la corrige et on la rejoue sur `raw` sans re-scraper (voir D3).

## D9 – Erreurs et champs absents : compter et journaliser, sans arrêter la collecte (lot 1)

- **Décision** : un errback (`on_error`) sur toutes les requêtes compte chaque erreur HTTP par code (`fitmodel/http_error/404`) ; un compteur par champ absent (`fitmodel/missing_field/likes`). Ces compteurs apparaissent dans les statistiques affichées par Scrapy en fin de collecte. Les 429 et 5xx sont d'abord réessayés (`RETRY_TIMES = 3`), et `DOWNLOAD_DELAY` + AutoThrottle limitent la cadence.
- **Justification** : une erreur isolée ne doit pas arrêter la collecte, mais elle ne doit pas passer inaperçue. Certains manques sont normaux (modèle sans licence déclarée) ; un compteur qui explose d'un coup signale un changement du site (alerte automatique prévue au lot 4).
- **Remarque** : Hugging Face répond **401** (et non 404) pour un modèle inexistant, pour ne pas révéler l'existence des dépôts privés.

## D10 – Versions figées : Scrapy 2.11.2, w3lib 2.3.1, Twisted 25.5.0 (lot 1)

- **Contexte** : avec les dernières versions de w3lib et de Twisted, Scrapy 2.11.2 plantait au démarrage (fonctions internes supprimées).
- **Décision** : les mêmes versions que le dépôt du cours, fixées dans `scraper/pyproject.toml` ; `uv.lock` fige toutes les autres librairies, et le Dockerfile installe exactement ces versions (`uv sync --frozen`).
- **Alternative écartée** : passer à une version récente de Scrapy : possible, mais on s'éloignerait du cours.

## D11 – Le scraper dans Docker Compose : une collecte complète au démarrage (lot 1)

- **Décision** : le service `scraper` démarre quand Mongo est prêt (`depends_on: condition: service_healthy`), fait une collecte complète puis s'arrête (`restart: "no"`). Par défaut, 2 pages par tâche, soit environ 300 modèles.
- **Justification** : `docker compose up` remplit la base sans étape manuelle. Tant que la collecte n'est pas incrémentale (lot 4), chaque lancement re-télécharge tout : on limite donc le volume. Le scraper n'est pas lancé dans la CI (il interrogerait Hugging Face à chaque PR) : la CI vérifie seulement que son image se construit, et les tests du spider tournent sur des pages enregistrées.

## D12 – Mapping explicite de l'index `models` (lot 5)

- **Décision** : chaque champ a un type choisi, et `dynamic: strict` refuse tout champ non déclaré au lieu de laisser Elasticsearch deviner. Le mapping complet, commenté champ par champ, est dans `scripts/reindex.py`.

| Champ | Type | Pourquoi |
|---|---|---|
| `model_id`, `author` | `keyword` | valeur exacte : identifiant, filtre par organisation |
| `name` | `text` + sous-champ `name.keyword` | trouver « bart » dans « bart-large-cnn », trier sur le nom exact |
| `task`, `license`, `languages`, `libraries`, `datasets` | `keyword` | filtres et compteurs exacts (en `text`, « apache-2.0 » deviendrait « apach » et « 2.0 ») |
| `downloads` | `long` | trier et booster par popularité (lot 9) ; `long` car un compteur ne fait que grandir |
| `likes` | `integer` | même usage ; un plafond de 2,1 milliards suffit |
| `params_billions` | `float` | filtre « moins de 8 milliards de paramètres » |
| `last_modified` | `date` | filtre « mis à jour en 2026 », tri par fraîcheur |
| `description` | `text`, analyzer `english` | recherche plein texte (D5) : « summarizing » et « summarization » deviennent `summar` |
| `url` | `keyword`, `index: false` | seulement affiché, jamais cherché : pas d'index inutile |

- **Réglages** : 1 shard (quelques milliers de documents tiennent dans un seul), 0 réplique (un seul nœud en local ; avec une réplique, le cluster resterait « yellow »).
- **Vérifié** : un champ inconnu est refusé (`strict_dynamic_mapping_exception`), tout comme « 1.65k » dans `downloads` (`document_parsing_exception`).

## D13 – Réindexation complète depuis Mongo `clean`, sans re-scraper (lot 5)

- **Décision** : `scripts/reindex.py` supprime l'index, le recrée avec le mapping et y recopie tous les documents de `clean` par paquets (API bulk). `_id` = `model_id`, donc relancer le script ne crée pas de doublon. Les documents refusés sont listés et le script se termine en erreur (code 1).
- **Justification** : Mongo est la référence ; Elasticsearch n'en est qu'une copie cherchable, qu'on peut jeter et reconstruire (par exemple après un changement de mapping).
- **Limite connue** : pendant la reconstruction (quelques secondes), la recherche ne renvoie rien. Amélioration possible : construire le nouvel index à côté (`models_v2`), puis faire pointer d'un coup l'alias `models` vers lui, sans coupure.
- **Dépendances** : déclarées en tête du script (format standard des scripts Python, lu par `uv run`) : pas de projet à installer pour un seul fichier.

## D14 – Un schéma MongoDB par collection : souple pour `raw`, strict pour `clean` (lot 2)

- **Contexte** : MongoDB accepte par défaut n'importe quel document. Une erreur de nettoyage (« 1.65k » laissé en texte, date en texte, champ mal nommé) ne serait découverte qu'à la réindexation, voire jamais.
- **Décision** : un validateur `$jsonSchema` sur chaque collection (`validationLevel: strict`, `validationAction: error`), défini dans `scraper/fitmodel_scraper/storage.py` et appliqué à chaque démarrage (`create_collection`, ou `collMod` si la collection existe déjà).
  - `raw` : seuls `model_id`, `url`, `task` et `scraped_at` sont obligatoires ; tout autre champ est accepté, en texte brut (D8). Un document sans `model_id` est refusé.
  - `clean` : chaque champ a un type (entiers ≥ 0 pour `downloads` et `likes`, vraie date pour `last_modified`, listes de textes…) et `additionalProperties: false` refuse tout champ inconnu, comme `dynamic: strict` dans Elasticsearch (D12).
- **Justification** : on garde la souplesse de MongoDB là où elle sert (la donnée brute, dont la forme dépend du site) et on impose un contrat là où les autres briques en dépendent (`clean` est lu par la réindexation et, à travers Elasticsearch, par l'API). L'erreur apparaît au moment de l'écriture, avec le document fautif.
- **`last_modified` en date MongoDB plutôt qu'en texte ISO** : tri et filtres par période corrects quel que soit le format, et le client Elasticsearch la convertit tout seul. Les exemples de `scripts/exemples_clean.json` utilisent le format étendu `{"$date": "…"}` que lit `mongoimport`.
- **Champs de suivi** : `cleaned_at` et `missing_fields` (champs absents de la fiche, marqués au nettoyage) restent dans Mongo : `reindex.py` n'envoie que les champs du mapping.
- **Alternative écartée** : un ODM (MongoEngine, Beanie) qui valide en Python : le contrôle ne s'appliquerait qu'à notre code, alors que le validateur protège aussi `mongoimport` et `mongosh`.

## D15 – Un seul index par collection : unique sur `model_id` (lot 2)

- **Décision** : `raw` et `clean` ont chacune un index unique sur `model_id` (en plus de `_id`), et aucun autre.
- **Justification** : chaque index doit servir une requête réelle. Ici, MongoDB ne fait que trois choses : retrouver un modèle par `model_id` (chaque upsert, d'où l'index, qui interdit aussi les doublons : D4), lire `raw` en entier (nettoyage) et lire `clean` en entier (réindexation). Les recherches et filtres de l'application (tâche, licence, taille, popularité) passent par Elasticsearch. Un index sur `task` ou `downloads` dans Mongo ne serait utilisé par aucune requête et ralentirait chaque écriture.
- **À revoir si** une requête MongoDB filtrée apparaît (par exemple « fiches scrapées depuis hier » pour un nettoyage incrémental : index sur `scraped_at`).

## D16 – Champs manquants : marqués, jamais inventés (lot 3)

- **Décision** : un champ facultatif (`downloads`, `likes`, `params_billions`, `last_modified`, `description`) absent ou illisible n'est pas écrit dans `clean` ; son nom est ajouté à `missing_fields`. La licence est toujours présente, avec la valeur `unknown` si la fiche n'en déclare pas (et `license` dans `missing_fields`).
- **Justification** : une valeur par défaut fausserait les résultats : un modèle à « 0 téléchargement » serait classé dernier par popularité, une taille à 0 passerait tous les filtres « moins de 8 milliards ». Un champ absent est simplement ignoré par Elasticsearch dans les tris et les filtres. Pour la licence, « inconnue » est au contraire une information utile à une entreprise : c'est une valeur filtrable.
- **Suivi** : le nettoyage affiche le nombre de fiches par champ manquant ; un nombre qui explose signale un changement du site (comme les compteurs du spider, D9).

## D17 – Description tirée du HTML de la fiche, sans blocs de code (lot 3)

- **Décision** : `description` est construite à partir de `card_html` : les balises `<pre>` (blocs de code d'exemple), `<script>`, `<style>`, `<svg>` et `<button>` sont retirées, puis le texte est extrait avec un espace entre les blocs. Les restes de Markdown non rendu (```` ``` ````, `##`, `**`, `[texte](lien)`) sont retirés par expressions régulières. À défaut de HTML, on part de `card_text`.
- **Justification** : dans le HTML, un bloc de code est repérable sans ambiguïté (`<pre>`) ; dans le texte brut, il est mélangé au reste. Le code d'exemple (`from transformers import pipeline`…) est presque identique d'une fiche à l'autre : indexé, il ferait remonter n'importe quel modèle sur des mots comme « import » ou « pipeline ».

## D18 – Le nettoyage, un service Docker séparé et rejouable (lot 3)

- **Décision** : `python -m fitmodel_scraper.clean` relit tout `raw` et remplace chaque document de `clean` (upsert sur `model_id`, écriture par paquets de 500 avec `bulk_write(ordered=False)`). Dans Docker Compose, le service `cleaner` (même image que le scraper) démarre quand le scraper a terminé sans erreur (`service_completed_successfully`).
- **Justification** : séparer collecte et nettoyage permet de corriger une règle et de la rejouer sur toutes les fiches en quelques secondes, sans re-télécharger Hugging Face (D3). Le remplacement complet (plutôt que `$set`) fait disparaître de `clean` un champ devenu absent. Un document refusé par le schéma de `clean` (D14) n'empêche pas d'écrire les autres, mais il est affiché et le script sort en erreur (code 1).
- **Alternative écartée** : nettoyer dans un pipeline Scrapy, au moment de la collecte : plus simple, mais toute correction du nettoyage obligerait à re-scraper.
- **Dépôts écartés** : un dépôt à « 0 params » n'est pas un modèle et n'entre pas dans `clean` (relecture de Max : 5 dépôts de statistiques `unslothai/*`, jusqu'à 984 000 téléchargements, sinon en tête des tris par popularité). Il reste dans `raw`. Une taille absente n'écarte jamais un modèle : c'est le cas de 30 % des fiches.

## D19 – L'API cherche dans Elasticsearch seulement (lot 6)

- **Décision** : `/search` n'interroge qu'Elasticsearch ; MongoDB n'est pas lu par l'API. La requête est construite par des fonctions pures (`api/fitmodel_api/search.py`), testées sans Elasticsearch ; `main.py` ne fait que valider les paramètres, appeler Elasticsearch et gérer les erreurs.
- **Justification** : Elasticsearch fait tout ce dont la recherche a besoin en une requête (score de pertinence, filtres, compteurs, surlignage) ; Mongo reste la référence d'où l'index est reconstruit (D13). Séparer construction de la requête et appel réseau rend chaque règle testable en une ligne.
- **Validation par FastAPI** : types et bornes déclarés dans la signature de la route (`size` ≤ 50, `page` ≥ 1, `sort` parmi 4 valeurs, `updated_after` une date…) : un paramètre invalide est refusé (422) avant d'interroger Elasticsearch, et la documentation `/docs` est générée à partir de ces mêmes déclarations. Pagination limitée aux 10 000 premiers résultats (`index.max_result_window` d'Elasticsearch).
- **Erreurs** : index absent ou Elasticsearch injoignable → 503 avec un message qui dit quoi faire ; toute autre erreur d'Elasticsearch → 502, au lieu d'une erreur 500 sans explication.

## D20 – Compteurs à facettes « disjonctives » avec `post_filter` (lot 6)

- **Contexte** : si les filtres s'appliquaient aussi aux compteurs, choisir `license=mit` ferait disparaître toutes les autres licences du compteur : impossible d'ajouter `apache-2.0` au filtre sans d'abord retirer `mit`.
- **Décision** : le texte et les filtres de plage vont dans `query` (ils s'appliquent à tout) ; les filtres à facettes (tâche, licence, langue, librairie, organisation) vont dans `post_filter` (appliqué aux résultats après le calcul des agrégations). Chaque compteur est une agrégation `filter` qui applique les filtres de toutes les **autres** facettes, puis `terms` sur son champ.
- **Résultat** : avec `license=mit&task=summarization`, le compteur des licences compte les modèles de résumé (toutes licences), celui des tâches compte les modèles sous licence mit (toutes tâches). C'est le comportement des sites de e-commerce (filtres de marque, de taille…).
- **Plusieurs valeurs d'un filtre = OU** (`terms`), **filtres différents = ET** (`bool.filter`) : « mit ou apache-2.0, et de résumé ».

## D21 – Pertinence : nom ×3, tri par champ avec les valeurs absentes à la fin (lot 6)

- **Décision** : `multi_match` de type `best_fields` sur `name^3` et `description` ; tris possibles par pertinence (défaut), téléchargements, likes ou date de mise à jour, avec `missing: _last`.
- **Justification** : un mot présent dans le nom du modèle (« bart », « summarization ») est un signal bien plus fort qu'une mention dans une longue fiche. Les modèles dont un champ est absent (D16) restent visibles, mais après les autres. Le boost de popularité dans le score (`function_score`), l'autocomplétion et la tolérance aux fautes de frappe viennent au lot 9.
- **Filtre de taille** : `max_params` exclut les modèles de taille inconnue, car on ne peut pas garantir qu'ils tiennent sur l'infrastructure demandée.

## D22 – Collecte incrémentale : Redis retient la date de mise à jour de chaque modèle (lot 4)

- **Décision** : un hash Redis `fitmodel:last_modified` associe chaque `model_id` à la date lue sur sa carte de la page de liste. Sur chaque page de liste, une seule requête `HMGET` donne les dates connues des 30 modèles ; une fiche dont la date n'a pas changé n'est pas retéléchargée (compteur `fitmodel/skipped_unchanged`). La date n'est enregistrée qu'après l'écriture réussie dans Mongo : `RedisSeenPipeline` est placé après `MongoRawPipeline`.
- **Justification** : la date est sur la page de liste (D7), donc connue avant d'ouvrir la fiche ; une relance ne coûte que les pages de liste (mesuré : 30 fiches en 75 s, puis 0 fiche en 3 s). Un hash plutôt qu'un simple ensemble d'URLs déjà vues : on repère aussi les fiches **modifiées**, pas seulement les nouvelles.
- **Si Redis tombe** : un avertissement, et la collecte continue en entier ; l'upsert sur `model_id` évite les doublons. Redis n'est qu'une mémoire de travail, Mongo reste la référence.
- **Limites** : les pages de liste sont toujours relues ; les téléchargements et likes d'un modèle inchangé ne sont pas rafraîchis (amélioration : une collecte complète périodique avec `SCRAPER_INCREMENTAL=false`) ; si Redis perd ses données, la collecte suivante est complète (amélioration : reconstruire la mémoire depuis `raw`).

## D23 – Aucun document vide en base (lot 4)

- **Décision** : `ValidationPipeline`, avant l'écriture, écarte une fiche sans `model_id`, ou sans aucun des champs presque toujours présents sur une fiche (texte, téléchargements, likes). Elle est comptée (`fitmodel/dropped/…`), et comme elle n'atteint pas Redis, elle sera retentée à la collecte suivante.
- **Justification** : une page vide est une page qui n'est pas une fiche, ou un site qui a changé ; l'insérer polluerait `raw`, puis `clean` et l'index. Une fiche à qui il ne manque que le texte reste gardée (13 modèles sur 300 n'en ont pas).

## D24 – Alerte de changement du site en fin de collecte (lot 4)

- **Décision** : à la fermeture du spider (`closed`), un ERROR « Le site a probablement changé de structure » et le compteur `fitmodel/alert` quand une première page de liste ne contient aucune carte, quand au moins une fiche vide a été écartée, ou quand, sur au moins 20 fiches, plus de 50 % n'ont pas un champ.
- **Justification des seuils** : manques normaux mesurés sur 300 fiches (taille 30 %, licence 21 %, texte 4 %, autres 0 %), alors qu'un sélecteur cassé donne 100 %. Au moins 20 fiches : une collecte incrémentale peut n'en relire que 2, et 1 manque sur 2 ne veut rien dire.
- **Testé** : classe CSS des cartes renommée → alerte ; libellé « Downloads last month » renommé → « 25/25 fiches sans downloads ».
- **Limite** : le scraper se termine quand même avec succès (code de sortie 0), donc le nettoyage démarre ensuite. Amélioration : un code de sortie 1 en cas d'alerte, pour arrêter la chaîne (lot 10).

## D25 – Cache des recherches dans Redis pendant 10 minutes (lot 7)

- **Décision** : chaque réponse de `/search` est gardée dans Redis (`SET` avec `EX`) sous la clé `fitmodel:search:<empreinte SHA-256 des paramètres normalisés>`. L'en-tête `X-Cache` (`HIT` ou `MISS`) rend le cache visible. `reindex.py` efface ces clés (parcourues avec `SCAN`, qui ne bloque pas Redis) après avoir reconstruit l'index.
- **Pourquoi 10 minutes** : l'index ne change qu'à une réindexation, qui vide le cache. Le TTL borne donc seulement la mémoire, et le cas où la réindexation n'a pas pu joindre Redis. 10 minutes couvrent les recherches répétées d'une démo ou de quelqu'un qui pagine, sans garder longtemps des réponses peu demandées.
- **Normalisation de la clé** : le texte est mis en minuscules (l'analyzer le fait aussi, donc « BART » et « bart » donnent les mêmes résultats) et les valeurs d'un filtre sont triées. Les filtres gardent leur casse : ce sont des `keyword`, « MIT » n'est pas « mit ».
- **Si Redis tombe** : la recherche continue sans cache, Elasticsearch répond seul, et l'erreur est journalisée. Testé : Redis arrêté, l'API répond toujours 200.
- **Mesure** : sur l'index des 300 modèles, 15,9 ms sans cache et 2,3 ms avec.

## D26 – Au plus 60 recherches par minute et par adresse IP (lot 7)

- **Décision** : une fenêtre fixe d'une minute, avec un compteur Redis par adresse et par minute (`INCR`, puis `EXPIRE` 60 s, envoyés ensemble dans un pipeline). Au-delà de `RATE_LIMIT_PER_MINUTE` (60), erreur 429 avec l'en-tête `Retry-After` (secondes avant la minute suivante).
- **Justification** : protéger Elasticsearch d'un script qui enchaînerait les requêtes. 60 par minute laisse une personne chercher et paginer sans jamais être bloquée. La fenêtre fixe est la méthode la plus simple : un seul compteur par minute.
- **Si Redis tombe** : pas de limite ; on préfère servir les recherches plutôt que tout refuser.
- **Limites connues** : jusqu'à 2 × 60 requêtes passent à cheval sur deux minutes (une fenêtre glissante corrigerait cela) ; derrière un proxy, ou depuis la machine qui fait tourner Docker, toutes les requêtes arrivent de la même adresse (il faudrait lire l'en-tête `X-Forwarded-For`).

## D27 – Autocomplétion avec un sous-champ `search_as_you_type` (lot 9)

- **Décision** : `name.suggest`, de type `search_as_you_type`. Elasticsearch y indexe les débuts de mots du nom et des groupes de 2 ou 3 mots. `/suggest` l'interroge avec `multi_match` de type `bool_prefix` : chaque mot tapé doit se retrouver dans le nom, le dernier pouvant n'être qu'un début de mot (« bart lar » → `bart-large-cnn`). Les plus téléchargés passent devant (même bonus que D29).
- **Alternative écartée** : le *completion suggester*, très rapide mais qui ne reconnaît que le début du nom entier : « large » ne trouverait pas `bart-large-cnn`.
- **Ni cache ni limite de requêtes** sur `/suggest` : l'interface enverra une requête par lettre tapée, et ces requêtes sont légères (pas d'agrégation). C'est à l'interface d'attendre une courte pause dans la frappe avant d'appeler l'API.

## D28 – Tolérance aux fautes de frappe : `fuzziness` « AUTO:5,8 » (lot 9)

- **Décision** : `fuzziness: AUTO:5,8` et `prefix_length: 1` dans la recherche plein texte. Aucune faute permise sous 5 lettres, 1 de 5 à 7 lettres, 2 au-delà ; la première lettre doit être juste.
- **Justification** : mesuré sur 300 modèles, « sumarization » passait de 0 à 47 résultats. Avec le réglage par défaut (`AUTO`, une faute dès 3 lettres), « bart » trouvait aussi `toxic-bert` : dans ce domaine, les noms courts (bart, bert, gpt2, t5) doivent être exacts. Une faute sur la première lettre est rare, et l'interdire rend la recherche plus rapide.

## D29 – Bonus de popularité doux, multiplicatif (lot 9)

- **Décision** : `function_score` ; score final = pertinence × (1 + 0,1 × log10(1 + téléchargements)). Cela donne ×1,3 pour 1 000 téléchargements et ×1,6 pour 1 million.
- **Mesures** sur 5 recherches et 300 modèles :
  - un bonus fort (pertinence × log10(1 + téléchargements)) faisait remonter de gros modèles de conversation sur « question answering » ;
  - un bonus ajouté au score dépend de l'échelle des scores, qui varie d'une recherche à l'autre (≈ 4 pour « question answering », ≈ 13 pour « summarizing news ») ;
  - avec un poids de 0,2, des intrus réapparaissent ; avec 0,1, le haut des résultats reste dans le sujet, et les modèles populaires d'un même sujet passent devant (`Qwen3-Embedding-0.6B` avant `Qwen3-Embedding-4B` sur « sentence embeddings »).
- **Logarithme** : 10 millions de téléchargements ne valent pas 10 000 fois 1 000. Le logarithme écrase les écarts.
- **Sans texte cherché**, tous les modèles ont la même pertinence : les plus téléchargés arrivent en premier.

## D30 – Modèles similaires avec `more_like_this` (lot 9)

- **Décision** : `/similar/{model_id}` lance une requête `more_like_this` sur le nom et la description. Elasticsearch garde les 25 mots les plus caractéristiques de la fiche de départ (fréquents dans la fiche, rares dans l'index, présents dans au moins 2 fiches) et cherche les fiches qui en partagent au moins 30 %. La fiche de départ est exclue des résultats.
- **Essais** : `Qwen3-8B` → `Qwen3-4B`, `Qwen3-14B`… ; `bge-small-en-v1.5` → autres modèles bge ; `roberta-base-squad2` → autres modèles SQuAD 2.0.
- **Limite** : la ressemblance ne porte que sur les mots. Deux modèles décrits différemment mais faits pour la même tâche ne se trouvent pas ; c'est ce que permettrait une recherche sémantique par embeddings (bonus IA, lots 11-12).

## D31 – Interface en Streamlit (lot 8)

- **Décision** : l'interface est écrite en Python avec Streamlit, dans son propre service Docker (`front`, port 8501).
- **Justification** : le projet porte sur la donnée, pas sur le développement web. Streamlit fournit la barre de recherche, les filtres et la pagination en Python, langage de tout le reste du projet, et ses pages se testent sans navigateur (`AppTest`).
- **Fonctionnement à connaître** : Streamlit relance `app.py` en entier à chaque action. Les filtres choisis et le numéro de page sont donc gardés dans `st.session_state`, propre à chaque visiteur. Une valeur choisie reste proposée même quand son compteur tombe à 0, sinon on ne pourrait plus la retirer.
- **Alternatives écartées** : React ou Vue (deuxième langage et étape de compilation, pour la même page) ; des pages HTML rendues par FastAPI (filtres et état à réécrire à la main).
- **Limite** : Streamlit envoie le texte quand on valide (Entrée), pas à chaque lettre. L'autocomplétion pendant la frappe (`/suggest`, D27) est donc disponible dans l'API, mais pas dans l'interface. Amélioration : un composant comme `streamlit-searchbox`.

## D32 – L'interface ne parle qu'à l'API et ne lui fait pas confiance aveuglément (lot 8)

- **Décision** : l'interface appelle seulement `/search` et `/similar`. Elle ne connaît ni Elasticsearch, ni MongoDB, ni Redis : on peut changer l'index sans la toucher.
- **Texte des fiches** : il vient d'Internet et peut contenir du HTML, voire un script. `display.highlighted` neutralise tout le texte, puis rétablit seulement les balises `<mark>` du surlignage ; seuls les liens vers `https://huggingface.co/` sont cliquables.
- **Cache d'une minute** (`st.cache_data`) : comme le script est relancé à chaque clic, ouvrir les modèles similaires referait sinon la recherche. Il s'ajoute au cache Redis (D25), qui accélère la réponse mais ne réduit pas le nombre de requêtes comptées par la limite (D26). Conséquence : après une réindexation, l'interface peut montrer l'ancien résultat pendant une minute au plus.
- **Erreurs** : API arrêtée, index absent (503), limite atteinte (429) : un message dit quoi faire, avec un bouton « Réessayer ». Une erreur n'est jamais gardée en cache.
- **Limite** : l'API voit une seule adresse IP, celle du conteneur `front`, donc tous les visiteurs partagent la limite de 60 recherches par minute. Suffisant pour une démonstration ; amélioration : transmettre l'adresse du visiteur (`X-Forwarded-For`) et que l'API ne l'accepte que de l'interface.

## D33 – Toute la chaîne avec un seul `docker compose up` (lot 10)

- **Décision** : trois services qui s'arrêtent après leur travail, `scraper` → `cleaner` → `indexer`, reliés par `depends_on` avec `service_completed_successfully` ; les services permanents (bases, API, interface) attendent que ceux dont ils dépendent soient sains (`service_healthy`). `indexer` exécute le même `scripts/reindex.py` qu'en local, dans une image où ses dépendances sont déjà installées.
- **Justification** : l'ordre est garanti par Docker, sans script d'attente, et chaque étape peut être relancée seule (`docker compose up --no-deps indexer`). Si une étape échoue, la suivante ne démarre pas : l'index garde la dernière version correcte.
- **L'interface n'attend pas la collecte** : elle démarre tout de suite et explique que l'index n'existe pas encore. Attendre 15 minutes devant une adresse qui ne répond pas ferait croire à une panne.
- **Mise à jour** : relancer `docker compose up -d` refait la chaîne, avec une collecte incrémentale (D22). Pour une mise à jour régulière, il suffit de planifier cette commande sur la machine (cron, Planificateur de tâches). Alternative écartée : une boucle dans un conteneur, qui cacherait les échecs et ferait dépendre la fréquence d'un redémarrage.
- **Alerte de changement du site (D24)** : elle n'arrête pas la chaîne. Une seule fiche vide suffit à la déclencher, et les fiches vides n'entrent de toute façon pas en base (D23) ; bloquer priverait l'index des autres fiches.
- **Limites** : la première fois, `docker compose up -d` ne rend la main qu'à la fin de la collecte, et l'interrompre empêche les étapes suivantes de démarrer (le relancer suffit). Pendant une réindexation, l'index est supprimé puis reconstruit : la recherche est indisponible quelques secondes. Amélioration : construire un nouvel index, puis basculer un alias.

*(À compléter au fil des lots.)*
