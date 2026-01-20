# Classif-IA - Classificateur Automatique de Documents

Classif-IA est un outil intelligent doté d'une interface web, conçu pour automatiser le tri et l'organisation de vos documents personnels. Il surveille un dossier, analyse les nouveaux fichiers grâce à l'intelligence artificielle et les déplace dans des répertoires de catégories prédéfinies, mettant ainsi fin au chaos numérique.

---

### 🚀 Fonctionnalités Principales

*   **🤖 Classification Automatique :** Utilise des modèles de Machine Learning (Hugging Face Transformers) pour analyser le contenu des PDF, des fichiers texte et des images (PNG, JPG) et les assigner à la bonne catégorie.
*   **🌐 Panneau de Contrôle Web :** Une interface utilisateur web complète pour configurer l'application, démarrer/arrêter le service, visualiser l'activité et explorer les fichiers classés. Accessible depuis votre réseau local.
*   **⚡ Surveillance en Temps Réel :** Le moteur, basé sur `watchdog`, détecte les nouveaux fichiers dès leur apparition et lance le traitement automatiquement. Il gère également les fichiers déjà présents au démarrage.
*   **⚙️ Configuration Flexible :** Tous les paramètres importants (dossiers source/cible, catégories) sont externalisés dans un fichier `config.json`, facilement modifiable depuis l'interface.
*   **📂 Explorateur de Fichiers :** Visualisez directement depuis l'IHM le résultat du classement dans les dossiers de destination.

---

### 🛠️ Pile Technique

| Composant | Technologie |
| :--- | :--- |
| **Langage Principal** | Python 3.11+ |
| **Interface & API** | Flask, Flask-SocketIO |
| **Surveillance Fichiers**| Watchdog |
| **IA & Classification** | PyTorch, Hugging Face Transformers |
| **Frontend** | HTML5, CSS3, JavaScript, Bootstrap 5 |
| **Gestion des Processus**| Subprocess, Psutil |

---

### ⚙️ Installation

Assurez-vous d'avoir Python 3.11 ou une version plus récente installée.

1.  **Clonez le dépôt :**
    ```bash
    git clone <URL_de_votre_dépôt>
    cd classificateur-documents-personnels
    ```

2.  **Créez et activez un environnement virtuel (recommandé) :**
    ```bash
    # Pour Linux/macOS
    python3 -m venv .venv
    source .venv/bin/activate

    # Si erreur "Operation not permitted" (disque externe exFAT/NTFS) :
    # Créez l'environnement sur votre disque principal (ex: dossier home)
    python3 -m venv ~/classif-ia-venv
    source ~/classif-ia-venv/bin/activate

    # Pour Windows
    python -m venv .venv
    .\.venv\Scripts\activate
    ```

3.  **Installez les dépendances :**
    ```bash
    pip install -r requirements.txt
    ```

---

### 📝 Configuration Initiale (Étape Cruciale)

Avant le premier lancement, vous devez configurer les chemins d'accès.

1.  Ouvrez le fichier `config.json` à la racine du projet.
2.  **Modifiez les valeurs** des clés `watched_folder` et `classified_folder_base` pour correspondre aux chemins absolus sur votre système.

    **Exemple de `config.json` :**
    ```json
    {
        "watched_folder": "/home/jack/Téléchargements",
        "classified_folder_base": "/home/jack/Documents/Classified",
        "categories": [
            "facture",
            "contrat",
            "photo de vacances",
            "document d'identité",
            "bulletin de salaire",
            "autre"
        ],
        "text_model_name": "facebook/bart-large-mnli",
        "image_model_name": "openai/clip-vit-large-patch14",
        "confidence_threshold": 0.7
    }
    ```

---

### ▶️ Lancement de l'Application

1.  Assurez-vous que votre environnement virtuel est activé.
2.  Lancez le serveur web Flask depuis la racine du projet :
    ```bash
    python app.py
    ```
3.  Ouvrez votre navigateur et accédez à l'adresse suivante :
    **http://127.0.0.1:5500**

---

### 📖 Mode d'Emploi

1.  **Accédez à l'IHM** via l'URL ci-dessus.
2.  **Vérifiez votre configuration** dans l'onglet "Configuration". Apportez des modifications si nécessaire et cliquez sur "Enregistrer".
3.  Allez dans l'onglet **"Statut & Activité"** et cliquez sur le bouton **"Démarrer"**.
4.  Le service va d'abord traiter les fichiers déjà présents dans votre dossier de surveillance, puis se mettre en attente.
5.  **Ajoutez de nouveaux fichiers** (PDF, JPG, PNG...) dans votre dossier de surveillance.
6.  **Observez** les logs apparaître en temps réel dans le moniteur d'activité.
7.  **Vérifiez** le résultat du classement dans l'onglet **"Explorateur"**.

---

### 📁 Structure du Projet
/classificateur-documents-personnels
├── app.py # Serveur web Flask & API
├── config.json # Fichier de configuration externe
├── src/ # Moteur de classification
│ ├── main.py # Point d'entrée du moteur
│ ├── config.py # Chargeur de configuration
│ ├── core/ # Logique métier principale
│ ├── features/ # Fonctions d'extraction
│ ├── models/ # Wrappers pour les modèles IA
│ └── utils/ # Utilitaires (logs, etc.)
├── templates/ # Page HTML de l'IHM
│ └── index.html
├── static/ # Fichiers CSS & JS de l'IHM
│ ├── css/
│ └── js/
├── data/ # Données générées par l'app
├── requirements.txt # Dépendances Python
├── README.md # Cette documentation
├── classify_docs.log # Fichier de log des activités
└── watcher.pid # Stocke le PID du processus moteur