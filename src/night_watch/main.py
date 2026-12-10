from fastapi import FastAPI

app = FastAPI(title="Night Watch", version="0.1.0")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/decide")
async def decide() -> dict[str, str]:
    # Temporary bootstrap response. Replace when request models and the
    # event-processing pipeline are implemented. Do not deploy this stub.
    return {"error": "NOT_IMPLEMENTED"}
