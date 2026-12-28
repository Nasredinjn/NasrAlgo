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

## Installation de l'application desktop Windows

Pour utiliser NasrAlgo comme une application Windows normale, ouvrez l'onglet
**Releases** du dépôt GitHub et téléchargez le fichier
`NasrAlgo_0.1.0_x64-setup.exe` de la dernière version publiée.

1. Fermez NasrAlgo si l'application est déjà ouverte.
2. Lancez l'installateur téléchargé.
3. Suivez les étapes de l'installation Windows.
4. Ouvrez NasrAlgo depuis le menu Démarrer ou le raccourci créé.
5. Lors du premier démarrage, définissez le code PIN professeur demandé.

La version desktop contient déjà le frontend, le backend Python et toutes les
dépendances nécessaires. Python, Node.js et Rust ne sont donc pas nécessaires
sur l'ordinateur de l'utilisateur final.

Les données locales (évaluations, sessions, travaux et paramètres) sont
enregistrées dans :

`%LOCALAPPDATA%\NasrAlgo\nasralgo.db`

Pour mettre à jour l'application, téléchargez et installez la nouvelle version
depuis **Releases**. Les données locales restent séparées du dossier
d'installation.

### Différence entre desktop et développement

- **Desktop** : utilisez l'installateur `.exe` ; aucune installation de Python,
  Node.js ou Rust n'est requise.
- **Développement** : utilisez `start.bat` après avoir installé Python 3.11+ et
  Node.js 20+. Cette méthode lance séparément le backend FastAPI et le serveur
  frontend Vite.

## Syntaxe

Les structures prises en charge sont `Algorithme`, `Variables`, `Début/Fin`, `Lire`, `Ecrire`, `Si/Sinon/FinSi`, `Pour ... de ... à ... [Pas ...] Faire`, `TantQue ... Faire`, et `Répéter/Jusqu'à`. Les mots-clés sont insensibles à la casse et acceptent les principales variantes sans accents.

Le pas peut être négatif pour une boucle décroissante : `Pour i de 10 à 1 Pas -1 Faire`.

## Tests

`python -m pytest backend/tests` depuis la racine du projet.
