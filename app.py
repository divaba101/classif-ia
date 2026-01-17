.import json
import logging
import os
import psutil
import subprocess
import time
from threading import Lock

from flask import Flask, jsonify, render_template, request
from flask_socketio import SocketIO

# --- Configuration de base ---
# Configuration du logging pour le serveur Flask lui-même
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - [FLASK] - %(message)s')

# Initialisation de l'application Flask et de Socket.IO
app = Flask(__name__)
# Clé secrète pour les sessions, nécessaire pour Socket.IO
app.config['SECRET_KEY'] = 'secret_key_for_classif_ia'
# asyn_mode='threading' est robuste pour les tâches de fond comme la lecture de logs
socketio = SocketIO(app, async_mode='threading')

# --- Constantes et état global ---
CONFIG_FILE = 'config.json'
PID_FILE = 'watcher.pid'
LOG_FILE = 'classify_docs.log'
CORE_SERVICE_MODULE = 'src.main'

# Verrou pour s'assurer que le thread de surveillance des logs n'est démarré qu'une seule fois
thread = None
thread_lock = Lock()

# --- Fonctions utilitaires pour le service ---

def get_pid_from_file():
    """Lit le PID depuis le fichier watcher.pid."""
    if os.path.exists(PID_FILE):
        with open(PID_FILE, 'r') as f:
            try:
                return int(f.read().strip())
            except (ValueError, TypeError):
                return None
    return None

def is_service_running():
    """Vérifie si le service du moteur est en cours d'exécution via son PID."""
    pid = get_pid_from_file()
    if pid is None:
        return False
    # Vérifie si un processus avec ce PID existe et si son nom correspond (sécurité supplémentaire)
    try:
        process = psutil.Process(pid)
        # La vérification du nom est optionnelle mais recommandée sur Linux/macOS
        # Sur Windows, la cmdline peut être plus fiable.
        return process.is_running()
    except psutil.NoSuchProcess:
        # Le processus n'existe plus, nettoyons le fichier PID s'il est obsolète
        try:
            os.remove(PID_FILE)
        except OSError:
            pass
        return False

# --- Tâche de fond pour la surveillance des logs ---

def log_watcher_thread():
    """
    Surveille le fichier de log et envoie les nouvelles lignes aux clients via WebSocket.
    """
    logging.info("Démarrage du thread de surveillance des logs...")
    # Attend que le fichier de log soit créé s'il n'existe pas
    while not os.path.exists(LOG_FILE):
        time.sleep(1)

    with open(LOG_FILE, 'r', encoding='utf-8') as f:
        # Se positionne à la fin du fichier
        f.seek(0, 2)
        while True:
            line = f.readline()
            if line:
                # Diffuse la nouvelle ligne à tous les clients connectés
                socketio.emit('new_log_line', {'log': line.strip()})
                logging.debug(f"Log envoyé au client: {line.strip()}")
            # Pause pour ne pas surcharger le CPU
            socketio.sleep(0.1)

# --- Routes de l'application web et de l'API ---

@app.route('/')
def index():
    """Sert la page principale de l'interface utilisateur."""
    return render_template('index.html')

@app.route('/api/config', methods=['GET'])
def get_config():
    """API: Retourne la configuration actuelle depuis config.json."""
    try:
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            config_data = json.load(f)
        return jsonify(config_data)
    except FileNotFoundError:
        return jsonify({"error": "Le fichier de configuration n'a pas été trouvé."}), 404
    except json.JSONDecodeError:
        return jsonify({"error": "Erreur de format dans le fichier de configuration."}), 500

@app.route('/api/config', methods=['POST'])
def save_config():
    """API: Sauvegarde la nouvelle configuration dans config.json."""
    new_config = request.json
    if not new_config:
        return jsonify({"error": "Aucune donnée de configuration reçue."}), 400
    try:
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(new_config, f, indent=4, ensure_ascii=False)
        logging.info("Configuration sauvegardée avec succès.")
        return jsonify({"message": "Configuration sauvegardée avec succès."})
    except Exception as e:
        logging.error(f"Erreur lors de la sauvegarde de la configuration: {e}")
        return jsonify({"error": str(e)}), 500

@app.route('/api/service/status', methods=['GET'])
def service_status():
    """API: Vérifie et retourne le statut du moteur (running/stopped)."""
    if is_service_running():
        return jsonify({"status": "running", "pid": get_pid_from_file()})
    else:
        return jsonify({"status": "stopped", "pid": None})

