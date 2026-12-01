#!/usr/bin/env bash
# Configure le suivi du projet dans GitHub : labels, jalons (milestones), un ticket par lot, tableau Projects.
# Prérequis : `brew install gh` puis `gh auth login` puis `gh auth refresh -s project`.
# À lancer UNE SEULE FOIS depuis la racine du dépôt : bash scripts/setup_github.sh
set -euo pipefail                                         # arrête le script à la première erreur

REPO="maximilien-muller1/fitmodel"                        # le dépôt GitHub
OWNER="maximilien-muller1"                                # propriétaire du tableau Projects

echo "== Labels =="                                       # catégories pour trier les tickets et les PR
label() { gh label create "$1" --repo "$REPO" --color "$2" --description "$3" --force; }   # --force : met à jour s'il existe
label "lot"            "5319e7" "Lot de travail de la roadmap"
label "scraping"       "1d76db" "Scrapy, collecte"
label "mongodb"        "0e8a16" "Stockage MongoDB"
label "redis"          "d93f0b" "Redis : incrémental, cache"
label "elasticsearch"  "fbca04" "Index et recherche"
label "api"            "0052cc" "API FastAPI"
label "front"          "c5def5" "Interface web"
label "docker"         "006b75" "Docker Compose"
label "ia-generative"  "b60205" "LLM, embeddings, RAG"
label "docs"           "0075ca" "Documentation"
label "socle"          "bfd4f2" "Niveau socle (10-12)"
label "intermediaire"  "a2eeef" "Niveau intermédiaire (13-16)"
label "avance"         "7057ff" "Niveau avancé (17-20)"
label "apres-soutenance" "ededed" "Pour le CV, après la soutenance"

echo "== Jalons =="                                       # un jalon = un objectif daté, avec sa barre de progression
milestone() { gh api "repos/$REPO/milestones" -f title="$1" -f due_on="$2T23:59:59Z" -f description="$3" >/dev/null || true; }   # || true : ignore s'il existe déjà
milestone "M1 – Socle"         "2026-12-28" "docker compose up : scraping → Mongo → Elasticsearch → recherche"
milestone "M2 – Intermédiaire" "2027-01-04" "Incrémental, nettoyage, Redis, filtres, interface"
milestone "M3 – Avancé"        "2027-01-11" "Fonctionnalités Elasticsearch avancées, IA générative"
milestone "M4 – Soutenance"    "2027-01-15" "Documentation, démo, oraux blancs (date à confirmer)"

echo "== Tickets =="                                      # un ticket par lot, avec sa checklist de « terminé »
issue() { gh issue create --repo "$REPO" --title "$1" --label "$2" --milestone "$3" --body "$4"; }
issue "Lot 0 – Mise en place" "lot,docker,docs,socle" "M1 – Socle" "- [x] Repo GitHub public
- [x] docker compose up : Mongo, Redis, Elasticsearch
- [x] README, CONTRIBUTING, ROADMAP, décisions
- [ ] Protection de main + CI obligatoire
- [ ] Binôme ajouté en collaborateur, CODEOWNERS complété
- [ ] Tableau Projects"
issue "Lot 1 – Spider Scrapy" "lot,scraping,socle" "M1 – Socle" "- [ ] Listes de modèles par tâche, avec pagination
- [ ] Suivi des liens vers chaque fiche
- [ ] Champs : model_id, tâche, téléchargements, likes, date de mise à jour, licence, texte de la fiche
- [ ] Écriture dans Mongo raw
- [ ] Au moins 100 modèles"
issue "Lot 2 – MongoDB raw/clean" "lot,mongodb,socle" "M1 – Socle" "- [ ] Collections raw et clean, schéma documenté
- [ ] Clé métier model_id + upsert
- [ ] Index justifiés"
issue "Lot 5 – Mapping Elasticsearch + réindexation" "lot,elasticsearch,socle,avance" "M1 – Socle" "- [ ] Mapping explicite, chaque type justifié
- [ ] Analyzer anglais
- [ ] scripts/reindex.py : reconstruit l'index depuis Mongo sans re-scraper"
issue "Lot 6 – API /search + filtres" "lot,api,socle" "M1 – Socle" "- [ ] /search plein texte
- [ ] Filtres + compteurs (agrégations)"
issue "Lot 10 – Docker Compose complet" "lot,docker,socle" "M1 – Socle" "- [ ] Services scraper, api, front
- [ ] docker compose up sans étape manuelle"
issue "Lot 3 – Nettoyage des données" "lot,scraping,mongodb,intermediaire" "M2 – Intermédiaire" "- [ ] Licences unifiées, dates ISO
- [ ] Markdown et blocs de code retirés
- [ ] Champs manquants gérés"
issue "Lot 4 – Incrémental et robustesse" "lot,scraping,redis,intermediaire,avance" "M2 – Intermédiaire" "- [ ] Redis : modèles déjà vus + date de modification
- [ ] 404 / 429, DOWNLOAD_DELAY, AUTOTHROTTLE
- [ ] Détection d'un changement de structure (compteurs d'erreurs, aucun document vide)"
issue "Lot 7 – Cache Redis + rate limiting" "lot,redis,api,intermediaire" "M2 – Intermédiaire" "- [ ] Cache des recherches avec TTL justifié
- [ ] Rate limiting de l'API"
issue "Lot 8 – Interface web" "lot,front,intermediaire" "M2 – Intermédiaire" "- [ ] Recherche, résultats, filtres avec compteurs, surlignage"
issue "Lot 9 – Elasticsearch avancé" "lot,elasticsearch,api,avance" "M3 – Avancé" "- [ ] Autocomplétion /suggest
- [ ] Tolérance aux fautes
- [ ] Boost de popularité (function_score)
- [ ] /similar (more_like_this)"
issue "Lots 11-12 – IA générative" "lot,ia-generative,avance" "M3 – Avancé" "Seulement si les lots 0 à 10 sont terminés.
- [ ] Extraction structurée par LLM local (Ollama)
- [ ] Embeddings + recherche hybride"
issue "Lot 15 – Finalisation et soutenance" "lot,docs" "M4 – Soutenance" "- [ ] README final
- [ ] Vidéo de démo (2 min)
- [ ] Oraux blancs : chacun présente les lots de l'autre
- [ ] Limites connues du projet"
gh issue create --repo "$REPO" --title "Lot 13 – Évaluation chiffrée de la recherche" --label "lot,ia-generative,apres-soutenance" --body "- [ ] 30 requêtes de test
- [ ] Précision au top 5 : mots-clés vs hybride"
gh issue create --repo "$REPO" --title "Lot 14 – RAG /recommend" --label "lot,ia-generative,apres-soutenance" --body "- [ ] Recommandation argumentée avec citations des fiches"

echo "== Tableau Projects =="                             # le tableau Kanban, relié au dépôt
NUM=$(gh project create --owner "$OWNER" --title "Fitmodel" --format json --jq .number)   # crée le tableau, récupère son numéro
gh project link "$NUM" --owner "$OWNER" --repo "$REPO"   # relie le tableau au dépôt (visible dans l'onglet Projects)
for url in $(gh issue list --repo "$REPO" --limit 50 --json url --jq '.[].url'); do   # chaque ticket…
  gh project item-add "$NUM" --owner "$OWNER" --url "$url" >/dev/null                 # …est ajouté au tableau
done
echo "Terminé : https://github.com/users/$OWNER/projects/$NUM"
