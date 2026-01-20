# V2.2: Cache modèles + gestion mémoire GPU + lazy loading

import logging
import os
import torch
from transformers import pipeline
from huggingface_hub import snapshot_download

log = logging.getLogger(__name__)

class TextClassifier:
    """
    Utilise un modèle de classification zéro-shot de Hugging Face
    pour prédire la catégorie d'un texte.
    
    Optimisations:
    - Cache disque dans ~/.cache/classif-ia/
    - Lazy loading du modèle
    - Gestion automatique GPU/CPU
    - Nettoyage mémoire après classification
    """
    def __init__(self, model_name: str, categories: list):
        self.model_name = model_name
        self.categories = categories
        self.classifier = None
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.cache_dir = os.path.expanduser("~/.cache/classif-ia")
        os.makedirs(self.cache_dir, exist_ok=True)
        
        log.info(f"TextClassifier initialisé. Device: {self.device}")
        log.info(f"Cache: {self.cache_dir}")
        
        # Pre-download du modèle (non-blocking, en arrière-plan)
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
        """Lazy load du modèle (chargement à la première utilisation)."""
        if self.classifier is None:
            log.info("Chargement du modèle en mémoire...")
            self.classifier = pipeline(
                "zero-shot-classification",
                model=self.model_name,
                device=0 if self.device == "cuda" else -1,
                model_kwargs={"cache_dir": self.cache_dir}
            )
            log.info("Modèle chargé.")
    
    def _cleanup_memory(self):
        """Libère la mémoire GPU après classification."""
        if self.device == "cuda":
            torch.cuda.empty_cache()
            log.debug("Mémoire GPU libérée.")

    def predict(self, text: str) -> tuple[str, float]:
        """
        Prédit la catégorie la plus probable pour le texte donné.
        """
        self._load_model()  # Lazy load
        
        if not text or not text.strip():
            return "autre", 1.0

        truncated_text = text[:1024]
        
        try:
            prediction = self.classifier(truncated_text, self.categories)
            
            best_category = prediction['labels'][0]
            confidence = prediction['scores'][0]
            
            log.info(f"Prédiction texte -> '{best_category}' (Confiance: {confidence:.2f})")
            return best_category, confidence

        except Exception as e:
            log.error(f"La prédiction texte a échoué: {e}", exc_info=True)
            return "autre", 1.0
        finally:
            self._cleanup_memory()
