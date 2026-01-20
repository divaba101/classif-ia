import json
import logging
import os
import psutil
import subprocess
import time
from functools import wraps
from threading import Lock

from flask import Flask, jsonify, render_template, request
from flask_cors import CORS
from flask_socketio import SocketIO
from flasgger import Swagger
from dotenv import load_dotenv

# --- Configuration de base ---
# Configuration du logging pour le serveur Flask lui-même
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - [FLASK] - %(message)s')

# Initialisation de l'application Flask et de Socket.IO
app = Flask(__name__)

# P2.3: Chargement des variables d'environnement et Sécurité
load_dotenv()
CORS(app) # Active CORS

# P3.3: Documentation API avec Swagger
swagger = Swagger(app)

# Clé secrète pour les sessions, nécessaire pour Socket.IO
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'secret_key_for_classif_ia_default')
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

# --- P2.3: Authentification ---

AUTH_USER = os.getenv('APP_USER', 'admin')
AUTH_PASS = os.getenv('APP_PASS', 'admin')

def check_auth(username, password):
    """Vérifie si le nom d'utilisateur et le mot de passe sont corrects."""
    return username == AUTH_USER and password == AUTH_PASS

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        auth = request.authorization
        if not auth or not check_auth(auth.username, auth.password):
            return jsonify({"error": "Authentification requise"}), 401, {'WWW-Authenticate': 'Basic realm="Login Required"'}
        return f(*args, **kwargs)
    return decorated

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
@login_required
def index():
    """Sert la page principale de l'interface utilisateur."""
    return render_template('index.html')

@app.route('/api/config', methods=['GET'])
@login_required
def get_config():
    """
    Retourne la configuration actuelle depuis config.json.
    ---
    tags:
      - Configuration
    responses:
      200:
        description: Configuration JSON actuelle
      404:
        description: Fichier de configuration non trouvé
      500:
        description: Erreur de format JSON
    """
    try:
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            config_data = json.load(f)
        return jsonify(config_data)
    except FileNotFoundError:
        return jsonify({"error": "Le fichier de configuration n'a pas été trouvé."}), 404
    except json.JSONDecodeError:
        return jsonify({"error": "Erreur de format dans le fichier de configuration."}), 500

@app.route('/api/config', methods=['POST'])
@login_required
def save_config():
    """
    Sauvegarde la nouvelle configuration dans config.json.
    ---
    tags:
      - Configuration
    parameters:
      - name: body
        in: body
        required: true
        schema:
          type: object
    responses:
      200:
        description: Configuration sauvegardée
      400:
        description: Données manquantes
      500:
        description: Erreur serveur
    """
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
@login_required
def service_status():
    """
    Vérifie et retourne le statut du moteur (running/stopped).
    ---
    tags:
      - Service
    responses:
      200:
        description: Statut du service et PID
    """
    if is_service_running():
        return jsonify({"status": "running", "pid": get_pid_from_file()})
    else:
        return jsonify({"status": "stopped", "pid": None})

@app.route('/api/service/start', methods=['POST'])
@login_required
def start_service():
    """
    Démarre le moteur de classification en tant que processus séparé.
    ---
    tags:
      - Service
    responses:
      200:
        description: Service démarré
      409:
        description: Service déjà en cours d'exécution
      500:
        description: Erreur au démarrage
    """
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
@login_required
def stop_service():
    """
    Arrête le moteur de classification et tous ses processus enfants.
    ---
    tags:
      - Service
    responses:
      200:
        description: Service arrêté
      404:
        description: Service non trouvé ou déjà arrêté
      500:
        description: Erreur à l'arrêt
    """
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
@login_required
def browse_classified():
    """
    Parcourt le dossier cible et retourne son arborescence en JSON.
    ---
    tags:
      - Files
    responses:
      200:
        description: Arborescence des fichiers classés
      404:
        description: Dossier cible invalide
      500:
        description: Erreur de configuration
    """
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
    logging.info(f"🔐 Authentification requise : User='{AUTH_USER}', Password='{AUTH_PASS}'")
    # Utilise socketio.run pour démarrer le serveur, ce qui est correct pour Flask-SocketIO
    # allow_unsafe_werkzeug=True est nécessaire pour les versions récentes avec le mode 'threading'
    socketio.run(app, host='0.0.0.0', port=5500, debug=False, allow_unsafe_werkzeug=True)
