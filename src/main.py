import os
import sys
import logging

# --- Configuration du chemin Python ---
# Ajoute la racine du projet au PYTHONPATH.
# Cela garantit que les imports (ex: from src.core...) fonctionnent de manière fiable,
# que le script soit lancé avec 'python3 src/main.py' ou 'python3 -m src.main'.
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, project_root)

# --- Imports des modules du projet ---
# Ces imports supposent que les fichiers `logger_config.py` et `file_watcher.py`
# seront créés conformément à l'architecture.
from src.utils import logger_config
from src.core import file_watcher

def main():
    """
    Fonction principale du moteur de classification.
    Initialise les logs et démarre la surveillance des fichiers.
    """
    # 1. Configuration du logging
    # C'est la première chose à faire pour capturer tous les messages.
    logger_config.setup_logging()
    
    # Récupère le logger configuré pour ce module
    log = logging.getLogger(__name__)

    log.info("=============================================")
    log.info("== Démarrage du Moteur de Classification IA ==")
    log.info("=============================================")

    try:
        # 2. Démarrage de la surveillance
        # Cette fonction est bloquante et maintiendra le processus en vie.
        file_watcher.start_watching()
        log.info("Le service de surveillance a été arrêté proprement.")

    except Exception as e:
        # Capture toute erreur critique qui pourrait survenir au démarrage ou à l'exécution
        # et qui n'aurait pas été gérée par les modules internes.
        log.critical(f"Une erreur fatale a provoqué l'arrêt du moteur: {e}", exc_info=True)
        sys.exit(1) # Termine le processus avec un code d'erreur

if __name__ == "__main__":
    # Ce bloc est exécuté lorsque le script est appelé directement.
    # C'est le point d'entrée pour le processus lancé par 'app.py'.
    main()

