# src/utils/logger_config.py

import logging
import os
from logging.handlers import RotatingFileHandler

# --- NOUVELLE CLASSE POUR FORCER L'ÉCRITURE SUR DISQUE ---
class AutoFlushRotatingFileHandler(RotatingFileHandler):
    """
    A rotating file handler that flushes the buffer after every log record.
    This ensures that logs are written to disk immediately, making them
    visible to other processes (like our web server's log watcher).
    """
    def emit(self, record):
        # Appelle la méthode d'origine pour écrire le log
        super().emit(record)
        # Force l'écriture du tampon sur le disque
        self.flush()

def setup_logging():
    """
    Configures the logging for the entire core service application.
    """
    LOG_FILENAME = 'classify_docs.log'
    LOG_MAX_BYTES = 5 * 1024 * 1024  # 5 MB
    LOG_BACKUP_COUNT = 3

    project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    log_file_path = os.path.join(project_root, LOG_FILENAME)

    log_formatter = logging.Formatter(
        '%(asctime)s - %(levelname)s - [%(name)s] - %(message)s'
    )

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)

    if root_logger.hasHandlers():
        root_logger.handlers.clear()

    # --- Utilisation de notre NOUVEAU gestionnaire ---
    file_handler = AutoFlushRotatingFileHandler(
        log_file_path,
        maxBytes=LOG_MAX_BYTES,
        backupCount=LOG_BACKUP_COUNT,
        encoding='utf-8'
    )
    file_handler.setFormatter(log_formatter)
    file_handler.setLevel(logging.INFO)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(log_formatter)
    console_handler.setLevel(logging.INFO)

    root_logger.addHandler(file_handler)
    root_logger.addHandler(console_handler)

    logging.getLogger(__name__).info(f"Logging configuré avec auto-flush. Les logs seront écrits dans '{log_file_path}'.")

