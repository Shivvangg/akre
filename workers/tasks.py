from workers.celery_app import celery_app
from core.logging.logger import get_logger

logger = get_logger(__name__)

@celery_app.task(name='workers.tasks.example_task')
def example_task(msg: str):
    \"\"\"
    Placeholder Celery task.
    \"\"\"
    logger.info(f"Executing example_task with message: {msg}")
    return {"status": "success", "message": msg}
