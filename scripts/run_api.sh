#!/usr/bin/env bash

# Script to run the FastAPI development server

echo "Starting FastAPI server..."
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
