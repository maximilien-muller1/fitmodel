# Contrat de binôme

Ce document fixe nos règles de travail. Il est versionné : toute modification passe par une PR validée par les deux.

## 1. Principe

- Travail réparti **50/50**, découpé en **lots** (voir [`ROADMAP.md`](ROADMAP.md)).
- Chaque lot a **un responsable** ; l'autre fait la **revue**.
- La note est **individuelle** et chacun peut être interrogé sur **tout** le projet : relire une PR, c'est **comprendre et savoir expliquer** le code, pas juste cliquer sur « Approve ».

## 2. Git et GitHub

- **Personne ne pousse sur `main`** : la branche est protégée.
- **Une branche par lot** : `feat/lot-1-spider`, `fix/lot-3-dates`, `docs/readme-api`…
- **Une PR par lot** (ou par morceau de lot si c'est gros), avec le modèle de PR rempli.
- **Fusion uniquement après approbation de l'autre membre.**
- **Commits au format conventionnel** : `feat:`, `fix:`, `docs:`, `refactor:`, `chore:`, `test:`.
- Avant de commencer un travail : `git switch main && git pull`, puis nouvelle branche.
- **Pas de `git push --force` sur une branche partagée.**

## 3. Définition de « terminé » (Definition of Done)

Un lot est terminé quand :

- [ ] le code fonctionne avec `docker compose up` (aucune étape manuelle cachée) ;
- [ ] la section concernée du README est à jour ;
- [ ] les choix techniques importants sont ajoutés à `docs/decisions.md` ;
- [ ] la fonctionnalité est démontrable en direct ;
- [ ] la PR a été relue et approuvée, et le relecteur sait l'expliquer.

## 4. Revue de code

Le relecteur vérifie :

- que ça marche chez lui (il lance le projet) ;
- qu'il comprend chaque partie, et pose ses questions dans la PR ;
- qu'il saurait répondre aux questions du jury sur ce lot (types des champs, gestion des erreurs, que se passe-t-il si…).

Délai de revue visé : **48 h maximum**.

## 5. Organisation

- **Suivi** : GitHub Projects, un ticket par lot (colonnes *À faire / En cours / En revue / Fait*).
- **Point hebdomadaire** de 20-30 min : ce qui est fait, ce qui bloque, qui prend quoi.
- **Blocage de plus d'une demi-journée** : on prévient l'autre tout de suite.
- **Désaccord technique** : chacun expose ses arguments dans la PR ou en point ; si besoin, on tranche avec les profs.

## 6. Usage de l'IA

L'IA est autorisée par les consignes. Règle : **on ne fusionne aucun code qu'on ne sait pas expliquer.** Le code généré est relu comme n'importe quel autre code.

## 7. Préparation de la soutenance

- Dernière semaine : **plus de nouvelles fonctionnalités**.
- **Oraux blancs** : chacun présente les lots de l'autre.
