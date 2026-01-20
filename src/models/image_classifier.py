# V2.2: Cache modèles + gestion mémoire GPU + lazy loading

import logging
import os
import torch
from transformers import pipeline
from huggingface_hub import snapshot_download
from PIL import Image

log = logging.getLogger(__name__)

class ImageClassifier:
    """
    Utilise un modèle de classification d'images zéro-shot (comme CLIP)
    pour prédire la catégorie d'une image.
    
    Optimisations:
    - Cache disque dans ~/.cache/classif-ia/
    - Lazy loading du modèle
    - Gestion automatique GPU/CPU
    - Nettoyage mémoire après classification
    """
    def __init__(self, model_name: str, categories: list):
        self.model_name = model_name
        self.categories = [f"une photo de {cat}" for cat in categories]
        self.classifier = None
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.cache_dir = os.path.expanduser("~/.cache/classif-ia")
        os.makedirs(self.cache_dir, exist_ok=True)
        
        log.info(f"ImageClassifier initialisé. Device: {self.device}")
        log.info(f"Cache: {self.cache_dir}")
        
        # Pre-download du modèle
        self._predownload_model()
    
    def _predownload_model(self):
        """Télécharge le modèle en cache sans le charger."""
        try:
            snapshot_download(
                self.model_name,
                cache_dir=self.cache_dir,
                local_files_only=False
            )
            log.info(f"Modèle {self.model_name} en cache.")
        except Exception as e:
            log.warning(f"Pré-téléchargement échoué: {e}")
    
    def _load_model(self):
        """Lazy load du modèle."""
        if self.classifier is None:
            log.info("Chargement du modèle image en mémoire...")
            self.classifier = pipeline(
                "zero-shot-image-classification",
                model=self.model_name,
                device=0 if self.device == "cuda" else -1,
                model_kwargs={"cache_dir": self.cache_dir}
            )
            log.info("Modèle image chargé.")
    
    def _cleanup_memory(self):
        """Libère la mémoire GPU après classification."""
        if self.device == "cuda":
            torch.cuda.empty_cache()
            log.debug("Mémoire GPU libérée.")

    def predict(self, image_path: str) -> tuple[str, float]:
        """
        Prédit la catégorie la plus probable pour l'image donnée.
        """
        self._load_model()  # Lazy load
        
        try:
            image = Image.open(image_path)
            prediction = self.classifier(image, candidate_labels=self.categories)

            best_category_raw = prediction[0]['label']
            best_category = best_category_raw.replace("une photo de ", "")
            confidence = prediction[0]['score']

            log.info(f"Prédiction image -> '{best_category}' (Confiance: {confidence:.2f})")
            return best_category, confidence

        except Exception as e:
            log.error(f"La prédiction image a échoué pour {image_path}: {e}", exc_info=True)
            return "autre", 1.0
        finally:
            self._cleanup_memory()
