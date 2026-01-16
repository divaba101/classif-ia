import csv
import os
import threading
from datetime import datetime

# --- Constantes et état global ---

# Nom du fichier qui stockera l'historique des classifications.
METADATA_FILENAME = 'classification_history.csv'

# Colonnes du fichier CSV.
CSV_HEADERS = [
    'timestamp',
    'original_path',
    'final_path',
    'predicted_category',
    'confidence_score',
    'final_category',
    'status',
    'details'
]

# Verrou global pour garantir que l'écriture dans le fichier CSV est thread-safe.
# Cela empêche plusieurs threads d'écrire en même temps et de corrompre le fichier.
_lock = threading.Lock()

# --- Fonctions du module ---

def get_metadata_filepath():
    """
    Construit le chemin absolu vers le fichier de métadonnées.
    Le fichier sera placé dans le dossier 'data/' à la racine du projet.
    """
    project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    data_dir = os.path.join(project_root, 'data')
    
    # Crée le dossier 'data' s'il n'existe pas.
    os.makedirs(data_dir, exist_ok=True)
    
    return os.path.join(data_dir, METADATA_FILENAME)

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
    Enregistre une entrée dans le fichier CSV de l'historique de classification.
    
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
    # Récupère le chemin complet du fichier CSV
    filepath = get_metadata_filepath()
    
    # Génère le timestamp au moment de l'appel
    timestamp = datetime.now().isoformat()

    # Construit la ligne de données à écrire
    row_data = [
        timestamp,
        original_path,
        final_path,
        predicted_category,
        f"{confidence_score:.4f}", # Formate le score pour la lisibilité
        final_category,
        status,
        details
    ]

    # Le bloc 'with _lock:' acquiert le verrou avant d'entrer et le relâche après.
    # C'est la manière la plus sûre de gérer les verrous.
    with _lock:
        # Vérifie si le fichier existe pour décider s'il faut écrire les en-têtes.
        file_exists = os.path.exists(filepath)
        
        try:
            # Ouvre le fichier en mode 'append' (ajout) avec l'encodage UTF-8.
            # newline='' est crucial pour éviter les lignes vides supplémentaires avec le module csv.
            with open(filepath, 'a', newline='', encoding='utf-8') as csvfile:
                writer = csv.writer(csvfile)
                
                # Si le fichier vient d'être créé, écrit la ligne d'en-tête en premier.
                if not file_exists:
                    writer.writerow(CSV_HEADERS)
                
                # Écrit la ligne de données pour l'événement de classification.
                writer.writerow(row_data)

        except IOError as e:
            # Si une erreur d'écriture se produit, on l'affiche dans les logs standards.
            # On ne peut pas utiliser le logger ici pour éviter une dépendance circulaire.
            print(f"CRITICAL [metadata_manager]: Failed to write to metadata file {filepath}. Error: {e}")

