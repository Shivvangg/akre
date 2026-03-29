"""Integration tests for Phase 1 hardened query pipeline."""
import pytest
from fastapi.testclient import TestClient
from backend.main import app

client = TestClient(app)

def test_query_pipeline_integration():
    # 1. Exact blank query rejection
    # FIX 1: Robustly verify status code and field target without relying on hardcoded phrasing
    resp = client.post("/api/v1/query", json={"query": "    "})
    assert resp.status_code == 422
    data = resp.json()
    assert "detail" in data
    assert any("query" in err.get("loc", []) for err in data["detail"])
    
    # 2. Successful query with strong match (tokens overlap exactly)
    resp = client.post("/api/v1/query", json={"query": "Saturn placed in the 7th house indicates"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["confidence"] == "high"
    assert "Found" in data["answer"]
    assert len(data["sources"]) > 0
    # ensure it didn't overmatch (i.e., top 3 cap is respected)
    assert len(data["sources"]) <= 3

    # 3. Successful query with tradition filter
    # "Saturn 7th house" matches exactly BPHS and Tetrabiblos (score 1.0). 
    # With FIX 2, Phala Deepika (only matches 'house' -> score 0.33) is cleanly dropped.
    resp_all = client.post("/api/v1/query", json={"query": "Saturn 7th house"})
    assert len(resp_all.json()["sources"]) == 2
    titles = [s["title"] for s in resp_all.json()["sources"]]
    assert "Brihat Parasara Hora Shastra" in titles
    assert "Tetrabiblos" in titles
    
    resp_filtered = client.post("/api/v1/query", json={"query": "Saturn 7th house", "tradition": "vedic"})
    filtered_data = resp_filtered.json()
    assert len(filtered_data["sources"]) >= 1
    assert filtered_data["sources"][0]["title"] == "Brihat Parasara Hora Shastra"

    # 4. Weak but valid match (score threshold kept)
    # 2 meaningful terms, 1 matches ("career" matches, "farming" does not) -> Score 0.50 => medium confidence
    resp = client.post("/api/v1/query", json={"query": "career farming"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["confidence"] == "medium"
    assert "Mars" in data["sources"][0]["text_preview"]

    # 4b. Noisy query rejection (FIX 2 explicitly)
    # 3 terms, 1 matches ("career" matches, but "farming" and "baking" do not) -> Score 0.33 => dropped!
    resp_noisy = client.post("/api/v1/query", json={"query": "career farming baking"})
    assert resp_noisy.json()["confidence"] == "not_found"

    # 5. No-match fallback
    resp = client.post("/api/v1/query", json={"query": "quantum physics strings"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["confidence"] == "not_found"
    assert data["answer"] == "I could not find an answer to that question in the current knowledge base."
    assert len(data["sources"]) == 0

    # 6. Retriever does not overmatch via substring accident
    # "art" should NOT match "martial"
    resp = client.post("/api/v1/query", json={"query": "art"})
    assert resp.status_code == 200
    # Expect not_found because 'art' is not a standalone token in "martial arts"
    assert resp.json()["confidence"] == "not_found"

def test_logger_writes_record(tmp_path):
    import json
    # Use a temporary log file for the test
    from core.logging import query_logger
    original_log_file = query_logger.LOG_FILE
    query_logger.LOG_FILE = tmp_path / "test_logs.jsonl"
    
    try:
        # Trigger a success
        client.post("/api/v1/query", json={"query": "Saturn 7th house"})
        # Trigger a fallback
        client.post("/api/v1/query", json={"query": "aliens"})
        
        with open(query_logger.LOG_FILE, "r") as f:
            lines = f.readlines()
            
        assert len(lines) == 2
        log1 = json.loads(lines[0])
        log2 = json.loads(lines[1])
        
        assert log1["result_status"] == "success"
        assert log1["confidence"] in ["high", "medium", "low"]
        
        assert log2["result_status"] == "fallback"
        assert log2["confidence"] == "not_found"
    finally:
        query_logger.LOG_FILE = original_log_file
