# Configuration Celery pour queue asynchrone
# P1.2 : Queue asynchrone pour classification

import os
from celery import Celery
from kombu import Exchange, Queue

# Déterminer le broker Redis
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

app = Celery(__name__, broker=REDIS_URL, backend=REDIS_URL, include=["src.tasks"])

# Configuration Celery
app.conf.update(
    # Tâches
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    
    # Queue par défaut
    task_default_queue="default",
    task_queues=(
        Queue("default", Exchange("default"), routing_key="default"),
        Queue("classify", Exchange("classify"), routing_key="classify"),
    ),
    
    # Routage des tâches
    task_routes={
        "src.tasks.classify_document": {"queue": "classify"},
    },
    
    # Retry automatique
    task_autoretry_for=(Exception,),
    task_max_retries=3,
    task_default_retry_delay=60,
    
    # Timeouts
    task_soft_time_limit=300,  # 5 min
    task_time_limit=600,  # 10 min hard limit
    
    # Résultats
    result_expires=3600,  # Garder résultats 1h
    result_backend_transport_options={"master_name": "mymaster"},
)
