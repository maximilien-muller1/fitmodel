# Roadmap

Objectif : **projet terminé mi-janvier** (soutenance lors des dernières séances, date exacte à confirmer avec les profs).
Responsables : **A** et **B** (chaque lot est relu par l'autre). Cocher au fur et à mesure.

Légende de la note visée : 🟢 socle (10-12) · 🔵 intermédiaire (13-16) · 🟣 avancé (17-20) · ⭐ bonus IA générative

## Semaine du 1er décembre

### Lot 0 – Mise en place 🟢 (A + B)
- [x] Repo GitHub public créé, `main` protégée
- [x] `docker compose up` démarre Mongo, Redis, Elasticsearch
- [x] README, CONTRIBUTING, ROADMAP, décisions
- [x] Tableau GitHub Projects avec un ticket par lot
- [x] Thème choisi (pas de validation formelle requise par les profs)

## Semaine du 8 décembre

### Lot 1 – Spider Scrapy 🟢 (A)
- [x] Spider sur les listes de modèles par tâche, avec pagination
- [x] Suivi des liens vers chaque fiche de modèle
- [x] Extraction : identifiant, tâche, téléchargements, likes, date de mise à jour, licence, texte de la fiche
- [x] Écriture dans Mongo `raw`
- [x] Au moins 100 modèles collectés (≈ 300 avec les réglages par défaut)

### Lot 2 – MongoDB 🟢 (B)
- [x] Collections `raw` et `clean`, schéma documenté (et imposé par un validateur MongoDB)
- [x] Clé métier `model_id` + upsert (pas de doublons)
- [x] Index justifiés

## Semaine du 15 décembre

### Lot 5 – Elasticsearch 🟢🔵 (A)
- [x] Mapping explicite (aucun mapping dynamique), chaque type justifié
- [x] Analyzer anglais pour le texte des fiches
- [x] Script `scripts/reindex.py` : reconstruit l'index entièrement depuis Mongo, sans re-scraper 🟣

### Lot 6 – API FastAPI 🟢🔵 (B)
- [ ] `/search` : recherche plein texte
- [ ] Filtres (tâche, licence, taille…) + compteurs (agrégations)

## Vacances (22 décembre – 4 janvier)

### Lot 10 – Docker Compose complet 🟢 (B)
- [ ] Services scraper, api, front ajoutés
- [ ] `docker compose up` lance tout, sans étape manuelle

### Lot 3 – Nettoyage des données 🔵 (B)
- [x] Licences unifiées, dates en ISO, retrait du Markdown et des blocs de code
- [x] Gestion des champs manquants (valeurs par défaut ou marquage)

### Lot 4 – Robustesse et incrémental 🔵🟣 (A)
- [ ] Redis : modèles déjà vus + date de modification → la relance ne télécharge que les nouveautés
- [ ] Gestion des 404 / 429, `DOWNLOAD_DELAY`, `AUTOTHROTTLE`
- [ ] Détection d'un changement de structure du site : compteurs d'erreurs et logs, aucun document vide inséré

### Lot 7 – Redis côté API 🔵 (A)
- [ ] Cache des recherches avec TTL justifié
- [ ] Rate limiting de l'API

### Lot 8 – Interface web 🟢🔵 (B)
- [ ] Barre de recherche, résultats, filtres avec compteurs, surlignage

## Semaine du 5 janvier

### Lot 9 – Fonctionnalités avancées Elasticsearch 🟣 (A)
- [ ] Autocomplétion (`/suggest`)
- [ ] Tolérance aux fautes de frappe
- [ ] Boost de popularité (`function_score`)
- [ ] Modèles similaires (`more_like_this`, `/similar`)

### Lots 11-12 – IA générative ⭐ (A + B, seulement si les lots 0 à 10 sont terminés)
- [ ] Extraction structurée par LLM local (Ollama) : langues, usage commercial, limites → champs filtrables
- [ ] Embeddings + recherche hybride (BM25 + vecteurs)

## Semaine du 12 janvier → soutenance

### Lot 15 – Finalisation (A + B)
- [ ] README final (architecture, choix, lancement)
- [ ] Vidéo de démo de 2 minutes
- [ ] Oraux blancs : chacun présente les lots de l'autre
- [ ] Liste des limites connues du projet

## Après la soutenance (pour le CV)

- [ ] Lot 13 – Évaluation chiffrée (30 requêtes de test, précision au top 5 : mots-clés vs hybride)
- [ ] Lot 14 – RAG `/recommend` : recommandation argumentée avec citations des fiches
