#!/usr/bin/env bash

# Script to run the Celery worker

echo "Starting Celery worker..."
celery -A workers.celery_app worker --loglevel=info
