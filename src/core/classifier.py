import logging
import os
import shutil
import threading
import time
import json
import mimetypes

# NOUVEL IMPORT !
import requests

# On garde Pillow pour les images, mais on retire transformers et fitz (qui est maintenant dans text_extractor)
from PIL import Image

# Imports du projet
from src import config
from src.utils import metadata_manager
from src.features import text_extractor

# --- État du module ---
# Nous n'avons PLUS BESOIN de charger les modèles lourds ici ! Le code devient plus léger.
# On garde juste un cache pour la configuration.
APP_CONFIG = {}
CONFIG_LOCK = threading.Lock()

SUPPORTED_TEXT_EXTENSIONS = ['.pdf', '.txt', '.docx', '.xlsx', '.doc', '.xls']
SUPPORTED_IMAGE_EXTENSIONS = ['.png', '.jpg', '.jpeg', '.bmp', '.gif']


def _load_config():
    """Charge la configuration une seule fois et la garde en cache."""
    with CONFIG_LOCK:
        if not APP_CONFIG:
            logging.info("Chargement de la configuration pour le classifieur...")
            APP_CONFIG.update(config.load_config())
    return APP_CONFIG


# --- NOUVELLE FONCTION DE CLASSIFICATION VIA OLLAMA ---
def _get_classification_from_ollama(content: str, categories: list) -> str:
    """
    Envoie le contenu textuel à l'API d'Ollama avec un prompt spécifique
    et retourne la catégorie choisie.
    """
    log = logging.getLogger(__name__)
    
    # URL de l'API Ollama (par défaut)
    ollama_url = "http://localhost:11434/api/generate"
    
    # Le modèle Ollama à utiliser. Assurez-vous qu'il est installé (`ollama pull mistral`)
    model_name = "gemma:2b" 

    categories_str = ', '.join(categories)

    # C'est la partie la plus importante : le "Prompt Engineering"
    # On guide l'IA très précisément sur ce qu'on attend d'elle.
    prompt = f"""
    Tu es un automate de classification. Ta SEULE tâche est de classer le texte ci-dessous dans l'une des catégories suivantes :
    [{categories_str}]

    RÈGLES IMPÉRATIVES :
    1. Réponds UNIQUEMENT par le nom exact d'une catégorie de la liste fournie.
    2. NE FAIS PAS de résumé. NE DONNE PAS d'explication.
    3. Ne commence pas ta réponse par "Catégorie :". Affiche juste le mot.
    4. Si aucune catégorie ne correspond parfaitement, choisis la plus proche ou "autre".

    Texte à classifier :
    ---
    {content[:6000]} 
    ---

    Catégorie :
    """

    payload = {
        "model": model_name,
        "prompt": prompt,
        "stream": False, # On veut la réponse complète, pas un flux
        "options": {
            "temperature": 0.0 # On veut une réponse déterministe et factuelle
        }
    }

    try:
        log.info(f"Envoi du contenu au modèle '{model_name}' via Ollama (Timeout 300s)...")
        # Augmentation du timeout à 300s (5min) pour gérer le chargement initial du modèle
        response = requests.post(ollama_url, json=payload, timeout=300) 
        response.raise_for_status() # Lève une exception si la réponse est une erreur (4xx ou 5xx)

        # La réponse d'Ollama est une chaîne JSON, nous devons l'analyser
        response_data = response.json()
        
        # On nettoie la réponse pour obtenir uniquement le nom de la catégorie
        predicted_raw = response_data.get("response", "").strip()
        
        # Nettoyage agressif : on retire la ponctuation, les sauts de ligne et les préfixes courants
        predicted_clean = predicted_raw.replace("Catégorie :", "").replace("Catégorie:", "").strip()
        predicted_clean = predicted_clean.strip(" .\"'\n")
        
        # 1. Correspondance exacte
        if predicted_clean in categories:
            log.info(f"Ollama a prédit la catégorie : '{predicted_clean}'")
            return predicted_clean

        # 2. Correspondance "bavarde" (Fuzzy match)
        # Si le modèle a répondu une phrase, on cherche si une catégorie valide est dedans.
        for cat in categories:
            # On cherche le mot catégorie (case insensitive)
            if cat.lower() == predicted_clean.lower():
                 log.info(f"Ollama a prédit (avec casse différente) : '{cat}'")
                 return cat
            
            # Si la catégorie est dans la phrase (ex: "Je classe ceci dans Finance.")
            # On ajoute des espaces pour éviter les faux positifs partiels (ex: "art" dans "partie")
            if f" {cat.lower()} " in f" {predicted_clean.lower()} ":
                log.warning(f"Réponse bavarde d'Ollama ('{predicted_raw}'). Catégorie extraite : '{cat}'")
                return cat

        log.warning(f"Ollama a répondu '{predicted_raw}', ce qui ne correspond à aucune catégorie valide ({categories_str}). On utilise 'autre'.")
        return None # On retournera None pour que le code principal choisisse "autre"

    except requests.exceptions.Timeout:
        log.error("Timeout : Ollama a mis trop de temps à répondre (plus de 300s). Le modèle est peut-être en cours de chargement.")
        return None
    except requests.exceptions.RequestException as e:
        log.error(f"Erreur de connexion à l'API d'Ollama: {e}")
        return None
    except Exception as e:
        log.error(f"Erreur inattendue lors de la communication avec Ollama: {e}")
        return None


