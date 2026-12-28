# NasrAlgo — Algorithmique pour le Tronc Commun

IDE local d'algorithmique en français pour le Tronc Commun marocain.

## Évaluations locales

Le backend conserve les évaluations, sessions élève, travaux et soumissions dans
`%LOCALAPPDATA%\NasrAlgo\nasralgo.db` (jamais dans le dossier d'installation).
Une session possède une échéance persistée côté backend : fermer puis rouvrir
l'application ne remet donc pas le temps à zéro. Les copies expirées sont soit
soumises, soit verrouillées selon la configuration de l'évaluation.

Cette première interface fournit la création rapide d'une évaluation et le flux
élève. La grille de correction complète, les modèles de grilles et l'écran de
correction détaillé constituent la prochaine tranche de travail.

## Démarrage Windows

Installez Python 3.11+ et Node.js 20+, puis double-cliquez sur `start.bat`. Ouvrez l'adresse affichée par Vite (habituellement `http://127.0.0.1:5173`). La première exécution télécharge les dépendances ; les suivantes fonctionnent localement.

## Syntaxe

Les structures prises en charge sont `Algorithme`, `Variables`, `Début/Fin`, `Lire`, `Ecrire`, `Si/Sinon/FinSi`, `Pour ... de ... à ... [Pas ...] Faire`, `TantQue ... Faire`, et `Répéter/Jusqu'à`. Les mots-clés sont insensibles à la casse et acceptent les principales variantes sans accents.

Le pas peut être négatif pour une boucle décroissante : `Pour i de 10 à 1 Pas -1 Faire`.

## Tests

`python -m pytest backend/tests` depuis la racine du projet.
