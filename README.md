# Classif-IA

Classement local de documents textuels par un modèle Ollama, avec interface Flask et surveillance d'un dossier. **L'application déplace les fichiers** : faites une sauvegarde et commencez par une simulation sur des copies.

## Prérequis et installation

- Python 3.11 ou 3.12, Ollama en cours d'exécution et modèle installé : `ollama pull gemma:2b`.
- LibreOffice (`soffice` sur le PATH) uniquement pour les formats `.doc` et `.xls`.
- Redis et Celery sont facultatifs ; le surveillant normal utilise des threads locaux.

```bash
git clone https://github.com/divaba101/classif-ia.git
cd classif-ia
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Définir APP_USER et APP_PASS dans .env (identifiants uniques).
```

Configurer `config.json` :

```json
{
  "source_directory": "/chemin/absolu/entree",
  "target_directory": "/chemin/absolu/classement",
  "categories": ["facture", "contrat", "autre"],
  "other_category_name": "autre",
  "dry_run": true,
  "max_file_size_mb": 100,
  "excluded_extensions": [".tmp", ".crdownload", ".part", ".lock"]
}
```

Créez le dossier d'entrée. La destination ne doit pas être contenue dans l'entrée. Les catégories sont des noms de dossiers simples, sans séparateurs de chemin. `dry_run` simule le classement sans déplacer les fichiers ; passez-le à `false` après vérification. L'interface conserve les options supplémentaires lors de l'enregistrement. Redémarrez le moteur après modification de sa configuration. L'ancien paramètre `confidence_threshold` n'est pas utilisé par Ollama.

## Démarrage et sécurité

```bash
python app.py
# http://127.0.0.1:5500
```

Authentifiez-vous, vérifiez la configuration et démarrez le moteur depuis l'interface. Le serveur écoute uniquement sur localhost par défaut. Pour un accès distant, configurez `APP_HOST` et utilisez un proxy HTTPS correctement sécurisé : Basic Auth **sans TLS expose les identifiants**. Ne l'exposez pas directement sur Internet. `OLLAMA_URL` et `OLLAMA_MODEL` sont configurables dans `.env` ; le contenu des documents est envoyé au serveur Ollama configuré, qui doit donc être digne de confiance. Les requêtes API qui modifient l'état exigent l'en-tête `X-Classif-IA: 1` et des identifiants Basic Auth.

Le moteur surveille uniquement le premier niveau du dossier source. Il traite `.txt`, `.pdf`, `.docx`, `.xlsx`, `.doc` et `.xls`. Les images, les formats non pris en charge et les fichiers exclus ou trop volumineux restent en place. Les PDF numérisés sans texte nécessitent un OCR externe. Si l'extraction ou Ollama échoue, le fichier reste en place ; corrigez le problème puis redémarrez le moteur pour réessayer. Le critère de stabilité basé sur la taille est heuristique : pour les copies longues, privilégiez une écriture temporaire suivie d'un renommage dans le dossier surveillé.

L'historique SQLite est stocké dans `data/classification_history.db`, les logs dans `classify_docs.log` et l'identité du processus dans `watcher.pid`. Ces fichiers locaux peuvent contenir des informations personnelles ; sauvegardez-les et protégez leurs permissions. Les suppressions de fichiers suivis dans Git ne retirent pas les anciennes données de l'historique Git : auditez celui-ci séparément si nécessaire.

## Tests et Celery facultatif

```bash
pip install pytest
python -m pytest -q
```

Les tests utilisent des dossiers temporaires et simulent Ollama. Pour utiliser les tâches Celery indépendamment du surveillant, démarrez Redis puis `./run-celery-worker.sh`. Les tâches `src.tasks.classify_document` et `src.tasks.batch_classify` utilisent la configuration locale ; Redis et le worker doivent avoir accès aux mêmes fichiers. Le surveillant ne soumet pas de tâches Celery.