def classify_and_move_file(file_path: str):
    """
    Fonction principale (révisée) pour traiter un fichier via Ollama.
    """
    log = logging.getLogger(__name__)
    
    predicted_category, final_category, destination_path, status, details = "N/A", "N/A", "", "FAILURE", ""
    # Le score de confiance n'est plus pertinent avec cette méthode, mais on le garde pour la structure.
    confidence_score = 1.0 
    
    # Correction: On définit filename dès le début pour éviter les erreurs "cannot access free variable"
    filename = os.path.basename(file_path)

    try:
        time.sleep(1)
        if not os.path.exists(file_path):
            log.warning(f"File '{file_path}' disappeared. Skipping.")
            return
            
        app_config = _load_config()

        # P3.2: Configuration avancée (Exclusions & Taille)
        # Vérification des extensions exclues
        excluded_exts = app_config.get('excluded_extensions', ['.tmp', '.crdownload', '.part', '.lock'])
        if any(filename.lower().endswith(ext) for ext in excluded_exts):
            log.info(f"Fichier '{filename}' ignoré (extension exclue).")
            return

        # Vérification de la taille du fichier
        max_size_mb = app_config.get('max_file_size_mb', 100)
        file_size_mb = os.path.getsize(file_path) / (1024 * 1024)
        if file_size_mb > max_size_mb:
            log.warning(f"Fichier '{filename}' ignoré (taille {file_size_mb:.2f}MB > {max_size_mb}MB).")
            return
        
        _, ext = os.path.splitext(filename.lower())
        
        content_to_classify = ""
        
        # P2.1: Validation MIME type basique
        mime_type, _ = mimetypes.guess_type(file_path)
        log.debug(f"Type MIME détecté pour '{filename}': {mime_type}")

        if ext in SUPPORTED_TEXT_EXTENSIONS:
            content_to_classify = text_extractor.extract_text(file_path)
        # Note : Pour l'instant, on ignore les images car Mistral est un modèle texte.
        # Pour les images, il faudrait utiliser un modèle multi-modal comme 'llava' dans Ollama.
        elif ext in SUPPORTED_IMAGE_EXTENSIONS:
            log.info(f"Le traitement des images via Ollama n'est pas encore implémenté. Fichier '{filename}' classé comme 'autre'.")
            details = "Image classification with Ollama not implemented."

        if content_to_classify:
            # --- APPEL À LA NOUVELLE LOGIQUE OLLAMA ---
            predicted_category = _get_classification_from_ollama(content_to_classify, app_config['categories'])
        
        other_category_name = app_config['other_category_name']
        
        # Si Ollama a réussi, on utilise sa prédiction, sinon on met "autre".
        final_category = predicted_category if predicted_category else other_category_name
        log.info(f"Catégorie finale pour '{filename}': '{final_category}'.")
        
        # Le reste de la logique de déplacement de fichier est la même
        target_directory = app_config['target_directory']
        destination_dir = os.path.join(target_directory, final_category)
        os.makedirs(destination_dir, exist_ok=True)
        destination_path = os.path.join(destination_dir, filename)

        counter = 1
        while os.path.exists(destination_path):
            name, extension = os.path.splitext(filename)
            destination_path = os.path.join(destination_dir, f"{name}_{counter}{extension}")
            counter += 1
        
        # P3.2: Mode Dry-Run (Simulation)
        dry_run = app_config.get('dry_run', False)
        
        if not dry_run:
            log.info(f"Déplacement de '{file_path}' vers '{destination_path}'")
            shutil.copy2(file_path, destination_path)
            os.unlink(file_path)
            status, details = "SUCCESS", ""
            log.info(f"Classification et déplacement de '{filename}' réussis.")
        else:
            log.info(f"[DRY-RUN] Simulation: Déplacement de '{file_path}' vers '{destination_path}'")
            status, details = "SKIPPED", "Dry-Run Mode"
            # On ne supprime pas le fichier source en mode dry-run
            
    except Exception as e:
        status, details = "FAILURE", str(e)
        log.error(f"Une erreur inattendue est survenue lors du traitement de '{file_path}': {e}", exc_info=True)
        
        # P2.1: Gestion des erreurs et Quarantaine
        # Si le traitement échoue, on déplace le fichier dans un dossier 'quarantine' pour ne pas bloquer le flux
        try:
            quarantine_dir = os.path.join(app_config.get('target_directory', '.'), 'quarantine')
            os.makedirs(quarantine_dir, exist_ok=True)
            quarantine_path = os.path.join(quarantine_dir, filename)
            shutil.move(file_path, quarantine_path)
            details += f" -> Moved to quarantine: {quarantine_path}"
            log.warning(f"Fichier '{filename}' déplacé en quarantaine suite à l'erreur.")
        except Exception as qe:
            log.error(f"CRITIQUE: Impossible de déplacer le fichier en quarantaine: {qe}")

    finally:
        if status != "SKIPPED":
             metadata_manager.log_classification(
                original_path=file_path, final_path=destination_path if status == "SUCCESS" else "",
                predicted_category=predicted_category, confidence_score=confidence_score,
                final_category=final_category, status=status, details=details
            )
