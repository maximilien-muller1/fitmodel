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

*(À compléter au fil des lots : types du mapping, TTL du cache, stratégie incrémentale…)*
