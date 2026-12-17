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

*(À compléter au fil des lots : types du mapping, TTL du cache, stratégie incrémentale…)*
