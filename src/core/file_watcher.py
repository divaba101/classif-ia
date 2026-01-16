import logging
import os
import threading
import time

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
    thread = threading.Thread(target=_process_and_release, args=(file_path,))
    thread.start()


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
            _schedule_processing(event.src_path)

# --- Main Public Function ---

def start_watching():
    """
    The main entry point for the file watcher service.
    It performs an initial scan and then starts real-time monitoring.
    """
    log = logging.getLogger(__name__)
    
    # Load configuration to get the directory to watch.
    try:
        app_config = config.load_config()
        source_directory = app_config.get("source_directory")
    except FileNotFoundError:
        log.critical("Configuration file not found. Cannot start watcher. Exiting.")
        return
    except KeyError:
        log.critical("'source_directory' not found in config.json. Cannot start watcher. Exiting.")
        return

    if not os.path.isdir(source_directory):
        log.critical(f"The configured source directory '{source_directory}' does not exist or is not a directory. Exiting.")
        return

    log.info(f"Starting watcher for source directory: '{source_directory}'")

    # --- 1. Initial Scan (as per specification RG-07) ---
    log.info("--- Starting initial scan of existing files... ---")
    try:
        with os.scandir(source_directory) as it:
            for entry in it:
                if entry.is_file():
                    log.info(f"Initial scan found: '{entry.path}'")
                    _schedule_processing(entry.path)
    except OSError as e:
        log.error(f"Error during initial scan of '{source_directory}': {e}")
    log.info("--- Initial scan complete. ---")

    # --- 2. Start Real-time Monitoring ---
    event_handler = NewFileHandler()
    observer = Observer()
    # Watch the directory, but not recursively.
    observer.schedule(event_handler, source_directory, recursive=False)
    observer.start()
    log.info("Real-time monitoring has started. Waiting for new files...")

    # --- 3. Keep the Main Thread Alive ---
    # The observer runs in a background thread. This main thread needs to stay
    # alive to keep the process running. We also listen for a shutdown signal.
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        log.warning("Shutdown signal received. Stopping observer...")
        observer.stop()
    
    # Wait for the observer thread to finish.
    observer.join()
    log.info("Observer has stopped. Watcher is shut down.")

