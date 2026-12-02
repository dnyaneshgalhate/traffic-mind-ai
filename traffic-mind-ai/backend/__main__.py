"""python -m backend  ->  start the API (and the built dashboard, if frontend/dist exists)."""
import uvicorn

from .app.config import load_settings


def main() -> None:
    s = load_settings()
    uvicorn.run("backend.app.main:app", host=s.host, port=s.port, log_level="info")


if __name__ == "__main__":
    main()
