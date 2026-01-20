# Tâches Celery asynchrones pour classification
# P1.2 : Queue asynchrone

import logging
from celery_config import app
from src.core.classifier import Classifier

log = logging.getLogger(__name__)

@app.task(name="src.tasks.classify_document", bind=True)
def classify_document_task(self, file_path: str, target_dir: str):
    """
    Tâche Celery asynchrone pour classifier un document.
    
    Args:
        file_path: Chemin du fichier à classifier
        target_dir: Répertoire destination
    
    Returns:
        dict: Résultat de la classification
    """
    try:
        log.info(f"[Celery Task {self.request.id}] Classement de {file_path}")
        
        # Initialiser le classifier
        classifier = Classifier()
        
        # Classification
        category, confidence = classifier.classify_file(file_path)
        
        # Déplacement du fichier
        result = classifier.move_to_category(file_path, category, target_dir)
        
        log.info(f"[Celery Task {self.request.id}] ✓ Succès: {category} ({confidence:.2f})")
        
        return {
            "status": "success",
            "file": file_path,
            "category": category,
            "confidence": float(confidence),
            "task_id": self.request.id
        }
    
    except Exception as e:
        log.error(f"[Celery Task {self.request.id}] Erreur: {e}", exc_info=True)
        
        # Retry automatique via Celery
        raise self.retry(exc=e, countdown=5)


@app.task(name="src.tasks.batch_classify")
def batch_classify_task(file_paths: list, target_dir: str):
    """
    Tâche Celery pour classifier plusieurs documents en batch.
    
    Args:
        file_paths: Liste des chemins fichiers
        target_dir: Répertoire destination
    
    Returns:
        list: Résultats par fichier
    """
    log.info(f"Batch classification de {len(file_paths)} fichiers")
    
    results = []
    for file_path in file_paths:
        # Ajouter chaque fichier à la queue
        task = classify_document_task.delay(file_path, target_dir)
        results.append(task.id)
    
    return results
