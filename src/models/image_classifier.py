# V2.1: Remplacement des print par des appels au logger.

import logging
from transformers import pipeline
from PIL import Image

log = logging.getLogger(__name__)

class ImageClassifier:
    """
    Utilise un modèle de classification d'images zéro-shot (comme CLIP)
    pour prédire la catégorie d'une image.
    """
    def __init__(self, model_name: str, categories: list):
        log.info(f"Initialisation du classificateur d'images avec le modèle '{model_name}'.")
        log.info("Le téléchargement peut prendre du temps au premier lancement.")
        
        self.categories = [f"une photo de {cat}" for cat in categories]
        self.classifier = pipeline("zero-shot-image-classification", model=model_name)
        
        log.info("Classificateur d'images prêt.")

    def predict(self, image_path: str) -> tuple[str, float]:
        """
        Prédit la catégorie la plus probable pour l'image donnée.
        """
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
