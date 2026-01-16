# src/config.py
import json
import logging

CONFIG_FILE = 'config.json'

def load_config():
    """
    Charge et retourne la configuration depuis le fichier config.json.
    """
    log = logging.getLogger(__name__)
    try:
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            config_data = json.load(f)
            log.info("Configuration chargée avec succès.")
            return config_data
    except FileNotFoundError:
        log.error(f"Erreur critique: Le fichier de configuration '{CONFIG_FILE}' est introuvable.")
        raise
    except json.JSONDecodeError:
        log.error(f"Erreur critique: Le fichier de configuration '{CONFIG_FILE}' est mal formaté.")
        raise
