#!/bin/bash
# Script pour lancer le worker Celery
# P1.2 - Queue asynchrone

set -e

echo "🚀 Démarrage du Celery Worker..."

# Vérifier que Redis est disponible
echo "📊 Vérification de Redis..."
if ! command -v redis-cli &> /dev/null; then
    echo "❌ redis-cli non trouvé. Assurez-vous que Redis est installé."
    exit 1
fi

# Tester la connexion Redis
redis-cli ping &>/dev/null || {
    echo "❌ Redis non accessible. Démarrez Redis d'abord:"
    echo "   redis-server"
    exit 1
}

echo "✓ Redis disponible"

# Lancer le worker Celery
export CELERY_BROKER_URL=${REDIS_URL:-redis://localhost:6379/0}
export CELERY_RESULT_BACKEND=${REDIS_URL:-redis://localhost:6379/0}

echo "📢 Lancement du worker Celery..."
celery -A celery_config worker \
    --loglevel=info \
    --concurrency=2 \
    --queues=default,classify \
    --time-limit=600 \
    --soft-time-limit=300
