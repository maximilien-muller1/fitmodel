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

*(À compléter au fil des lots : types du mapping, TTL du cache, stratégie incrémentale…)*