@app.route('/api/service/start', methods=['POST'])
def start_service():
    """API: Démarre le moteur de classification en tant que processus séparé."""
    if is_service_running():
        return jsonify({"error": "Le service est déjà en cours d'exécution."}), 409

    try:
        # Utilise 'python3 -m src.main' pour lancer le module comme script
        # Popen est non-bloquant
        process = subprocess.Popen(['python3', '-m', CORE_SERVICE_MODULE])

        # Stocke le PID du nouveau processus
        with open(PID_FILE, 'w') as f:
            f.write(str(process.pid))

        logging.info(f"Service démarré avec le PID: {process.pid}")
        return jsonify({"status": "starting", "pid": process.pid})
    except Exception as e:
        logging.error(f"Erreur lors du démarrage du service: {e}")
        return jsonify({"error": str(e)}), 500

@app.route('/api/service/stop', methods=['POST'])
def stop_service():
    """API: Arrête le moteur de classification et tous ses processus enfants."""
    pid = get_pid_from_file()
    if not pid or not is_service_running():
        return jsonify({"error": "Le service n'est pas en cours d'exécution."}), 404

    try:
        parent = psutil.Process(pid)
        # Termine d'abord les processus enfants, puis le parent
        for child in parent.children(recursive=True):
            child.terminate()
        parent.terminate()

        # Attend que les processus se terminent gracieusement
        gone, alive = psutil.wait_procs([parent], timeout=3)
        # Si des processus sont toujours vivants, force leur arrêt
        for p in alive:
            p.kill()

        logging.info(f"Service avec PID {pid} arrêté.")
    except psutil.NoSuchProcess:
        logging.warning(f"Le processus avec PID {pid} n'existait déjà plus lors de la tentative d'arrêt.")
        pass # Le processus est déjà mort, c'est OK
    except Exception as e:
        logging.error(f"Erreur lors de l'arrêt du service: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        # Supprime le fichier PID dans tous les cas
        if os.path.exists(PID_FILE):
            os.remove(PID_FILE)

    return jsonify({"status": "stopped"})

@app.route('/api/browse_classified', methods=['GET'])
def browse_classified():
    """API: Parcourt le dossier cible et retourne son arborescence en JSON."""
    try:
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            target_dir = json.load(f).get("target_directory")
    except (FileNotFoundError, json.JSONDecodeError):
        return jsonify({"error": "Impossible de lire le dossier cible depuis la configuration."}), 500
    
    if not target_dir or not os.path.isdir(target_dir):
        return jsonify({"error": f"Le dossier cible '{target_dir}' est invalide ou non configuré."}), 404

    tree = {}
    for root, dirs, files in os.walk(target_dir):
        # Crée un chemin relatif pour l'utiliser comme clé dans l'objet JSON
        path = root.replace(target_dir, '').lstrip(os.sep)
        path_parts = path.split(os.sep) if path else []

        # Navigue dans l'arborescence 'tree' pour insérer le dossier/fichier
        current_level = tree
        for part in path_parts:
            current_level = current_level.setdefault(part, {})
        
        current_level['_files'] = sorted(files)
        # Supprime les clés de dossiers déjà traités pour ne pas les écraser
        for d in sorted(dirs):
            if d not in current_level:
                current_level[d] = {}
                
    return jsonify(tree)

# --- Gestionnaires d'événements Socket.IO ---

@socketio.on('connect')
def handle_connect():
    """
    Gère la connexion d'un nouveau client WebSocket.
    Démarre le thread de surveillance des logs si ce n'est pas déjà fait.
    """
    global thread
    with thread_lock:
        if thread is None:
            thread = socketio.start_background_task(log_watcher_thread)
    logging.info("Client connecté à WebSocket.")
    # Envoyer un message de bienvenue ou de statut initial si nécessaire
    socketio.emit('connection_status', {'message': 'Connecté au serveur de logs.'})


# --- Point d'entrée principal ---

if __name__ == '__main__':
    logging.info("Démarrage du serveur Flask sur http://0.0.0.0:5500")
    # Utilise socketio.run pour démarrer le serveur, ce qui est correct pour Flask-SocketIO
    # allow_unsafe_werkzeug=True est nécessaire pour les versions récentes avec le mode 'threading'
    socketio.run(app, host='0.0.0.0', port=5500, debug=False, allow_unsafe_werkzeug=True)

