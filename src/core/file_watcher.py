import logging
import os
import threading
import time
import concurrent.futures

from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

# --- Imports from project modules ---
# These are the modules this watcher depends on to function.
from src import config
from src.core import classifier

# --- Module-level state for concurrency control ---

# A lock to ensure that checking and adding to the PROCESSING_FILES set is atomic.
# This is the core of the race condition prevention mechanism.
PROCESSING_LOCK = threading.Lock()

# A set containing the absolute paths of files currently being processed or
# scheduled for processing. This prevents a single file from being processed
# multiple times if detected by watchdog in quick succession.
PROCESSING_FILES = set()

# ThreadPool global pour limiter le nombre de threads simultanés
_THREAD_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=6)
_OBSERVER = None

# --- Vérification de stabilité du fichier ---
def _wait_for_file_stable(file_path, timeout=10, interval=0.5):
    """Attend que la taille du fichier ne change plus (fichier stable/disponible)."""
    start = time.time()
    last_size = -1
    while time.time() - start < timeout:
        try:
            size = os.path.getsize(file_path)
            if size == last_size:
                return True
            last_size = size
        except OSError:
            pass
        time.sleep(interval)
    return False

# --- Private functions for processing logic ---

def _process_and_release(file_path: str):
    """
    The target function for each processing thread. It calls the classifier
    and ensures the file is removed from the processing set in a finally block.

    Args:
        file_path (str): The absolute path to the file to be processed.
    """
    log = logging.getLogger(__name__)
    try:
        if not _wait_for_file_stable(file_path):
            log.error(f"Fichier '{file_path}' instable ou inaccessible après timeout. Abandon.")
            return
        # This is the main call to the business logic.
        log.info(f"Thread {threading.get_ident()}: Starting classification for '{file_path}'.")
        classifier.classify_and_move_file(file_path)
    except Exception as e:
        # Catch any unexpected errors from the classifier itself.
        log.error(f"Thread {threading.get_ident()}: Unhandled exception while processing '{file_path}'. Error: {e}", exc_info=True)
    finally:
        # This block is GUARANTEED to run, even if the classifier fails.
        # This prevents a file from being permanently "locked" in the processing set.
        with PROCESSING_LOCK:
            PROCESSING_FILES.remove(file_path)
        log.info(f"Thread {threading.get_ident()}: Released lock for '{file_path}'.")


def _schedule_processing(file_path: str):
    """
    A thread-safe gatekeeper that decides whether a file should be processed.
    If yes, it adds the file to the processing set and starts a new thread.

    Args:
        file_path (str): The absolute path to the file to consider.
    """
    log = logging.getLogger(__name__)
    
    # Immediately ignore directories
    if os.path.isdir(file_path):
        return

    with PROCESSING_LOCK:
        if file_path in PROCESSING_FILES:
            # This can happen if watchdog fires multiple events for one file creation.
            log.info(f"Ignoring duplicate detection event for '{file_path}'.")
            return
        
        # Add the file to the set to mark it as "being processed".
        PROCESSING_FILES.add(file_path)

    # If we are here, the file is new and not being processed.
    # Start the actual classification in a new, non-blocking thread.
    log.info(f"Scheduling new processing thread for '{file_path}'.")
    _THREAD_POOL.submit(_process_and_release, file_path)


# --- Watchdog Event Handler ---

class NewFileHandler(FileSystemEventHandler):
    """
    Handles file system events from watchdog.
    We only care about the 'on_created' event.
    """
    def __init__(self):
        super().__init__()
        self.log = logging.getLogger(__name__)

    def on_created(self, event):
        """
        Called by watchdog when a file or directory is created.
        """
        if not event.is_directory:
            self.log.info(f"Watchdog detected new file: '{event.src_path}'")
            _schedule_processing(str(event.src_path))

# --- Main Public Function ---

def start_watching():
    """
    The main entry point for the file watcher service.
    It performs an initial scan and then starts real-time monitoring.
    """
    global _OBSERVER
    log = logging.getLogger(__name__)
    
    try:
        app_config = config.load_config()
        source_directory = app_config.get("source_directory")
    except (FileNotFoundError, KeyError):
        log.critical("'source_directory' est invalide ou manquant dans config.json. Le moteur ne peut pas démarrer.")
        return

    if not source_directory or not os.path.isdir(source_directory):
        log.critical(f"Le 'source_directory' configuré ('{source_directory}') est invalide. Le moteur ne démarrera pas.")
        return

    log.info(f"Démarrage de la surveillance du dossier source : '{source_directory}'")

    log.info("--- Démarrage du scan initial des fichiers existants... ---")
    try:
        with os.scandir(source_directory) as it:
            for entry in it:
                if entry.is_file():
                    log.info(f"Scan initial trouvé : '{entry.path}'")
                    _schedule_processing(entry.path)
    except OSError as e:
        log.error(f"Erreur durant le scan initial de '{source_directory}': {e}")
    log.info("--- Scan initial terminé. ---")

    event_handler = NewFileHandler()
    observer = Observer()
    observer.schedule(event_handler, source_directory, recursive=False)
    observer.start()
    _OBSERVER = observer
    log.info("La surveillance en temps réel a commencé. En attente de nouveaux fichiers...")

    # --- NOUVELLE LIGNE ---
    # C'est le nouveau signal "feu vert" pour l'interface utilisateur.
    log.warning("SERVICE IS READY: Le moteur de classification est maintenant opérationnel.")
    # --- FIN DE LA NOUVELLE LIGNE ---

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        log.warning("Signal d'arrêt reçu. Arrêt de l'observateur...")
        observer.stop()
    
    observer.join()
    log.info("L'observateur s'est arrêté. Le service est terminé.")

def stop_watching():
    """Arrête proprement l'observateur et le thread pool."""
    global _OBSERVER
    log = logging.getLogger(__name__)
    if _OBSERVER:
        log.info("Arrêt demandé de l'observateur.")
        _OBSERVER.stop()
        _OBSERVER.join()
        _OBSERVER = None
    _THREAD_POOL.shutdown(wait=True)
    log.info("ThreadPoolExecutor arrêté.")

