# V2.1: Remplacement des print par des appels au logger.

import logging
from transformers import pipeline

log = logging.getLogger(__name__)

class TextClassifier:
    """
    Utilise un modèle de classification zéro-shot de Hugging Face
    pour prédire la catégorie d'un texte.
    """
    def __init__(self, model_name: str, categories: list):
        log.info(f"Initialisation du classificateur de texte avec le modèle '{model_name}'.")
        log.info("Le téléchargement peut prendre du temps au premier lancement.")
        
        self.categories = categories
        self.classifier = pipeline("zero-shot-classification", model=model_name)
        
        log.info("Classificateur de texte prêt.")

    def predict(self, text: str) -> tuple[str, float]:
        """
        Prédit la catégorie la plus probable pour le texte donné.
        """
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
