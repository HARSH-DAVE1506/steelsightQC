import uvicorn
from qc.config import cfg

if __name__ == "__main__":
    uvicorn.run("qc.app:app", host=cfg["server"]["host"], port=cfg["server"]["port"], workers=1, access_log=False,
                timeout_graceful_shutdown=3)
