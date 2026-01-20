#!/bin/bash
# Script complet pour démarrer tous les services
# classif-ia avec optimisations P1 implémentées

set -e

echo "
╔════════════════════════════════════════════════════════════╗
║  🚀 CLASSIF-IA - Démarrage complet (P1 optimisé)          ║
║  Redis + Celery Worker + Flask Server                     ║
╚════════════════════════════════════════════════════════════╝
"

# Couleurs
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

# Chemin du script
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo -e "${YELLOW}📋 Vérifications pré-démarrage...${NC}"

# 1. Vérifier Python
if ! command -v python3 &> /dev/null; then
    echo -e "${RED}❌ Python3 non trouvé${NC}"
    exit 1
fi
echo -e "${GREEN}✓ Python3 trouvé${NC}"

# 2. Vérifier Redis
if ! command -v redis-cli &> /dev/null; then
    echo -e "${RED}❌ Redis-cli non trouvé. Installez Redis:${NC}"
    echo "   sudo apt-get install redis-server"
    exit 1
fi
echo -e "${GREEN}✓ Redis-cli trouvé${NC}"

# 3. Tester Redis connexion
if ! redis-cli ping &>/dev/null; then
    echo -e "${YELLOW}⚠️  Redis non accessible. Tentative de lancement...${NC}"
    redis-server --daemonize yes --logfile /tmp/redis.log
    sleep 2
    if ! redis-cli ping &>/dev/null; then
        echo -e "${RED}❌ Redis n'a pas pu démarrer${NC}"
        exit 1
    fi
fi
echo -e "${GREEN}✓ Redis opérationnel${NC}"

# 4. Vérifier dépendances Python
echo -e "${YELLOW}📦 Vérification des dépendances Python...${NC}"
if ! python3 -c "import celery" 2>/dev/null; then
    echo -e "${YELLOW}📥 Installation des dépendances...${NC}"
    pip install -r requirements.txt --quiet
fi
echo -e "${GREEN}✓ Dépendances OK${NC}"

echo ""
echo -e "${YELLOW}🔧 Configuration environment...${NC}"

# Variables d'environnement
export REDIS_URL="redis://localhost:6379/0"
export CELERY_BROKER_URL="$REDIS_URL"
export CELERY_RESULT_BACKEND="$REDIS_URL"
export FLASK_ENV="development"

echo -e "${GREEN}✓ Configuration appliquée${NC}"
echo ""

# PID file for cleanup
PID_FILE="/tmp/classif-ia.pids"
> $PID_FILE

# Fonction de nettoyage
cleanup() {
    echo ""
    echo -e "${YELLOW}🛑 Arrêt des services...${NC}"
    
    if [ -f $PID_FILE ]; then
        while IFS= read -r pid; do
            if [ ! -z "$pid" ] && kill -0 "$pid" 2>/dev/null; then
                echo "  Arrêt du processus $pid..."
                kill "$pid"
            fi
        done < $PID_FILE
    fi
    
    echo -e "${GREEN}✓ Services arrêtés${NC}"
}

trap cleanup EXIT

# Démarrage des services
echo "════════════════════════════════════════════════════════════"
echo -e "${GREEN}Démarrage des services...${NC}"
echo "════════════════════════════════════════════════════════════"
echo ""

# 1. Celery Worker
echo -e "${YELLOW}1️⃣  Démarrage Celery Worker...${NC}"
celery -A celery_config worker \
    --loglevel=info \
    --concurrency=2 \
    --queues=default,classify \
    --logfile=/tmp/celery-worker.log \
    --pidfile=/tmp/celery-worker.pid \
    --detach

sleep 1
CELERY_PID=$(cat /tmp/celery-worker.pid 2>/dev/null)
if [ ! -z "$CELERY_PID" ]; then
    echo "$CELERY_PID" >> $PID_FILE
    echo -e "${GREEN}✓ Celery Worker (PID: $CELERY_PID)${NC}"
else
    echo -e "${RED}❌ Celery Worker failed to start${NC}"
    exit 1
fi

echo ""

# 2. Flask App
echo -e "${YELLOW}2️⃣  Démarrage Flask Server...${NC}"
python3 app.py &
FLASK_PID=$!
echo "$FLASK_PID" >> $PID_FILE
echo -e "${GREEN}✓ Flask Server (PID: $FLASK_PID)${NC}"

# Attendre le démarrage Flask
sleep 2

echo ""
echo "════════════════════════════════════════════════════════════"
echo -e "${GREEN}🎉 Tous les services sont opérationnels!${NC}"
echo "════════════════════════════════════════════════════════════"
echo ""
echo -e "${YELLOW}📍 Accès:${NC}"
echo "   🌐 Interface web    : http://localhost:5000"
echo "   📊 Monitoring Celery: celery -A celery_config inspect active"
echo "   📈 Flower (optionnel): celery -A celery_config flower"
echo "   💾 Redis CLI        : redis-cli"
echo ""
echo -e "${YELLOW}📋 Logs:${NC}"
echo "   Flask    : Sortie stdout ci-dessus"
echo "   Celery   : tail -f /tmp/celery-worker.log"
echo "   Redis    : tail -f /tmp/redis.log"
echo ""
echo -e "${YELLOW}⌨️  Commandes utiles:${NC}"
echo "   # Voir les tasks Celery en cours"
echo "   celery -A celery_config inspect active"
echo ""
echo "   # Voir les résultats en Redis"
echo "   redis-cli KEYS \"*\""
echo ""
echo "   # Arrêter tous les workers"
echo "   pkill -f \"celery.*worker\""
echo ""
echo -e "${YELLOW}🛑 Appuyez sur Ctrl+C pour arrêter tous les services${NC}"
echo ""

# Garder le script actif
wait
