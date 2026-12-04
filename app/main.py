"""Support automation API."""

from fastapi import FastAPI

app = FastAPI(title="Multi-Agent Support Automation")


@app.get("/healthz")
def healthz():
    return {"status": "ok"}
