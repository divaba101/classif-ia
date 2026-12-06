import json
import logging
import os
import psutil
import subprocess
import time
import sys
import secrets
from urllib.parse import urlsplit
from src import config as config_module
from functools import wraps
from threading import Lock

from flask import Flask, jsonify, render_template, request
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
 # Pas de CORS inter-origine par défaut

# P3.3: Documentation API avec Swagger
swagger = Swagger(app)

# Clé secrète pour les sessions, nécessaire pour Socket.IO
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY') or secrets.token_hex(32)
# asyn_mode='threading' est robuste pour les tâches de fond comme la lecture de logs
socketio = SocketIO(app, async_mode='threading')

# --- Constantes et état global ---
CONFIG_FILE = config_module.CONFIG_FILE
PID_FILE = 'watcher.pid'
LOG_FILE = 'classify_docs.log'
CORE_SERVICE_MODULE = 'src.main'

# Verrou pour s'assurer que le thread de surveillance des logs n'est démarré qu'une seule fois
thread = None
thread_lock = Lock()

# --- P2.3: Authentification ---

AUTH_USER = os.getenv('APP_USER', '')
AUTH_PASS = os.getenv('APP_PASS', '')

def check_auth(username, password):
    """Vérifie si le nom d'utilisateur et le mot de passe sont corrects."""
    return bool(AUTH_USER and AUTH_PASS and username and password) and secrets.compare_digest(username, AUTH_USER) and secrets.compare_digest(password, AUTH_PASS)

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        auth = request.authorization
        if not auth or not check_auth(auth.username, auth.password):
            return jsonify({"error": "Authentification requise"}), 401, {'WWW-Authenticate': 'Basic realm="Login Required"'}
        if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
            if request.headers.get('X-Classif-IA') != '1':
                return jsonify({'error': 'En-tête CSRF requis'}), 403
            origin = request.headers.get('Origin')
            if origin and urlsplit(origin).netloc != request.host:
                return jsonify({'error': 'Origine interdite'}), 403
        return f(*args, **kwargs)
    return decorated

# --- Fonctions utilitaires pour le service ---

service_lock = Lock()

def get_service_process():
    try:
        with open(PID_FILE, encoding='utf-8') as f:
            identity = json.load(f)
        if not isinstance(identity, dict):
            return None
        process = psutil.Process(identity['pid'])
        if abs(process.create_time() - identity['created']) > 0.01 or not process.is_running() or process.status() == psutil.STATUS_ZOMBIE:
            return None
        return process
    except (OSError, ValueError, TypeError, KeyError, psutil.Error):
        return None

def get_pid_from_file():
    process = get_service_process()
    return process.pid if process else None

def is_service_running():
    return get_service_process() is not None

# --- Tâche de fond pour la surveillance des logs ---

def log_watcher_thread():
    """
    Surveille le fichier de log et envoie les nouvelles lignes aux clients via WebSocket.
    """
    logging.info("Démarrage du thread de surveillance des logs...")
    # Attend que le fichier de log soit créé s'il n'existe pas
    while not os.path.exists(LOG_FILE):
        time.sleep(1)

    # Reopen after log rotation or truncation so the UI continues to receive logs.
    while True:
        try:
            with open(LOG_FILE, 'r', encoding='utf-8') as f:
                f.seek(0, 2)
                identity = os.fstat(f.fileno()).st_ino
                while os.path.exists(LOG_FILE) and os.stat(LOG_FILE).st_ino == identity:
                    if os.path.getsize(LOG_FILE) < f.tell():
                        f.seek(0)
                    line = f.readline()
                    if line:
                        socketio.emit('new_log_line', {'log': line.strip()})
                    else:
                        socketio.sleep(0.1)
        except OSError:
            socketio.sleep(1)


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
    new_config = request.get_json(silent=True)
    if not isinstance(new_config, dict) or not new_config:
        return jsonify({"error": "Aucune donnée de configuration reçue."}), 400
    try:
        try:
            with open(CONFIG_FILE, encoding='utf-8') as f:
                existing = json.load(f)
        except FileNotFoundError:
            existing = {}
        existing.update(new_config)
        config_module.CONFIG_FILE = CONFIG_FILE
        config_module.save_config(existing)
        logging.info("Configuration sauvegardée avec succès.")
        return jsonify({"message": "Configuration sauvegardée avec succès."})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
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
    with service_lock:
        if is_service_running():
            return jsonify({"error": "Le service est déjà en cours d'exécution."}), 409
        try:
            process = subprocess.Popen([sys.executable, '-m', CORE_SERVICE_MODULE])
            identity = {'pid': process.pid, 'created': psutil.Process(process.pid).create_time()}
            with open(PID_FILE, 'w', encoding='utf-8') as f:
                json.dump(identity, f)
            return jsonify({"status": "starting", "pid": process.pid})
        except Exception as e:
            logging.exception('Erreur au démarrage')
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
    with service_lock:
        parent = get_service_process()
        if not parent:
            return jsonify({"error": "Le service n'est pas en cours d'exécution."}), 404
        try:
            parent.terminate()
            # The watcher drains its own workers before exiting.
            parent.wait(timeout=10)
        except psutil.TimeoutExpired:
            return jsonify({"error": "Arrêt en cours : des traitements sont encore actifs."}), 409
        except psutil.NoSuchProcess:
            pass
        except psutil.Error as e:
            return jsonify({"error": str(e)}), 500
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
        path = os.path.relpath(root, target_dir)
        if path == '.':
            path = ''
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
def handle_connect(auth=None):
    """
    Gère la connexion d'un nouveau client WebSocket.
    Démarre le thread de surveillance des logs si ce n'est pas déjà fait.
    """
    credentials = request.authorization
    if not credentials or not check_auth(credentials.username, credentials.password):
        return False
    global thread
    with thread_lock:
        if thread is None:
            thread = socketio.start_background_task(log_watcher_thread)
    logging.info("Client connecté à WebSocket.")
    # Envoyer un message de bienvenue ou de statut initial si nécessaire
    socketio.emit('connection_status', {'message': 'Connecté au serveur de logs.'})


# --- Point d'entrée principal ---

if __name__ == '__main__':
    if not AUTH_USER or not AUTH_PASS or (AUTH_USER == 'admin' and AUTH_PASS == 'admin'):
        raise SystemExit('Définissez APP_USER et APP_PASS avec des identifiants non triviaux.')
    host = os.getenv('APP_HOST', '127.0.0.1')
    logging.info('Démarrage du serveur sur %s:5500', host)
    # Utilise socketio.run pour démarrer le serveur, ce qui est correct pour Flask-SocketIO
    # allow_unsafe_werkzeug=True est nécessaire pour les versions récentes avec le mode 'threading'
    socketio.run(app, host=host, port=5500, debug=False, allow_unsafe_werkzeug=True)
