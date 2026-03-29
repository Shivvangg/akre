import json
from datetime import datetime, timezone
from pathlib import Path

from core.logging.logger import get_logger
from schemas.enums import ConfidenceLevel

logger = get_logger(__name__)
LOG_FILE = Path("query_logs.jsonl")

def log_query(
    request_id: str, 
    query: str, 
    tradition: str | None, 
    confidence: ConfidenceLevel, 
    latency_ms: int, 
    snippets_count: int
):
    """Simple DB-free query logging to local JSONL file."""
    
    # Exact strict logic mapping result success vs fixed fallback boundaries
    result_status = "fallback" if confidence == ConfidenceLevel.NOT_FOUND else "success"
        
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "request_id": request_id,
        "query": query,
        "tradition": tradition,
        "result_status": result_status,
        "confidence": confidence.value,  # Typecast enum explicitly into parsed mapping
        "latency_ms": latency_ms,
        "snippets_count": snippets_count
    }
    
    logger.info(f"Query Processed: {record['result_status'].upper()} | Latency: {latency_ms}ms | ID: {request_id}")
    
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
    except Exception as e:
        logger.error(f"Failed to write to query log file: {e}")
