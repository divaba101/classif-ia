import logging
import os
import shutil
import threading
import time

# --- Third-party library imports ---
from PIL import Image
from transformers import pipeline

# --- Project module imports ---
from src import config
from src.utils import metadata_manager
# NOUVEL IMPORT !
from src.features import text_extractor

# --- Module-level state for AI Models ---
MODELS = {}
MODELS_LOCK = threading.Lock()

# LISTE MISE À JOUR POUR INCLURE LES FORMATS HÉRITÉS
SUPPORTED_TEXT_EXTENSIONS = ['.pdf', '.txt', '.docx', '.xlsx', '.doc', '.xls']
SUPPORTED_IMAGE_EXTENSIONS = ['.png', '.jpg', '.jpeg', '.bmp', '.gif']


# La fonction _initialize_models reste la même, pas besoin de la copier à nouveau.
def _initialize_models():
    """
    Lazy and thread-safe initialization of the AI models.
    Models are loaded only on the first call to this function.
    """
    log = logging.getLogger(__name__)
    with MODELS_LOCK:
        if MODELS:
            return
        log.warning("Models not found in memory. Initializing AI models... This may take a moment.")
        try:
            app_config = config.load_config()
            categories = app_config['categories']
            log.info("Loading text classification model (BART)...")
            MODELS['text_classifier'] = pipeline("zero-shot-classification", model="facebook/bart-large-mnli")
            log.info("Text model loaded successfully.")
            log.info("Loading image classification model (CLIP)...")
            MODELS['image_classifier'] = pipeline("zero-shot-image-classification", model="openai/clip-vit-large-patch14")
            log.info("Image model loaded successfully.")
            MODELS['categories'] = categories
            log.warning("All AI models have been successfully initialized.")
        except Exception as e:
            log.critical(f"Failed to initialize AI models. Error: {e}", exc_info=True)
            MODELS.clear()
            raise

# La fonction _extract_text_from_pdf est maintenant dans text_extractor et peut être supprimée d'ici.

def classify_and_move_file(file_path: str):
    """
    Main function to process a single file: classify, move, and log the result.
    """
    log = logging.getLogger(__name__)
    
    predicted_category, final_category, destination_path, status, details = "N/A", "N/A", "", "FAILURE", ""
    confidence_score = 0.0

    try:
        time.sleep(1)
        if not os.path.exists(file_path):
            log.warning(f"File '{file_path}' disappeared after delay. Skipping.")
            return
            
        _initialize_models()
        app_config = config.load_config()
        
        filename = os.path.basename(file_path)
        _, ext = os.path.splitext(filename.lower())
        
        content_to_classify = None
        is_image = False
        
        # --- LOGIQUE D'EXTRACTION SIMPLIFIÉE ---
        if ext in SUPPORTED_TEXT_EXTENSIONS:
            content_to_classify = text_extractor.extract_text(file_path)
        elif ext in SUPPORTED_IMAGE_EXTENSIONS:
            is_image = True
            content_to_classify = Image.open(file_path)
        # --- FIN DE LA LOGIQUE SIMPLIFIÉE ---

        if content_to_classify:
            log.info(f"Sending '{filename}' to the AI model for classification...")
            classifier = MODELS['image_classifier'] if is_image else MODELS['text_classifier']
            result = classifier(content_to_classify, candidate_labels=MODELS['categories'])
            
            if is_image:
                predicted_category = result[0]['label']
                confidence_score = result[0]['score']
            else:
                predicted_category = result['labels'][0]
                confidence_score = result['scores'][0]

            log.info(f"AI prediction for '{filename}': Category='{predicted_category}', Confidence={confidence_score:.2%}")
        else:
            # Message de log amélioré
            if ext in SUPPORTED_TEXT_EXTENSIONS or ext in SUPPORTED_IMAGE_EXTENSIONS:
                log.warning(f"Could not extract any content from '{filename}'. It might be empty, corrupted, or an image-only PDF without OCR.")
                details = "Content extraction failed or returned empty."
            else:
                log.warning(f"File type '{ext}' is not supported for classification.")
                details = f"Unsupported file type: {ext}"

        confidence_threshold = app_config['confidence_threshold']
        other_category_name = app_config['other_category_name']
        
        if confidence_score >= confidence_threshold and content_to_classify:
            final_category = predicted_category
        else:
            final_category = other_category_name
            if content_to_classify:
                details = f"Confidence ({confidence_score:.2%}) was below threshold ({confidence_threshold:.2%})."
            log.info(f"Final category for '{filename}' set to '{final_category}' based on business rules.")

        target_directory = app_config['target_directory']
        destination_dir = os.path.join(target_directory, final_category)
        os.makedirs(destination_dir, exist_ok=True)
        destination_path = os.path.join(destination_dir, filename)

        counter = 1
        while os.path.exists(destination_path):
            name, extension = os.path.splitext(filename)
            destination_path = os.path.join(destination_dir, f"{name}_{counter}{extension}")
            counter += 1
        
        log.info(f"Moving '{file_path}' to '{destination_path}'")
        shutil.copy2(file_path, destination_path)
        os.unlink(file_path)
        
        status, details = "SUCCESS", ""
        log.info(f"Successfully classified and moved '{filename}'.")

    except FileNotFoundError:
        status, details = "SKIPPED", "File was moved or deleted by another process."
        log.warning(f"Could not process '{file_path}': {details}")
    except Exception as e:
        status, details = "FAILURE", str(e)
        log.error(f"An unexpected error occurred while processing '{file_path}': {e}", exc_info=True)
    finally:
        if status != "SKIPPED":
             metadata_manager.log_classification(
                original_path=file_path, final_path=destination_path if status == "SUCCESS" else "",
                predicted_category=predicted_category, confidence_score=confidence_score,
                final_category=final_category, status=status, details=details
            )

