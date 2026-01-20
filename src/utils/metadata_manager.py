import os
import sqlite3
import threading
from datetime import datetime

# --- Constantes et état global ---

# P2.2: Utilisation de SQLite au lieu de CSV pour l'historique
DB_FILENAME = 'classification_history.db'

# Verrou global pour garantir que l'écriture dans le fichier CSV est thread-safe.
# Cela empêche plusieurs threads d'écrire en même temps et de corrompre le fichier.
_lock = threading.Lock()

# --- Fonctions du module ---

def get_db_filepath():
    """
    Construit le chemin absolu vers le fichier de base de données.
    Le fichier sera placé dans le dossier 'data/' à la racine du projet.
    """
    project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    data_dir = os.path.join(project_root, 'data')
    
    # Crée le dossier 'data' s'il n'existe pas.
    os.makedirs(data_dir, exist_ok=True)
    
    return os.path.join(data_dir, DB_FILENAME)

def _init_db():
    """Initialise la table SQLite si elle n'existe pas."""
    db_path = get_db_filepath()
    with sqlite3.connect(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT,
                original_path TEXT,
                final_path TEXT,
                predicted_category TEXT,
                confidence_score REAL,
                final_category TEXT,
                status TEXT,
                details TEXT
            )
        ''')
        conn.commit()

def log_classification(
    original_path: str,
    final_path: str,
    predicted_category: str,
    confidence_score: float,
    final_category: str,
    status: str, # Ex: "SUCCESS", "FAILURE", "SKIPPED"
    details: str = ""
):
    """
    Enregistre une entrée dans la base de données SQLite de l'historique.
    
    Cette fonction est thread-safe et peut être appelée depuis plusieurs threads simultanément.

    Args:
        original_path (str): Chemin complet du fichier source.
        final_path (str): Chemin complet du fichier de destination.
        predicted_category (str): Catégorie brute prédite par le modèle IA.
        confidence_score (float): Score de confiance de la prédiction.
        final_category (str): Catégorie finale après application des règles (ex: seuil).
        status (str): Résultat de l'opération (ex: 'SUCCESS', 'FAILURE').
        details (str, optional): Informations supplémentaires ou message d'erreur.
    """
    # Récupère le chemin complet de la DB
    db_path = get_db_filepath()
    
    # Génère le timestamp au moment de l'appel
    timestamp = datetime.now().isoformat()

    # Le bloc 'with _lock:' acquiert le verrou avant d'entrer et le relâche après.
    with _lock:
        try:
            # Initialisation au besoin (rapide si déjà fait)
            _init_db()
            
            with sqlite3.connect(db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    INSERT INTO history (timestamp, original_path, final_path, predicted_category, confidence_score, final_category, status, details)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ''', (timestamp, original_path, final_path, predicted_category, confidence_score, final_category, status, details))
                conn.commit()

        except IOError as e:
            print(f"CRITICAL [metadata_manager]: Failed to write to SQLite DB {db_path}. Error: {e}")
        except sqlite3.Error as e:
            print(f"CRITICAL [metadata_manager]: SQLite error: {e}")
