document.addEventListener('DOMContentLoaded', () => {
    // --- Références aux éléments du DOM ---
    const statusBadge = document.getElementById('service-status-badge');
    const pidDisplay = document.getElementById('service-pid');
    const startBtn = document.getElementById('start-btn');
    const stopBtn = document.getElementById('stop-btn');
    const logContent = document.getElementById('log-content');
    const logContainer = document.getElementById('log-container');
    const configForm = document.getElementById('config-form');
    const configMessage = document.getElementById('config-message');
    const refreshExplorerBtn = document.getElementById('refresh-explorer-btn');
    const fileExplorer = document.getElementById('file-explorer');
    const logOverlay = document.getElementById('log-overlay'); // L'overlay de chargement

    // --- Fonctions de mise à jour de l'UI ---
    function updateServiceStatusUI(status, pid) {
        // Logique pour gérer les états de transition et finaux
        switch (status) {
            case 'running':
                statusBadge.textContent = 'Démarré';
                statusBadge.className = 'badge bg-success';
                pidDisplay.textContent = `(PID: ${pid})`;
                startBtn.disabled = true;
                stopBtn.disabled = false;
                break;
            case 'stopped':
                statusBadge.textContent = 'Arrêté';
                statusBadge.className = 'badge bg-danger';
                pidDisplay.textContent = '';
                startBtn.disabled = false;
                stopBtn.disabled = true;
                logOverlay.classList.add('d-none'); // S'assurer que l'overlay est masqué
                break;
            case 'starting':
            case 'stopping':
                // Affiche un spinner dans le badge de statut
                statusBadge.innerHTML = '<span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span>';
                statusBadge.className = 'badge bg-secondary';
                pidDisplay.textContent = (status === 'starting' ? 'Démarrage...' : 'Arrêt...');
                startBtn.disabled = true;
                stopBtn.disabled = true;
                break;
            default:
                statusBadge.textContent = 'INDÉTERMINÉ';
                statusBadge.className = 'badge bg-secondary';
                startBtn.disabled = true;
                stopBtn.disabled = true;
        }
    }
    
    function appendLog(message) {
        // Ajoute simplement le message au contenu du log
        // Les messages contenant du HTML (comme les spans pour la couleur) seront interprétés.
        const line = document.createElement('div');
        line.textContent = message;
        logContent.appendChild(line);
        while (logContent.childNodes.length > 1000) logContent.removeChild(logContent.firstChild);
        logContainer.scrollTop = logContainer.scrollHeight; // Auto-scroll
    }

    // --- Fonctions d'API ---
    async function fetchApi(endpoint, options = {}) {
        try {
            if (options.method && options.method !== 'GET') {
                options.headers = { ...options.headers, 'X-Classif-IA': '1' };
            }
            const response = await fetch(endpoint, options);
            if (!response.ok) {
                const errorData = await response.json();
                throw new Error(errorData.error || `HTTP error! status: ${response.status}`);
            }
            // Gère le cas où la réponse est vide (ex: POST qui ne retourne rien)
            const text = await response.text();
            return text ? JSON.parse(text) : {};
        } catch (error) {
            console.error(`Error with endpoint ${endpoint}:`, error);
            appendLog(`ERREUR API: ${error.message}`);
        }
    }

    async function fetchServiceStatus() {
        const data = await fetchApi('/api/service/status');
        if (data) {
            updateServiceStatusUI(data.status, data.pid);
            // Si le service est arrêté OU déjà démarré, on s'assure que l'overlay est caché
            // Cela corrige le bug où le spinner reste bloqué si le message de log est manqué
            if (data.status === 'stopped' || data.status === 'running') {
                logOverlay.classList.add('d-none');
            }
        }
    }

    async function fetchConfig() {
        const data = await fetchApi('/api/config');
        if (data) {
            document.getElementById('source_directory').value = data.source_directory || '';
            document.getElementById('target_directory').value = data.target_directory || '';
            document.getElementById('categories').value = data.categories ? data.categories.join('\n') : '';
            document.getElementById('max_file_size_mb').value = data.max_file_size_mb ?? 100;
            document.getElementById('excluded_extensions').value = (data.excluded_extensions ?? ['.tmp', '.crdownload', '.part', '.lock']).join(', ');
            document.getElementById('dry_run').checked = data.dry_run ?? false;
            document.getElementById('other_category_name').value = data.other_category_name || 'autre';
        }
    }

    async function saveConfig(event) {
        event.preventDefault();
        const newConfig = {
            source_directory: document.getElementById('source_directory').value,
            target_directory: document.getElementById('target_directory').value,
            categories: document.getElementById('categories').value.split('\n').map(c => c.trim()).filter(Boolean),
            max_file_size_mb: Number(document.getElementById('max_file_size_mb').value),
            excluded_extensions: document.getElementById('excluded_extensions').value.split(',').map(x => x.trim()).filter(Boolean),
            dry_run: document.getElementById('dry_run').checked,
            other_category_name: document.getElementById('other_category_name').value,
        };

        const data = await fetchApi('/api/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(newConfig)
        });

        if (data) {
            configMessage.className = 'alert alert-warning';
            configMessage.innerHTML = `<strong>Succès !</strong> Configuration sauvegardée. <br>Veuillez <strong>redémarrer le service</strong> pour appliquer les changements.`;
        } else {
            configMessage.className = 'alert alert-danger';
            configMessage.textContent = 'Erreur lors de la sauvegarde.';
        }
    }
    
    function buildFileTree(node, prefix = '') {
        let treeString = '';
        const entries = Object.keys(node).filter(key => key !== '_files');
        
        entries.forEach((entry, index) => {
            const isLast = index === entries.length - 1 && (!node[entry]['_files'] || node[entry]['_files'].length === 0);
            treeString += `${prefix}${isLast ? '└── ' : '├── '}${entry}/\n`;
            treeString += buildFileTree(node[entry], `${prefix}${isLast ? '    ' : '│   '}`);
        });

        if (node._files) {
            node._files.forEach((file, index) => {
                const isLast = index === node._files.length - 1;
                treeString += `${prefix}${isLast ? '└── ' : '├── '}${file}\n`;
            });
        }
        return treeString;
    }

    async function fetchFileTree() {
        fileExplorer.textContent = 'Rafraîchissement...';
        const data = await fetchApi('/api/browse_classified');
        if (data) {
             if (data.error) {
                fileExplorer.textContent = `Erreur: ${data.error}`;
             } else if (Object.keys(data).length > 0 && Object.keys(data).some(k => k !=='_files')) {
                fileExplorer.textContent = buildFileTree(data);
             } else {
                fileExplorer.textContent = 'Aucun fichier classé trouvé ou le dossier cible est vide.';
             }
        } else {
            fileExplorer.textContent = 'Impossible de charger l\'arborescence des fichiers.';
        }
    }

    // --- Connexion WebSocket ---
    const socket = io();
    socket.on('connect', () => {
        appendLog('Connecté au serveur en temps réel.');
    });

    socket.on('new_log_line', (data) => {
        appendLog(data.log);
        // On écoute le nouveau message "SERVICE IS READY" au lieu de l'ancien.
        if (data.log.includes("SERVICE IS READY")) {
            logOverlay.classList.add('d-none'); // On masque l'overlay
            fetchServiceStatus(); // On met à jour le statut final vers "Démarré"
        }
    });

    socket.on('connection_status', (data) => {
         appendLog(data.message);
    });

    // --- Initialisation des Écouteurs d'Événements ---
    startBtn.addEventListener('click', async () => {
        // Affiche les spinners IMMÉDIATEMENT pour un retour instantané
        updateServiceStatusUI('starting');
        logOverlay.classList.remove('d-none'); 
        
        await fetchApi('/api/service/start', { method: 'POST' });
        setTimeout(fetchServiceStatus, 1000);
        // Pas besoin de rafraîchir le statut ici, on attend le log de confirmation via WebSocket.
    });

    stopBtn.addEventListener('click', async () => {
        // Affiche le spinner d'arrêt
        updateServiceStatusUI('stopping');
        
        await fetchApi('/api/service/stop', { method: 'POST' });
        // On attend une seconde avant de rafraîchir pour laisser le temps au processus de se terminer.
        setTimeout(fetchServiceStatus, 1000); 
    });
    
    configForm.addEventListener('submit', saveConfig);
    refreshExplorerBtn.addEventListener('click', fetchFileTree);
    
    // --- Chargement initial des données de la page ---
    fetchServiceStatus();
    fetchConfig();
    fetchFileTree();
});
