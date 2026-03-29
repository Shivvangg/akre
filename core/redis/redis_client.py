import redis
from core.config.settings import settings

def get_redis_client() -> redis.Redis:
    \"\"\"
    Initialize and return a reusable Redis client based on the environment configuration.
    \"\"\"
    return redis.from_url(
        settings.REDIS_URL,
        decode_responses=True # Ensure strings are returned instead of bytes
    )

# Global client
redis_client = get_redis_client()
