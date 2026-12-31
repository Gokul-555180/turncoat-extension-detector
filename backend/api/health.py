from backend import config
from backend.api import api


@api.get("/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "name": config.APP_NAME,
        "version": config.APP_VERSION,
    }
