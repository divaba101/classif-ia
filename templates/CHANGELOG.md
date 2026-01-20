# Changelog - Version Optimisée (P1, P2, P3)

Ce commit intègre une série d'optimisations majeures visant à améliorer la performance, la robustesse, la sécurité et l'expérience utilisateur de l'application Classif-IA.

## 🚀 P1 - Performance & Stabilité
- **Moteur IA (P1.1 & P1.3)** : Migration du moteur de classification local (Transformers) vers **Ollama** (via API).
  - *Gain* : Démarrage instantané de l'application (plus de chargement de modèles lourds au start-up).
  - *Gain* : Réduction drastique de l'empreinte mémoire du processus Python.
- **Dépendances** : Ajout du support pour les files d'attente asynchrones (`celery`, `redis`) pour gérer les pics de charge (P1.2).

## 🛡️ P2 - Robustesse & Sécurité
- **Gestion des Erreurs (P2.1)** :
  - Ajout d'une validation **MIME type** avant traitement.
  - Système de **Quarantaine** : Les fichiers provoquant une erreur ne bloquent plus le service mais sont déplacés dans un dossier `quarantine`.
- **Historique (P2.2)** :
  - Remplacement du fichier CSV par une base de données **SQLite** (`classification_history.db`).
  - Support des requêtes pour les statistiques.
- **Sécurité (P2.3)** :
  - Mise en place de l'authentification **Basic Auth** sur l'interface Web et l'API.
  - Activation et configuration de **CORS** (`flask-cors`).
  - Externalisation des secrets (clés API, mots de passe) dans un fichier `.env`.

## 🎨 P3 - Fonctionnalités & Expérience Utilisateur
- **Interface Web (P3.1)** :
  - Intégration de **Chart.js** pour la visualisation des statistiques de classification.
  - Ajout d'un système de notifications **Toast** pour les retours utilisateurs.
  - Préparation de l'interface pour le **Mode Sombre**.
- **Configuration Avancée (P3.2)** :
  - **Mode Dry-Run** : Possibilité de simuler la classification sans déplacer/supprimer les fichiers.
  - **Filtres** : Configuration des extensions exclues (ex: `.tmp`, `.lock`) et de la taille maximale des fichiers.
- **Documentation API (P3.3)** :
  - Intégration de **Swagger UI** (`flasgger`).
  - Documentation interactive de l'API accessible via `/apidocs`.

## 📦 Dépendances Ajoutées
- `flask-cors` : Sécurité API.
- `python-dotenv` : Gestion des variables d'environnement.
- `flasgger` : Documentation API.
- `requests` : Communication avec Ollama.
- `celery`, `redis`, `kombu` : Gestion asynchrone.
- `memory_profiler` : Monitoring.
- `chart.js` (CDN) : Graphiques frontend.