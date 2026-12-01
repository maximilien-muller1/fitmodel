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

## 2 bis. Le cycle de travail (GitHub Flow)

`main` est la seule branche permanente et elle fonctionne toujours. Chaque lot vit dans une branche courte, supprimée après fusion.

```
main ──●──────────────●──────────────●──────▶   (toujours fonctionnelle, protégée)
        \            /  \            /
         ●──●──●────●    ●──●──●────●
      feat/lot-1-spider  feat/lot-2-mongo
```

1. **Prendre un ticket** dans le tableau Projects, se l'assigner, le passer en *En cours*.
2. **Créer la branche** depuis un `main` à jour :
   ```bash
   git switch main && git pull                 # partir de la dernière version de main
   git switch -c feat/lot-1-spider             # nouvelle branche pour le lot
   ```
3. **Commiter souvent**, au format conventionnel (`feat: spider des listes de modèles`).
4. **Ouvrir la PR** dès qu'il y a quelque chose à montrer (en *Draft* si ce n'est pas fini), avec `Closes #<numéro du ticket>` dans la description : le ticket se fermera tout seul à la fusion.
5. **La CI doit passer** (lint + démarrage de Docker Compose) et **l'autre relit et approuve**.
6. **Fusion en « Squash and merge »** : un lot = un commit propre sur `main`. La branche est supprimée.
7. **Versions** : un tag à chaque jalon atteint (`v0.1.0` = socle, `v0.2.0` = intermédiaire, `v1.0.0` = soutenance), avec une *Release* GitHub qui résume ce qui a été livré.

## 3. Définition de « terminé » (Definition of Done)

Un lot est terminé quand :

- [ ] le code fonctionne avec `docker compose up` (aucune étape manuelle cachée) ;
- [ ] la section concernée du README est à jour ;
- [ ] les choix techniques importants sont ajoutés à `docs/decisions.md` ;
- [ ] la fonctionnalité est démontrable en direct ;
- [ ] la CI passe ;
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
