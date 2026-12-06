import os
import sys
import logging
import signal
import atexit

# --- Configuration du chemin Python ---
# Ajoute la racine du projet au PYTHONPATH.
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, project_root)

# --- Imports des modules du projet ---
from src.utils import logger_config
from src.core import file_watcher

# --- État global pour la gestion des signaux ---
_watcher_instance = None
_shutdown_initiated = False

def _signal_handler(signum, frame):
    """Gère les signaux de fermeture propre (SIGTERM, SIGINT)."""
    global _shutdown_initiated
    if _shutdown_initiated:
        return  # Évite les traitements multiples
    
    _shutdown_initiated = True
    log = logging.getLogger(__name__)
    log.warning(f"Signal {signum} reçu. Fermeture propre du service...")
    sys.exit(0)

def _cleanup():
    """Nettoyage à la fermeture du processus."""
    log = logging.getLogger(__name__)
    if file_watcher._OBSERVER:
        try:
            file_watcher.stop_watching()
            log.info("Ressources du watcher libérées proprement.")
        except Exception as e:
            log.error(f"Erreur lors du nettoyage: {e}")

def main():
    """
    Fonction principale du moteur de classification (production-ready).
    - Gestion des signaux de fermeture propre
    - Gestion des exceptions robustes
    - Retry logic au démarrage
    """
    global _watcher_instance
    
    # 1. Configuration du logging
    logger_config.setup_logging()
    log = logging.getLogger(__name__)

    # 2. Configuration des signaux et nettoyage
    signal.signal(signal.SIGTERM, _signal_handler)
    signal.signal(signal.SIGINT, _signal_handler)
    atexit.register(_cleanup)

    log.info("=" * 50)
    log.info("Démarrage du Moteur de Classification IA")
    log.info("=" * 50)

    # 3. Retry logic : réessayer 3 fois au démarrage
    max_retries = 3
    retry_count = 0
    startup_delay = 1  # secondes

    while retry_count < max_retries:
        try:
            log.info(f"Tentative de démarrage {retry_count + 1}/{max_retries}...")
            _watcher_instance = file_watcher.start_watching()
            log.info("Service de surveillance arrêté proprement.")
            break

        except KeyboardInterrupt:
            log.info("Arrêt demandé par l'utilisateur.")
            break
        except Exception as e:
            retry_count += 1
            if retry_count < max_retries:
                log.warning(f"Erreur au démarrage: {e}. Nouvelle tentative dans {startup_delay}s...")
                import time
                time.sleep(startup_delay)
                startup_delay = min(startup_delay * 2, 10)  # Backoff exponentiel max 10s
            else:
                log.critical(f"Impossible de démarrer après {max_retries} tentatives. Erreur: {e}", exc_info=True)
                sys.exit(1)

if __name__ == "__main__":
    main()

