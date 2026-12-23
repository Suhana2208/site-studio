"""Run with: python -m app"""

import uvicorn

from app import config

if __name__ == "__main__":
    print(f"Open http://localhost:{config.PORT}")
    uvicorn.run("app.main:app", host=config.HOST, port=config.PORT, log_level="warning")
