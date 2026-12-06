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
    ollama_url = os.getenv("OLLAMA_URL", "http://localhost:11434/api/generate")
    
    # Le modèle Ollama à utiliser. Assurez-vous qu'il est installé (`ollama pull mistral`)
    model_name = os.getenv("OLLAMA_MODEL", "gemma:2b")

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
        raise ValueError("Réponse Ollama hors catégories")

    except requests.exceptions.Timeout:
        log.error("Timeout : Ollama a mis trop de temps à répondre (plus de 300s). Le modèle est peut-être en cours de chargement.")
        raise RuntimeError("Échec de la classification Ollama")
    except requests.exceptions.RequestException as e:
        log.error(f"Erreur de connexion à l'API d'Ollama: {e}")
        raise RuntimeError("Échec de la classification Ollama")
    except Exception as e:
        log.error(f"Erreur inattendue lors de la communication avec Ollama: {e}")
        raise RuntimeError("Échec de la classification Ollama")



def _copy_unique(source, directory, filename):
    """Reserve a destination exclusively, including across processes."""
    name, ext = os.path.splitext(filename)
    for index in range(100000):
        path = os.path.join(directory, filename if index == 0 else f'{name}_{index}{ext}')
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue
        try:
            with os.fdopen(fd, 'wb') as out, open(source, 'rb') as inp:
                shutil.copyfileobj(inp, out)
                out.flush()
                os.fsync(out.fileno())
            shutil.copystat(source, path)
            return path
        except BaseException:
            os.unlink(path)
            raise
    raise RuntimeError('Trop de fichiers homonymes')


def classify_and_move_file(file_path):
    """Classify a stable file; on failure leave the source in place for retry."""
    log = logging.getLogger(__name__)
    predicted, final, destination, status, details = 'N/A', 'N/A', '', 'FAILURE', ''
    try:
        cfg = _load_config()
        filename = os.path.basename(file_path)
        if os.path.islink(file_path) or not os.path.isfile(file_path):
            raise ValueError('Fichier absent ou lien symbolique refusé')
        before = os.stat(file_path)
        ext = os.path.splitext(filename.lower())[1]
        if any(filename.lower().endswith(x.lower()) for x in cfg.get('excluded_extensions', ['.tmp', '.crdownload', '.part', '.lock'])):
            status, details = 'SKIPPED', 'Extension exclue'
        elif before.st_size > cfg.get('max_file_size_mb', 100) * 1024 * 1024:
            status, details = 'SKIPPED', 'Fichier trop volumineux'
        elif ext not in SUPPORTED_TEXT_EXTENSIONS:
            status, details = 'SKIPPED', 'Format non pris en charge'
        else:
            content = text_extractor.extract_text(file_path)
            if not content.strip():
                raise ValueError('Aucun texte extrait (document vide ou image numérisée)')
            predicted = _get_classification_from_ollama(content, cfg['categories'])
            if predicted not in cfg['categories']:
                raise ValueError('Catégorie non reconnue')
            final = predicted
            if cfg.get('dry_run', False):
                status, details = 'SKIPPED', 'Simulation'
            else:
                target = os.path.realpath(cfg['target_directory'])
                directory = os.path.join(target, final)
                # Reject existing symlink categories that redirect outside the target.
                if os.path.commonpath([target, os.path.realpath(directory)]) != target:
                    raise ValueError('Catégorie hors du dossier cible')
                os.makedirs(directory, exist_ok=True)
                destination = _copy_unique(file_path, directory, filename)
                after = os.stat(file_path)
                if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns):
                    os.unlink(destination)
                    destination = ''
                    raise RuntimeError('Le fichier source a changé pendant le traitement')
                os.unlink(file_path)
                status = 'SUCCESS'
        log.info('Traitement %s: %s (%s)', status, file_path, details)
    except Exception as e:
        details = str(e)
        log.exception('Échec du traitement de %s; source conservée', file_path)
    finally:
        metadata_manager.log_classification(file_path, destination, predicted, None, final, status, details)
    return {'status': status, 'file': file_path, 'destination': destination, 'category': final, 'details': details}
