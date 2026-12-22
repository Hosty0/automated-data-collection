from fastapi import FastAPI, HTTPException
from threading import Lock
from .run_pipeline import main
app = FastAPI()
lock = Lock()

@app.post('/run')
def run():
    if not lock.acquire(False):
        raise HTTPException(409, 'Already running')
    try:
        return main('incremental')
    finally:
        lock.release()
