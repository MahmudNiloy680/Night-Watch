from fastapi import FastAPI

from night_watch.api.decide import router as decide_router

app = FastAPI(title="Night Watch", version="1.0.0")

app.include_router(decide_router)
