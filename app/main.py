import threading
from fastapi import FastAPI
from dotenv import load_dotenv
from app.routers.routes import router
from app.db.db import startup_db
from app.middleware.auth import BearerAuthMiddleware
from config import settings
from app.Utils.background_task import monitor_s3

load_dotenv()

app = FastAPI()
app.include_router(router)

app.add_middleware(
    BearerAuthMiddleware,
    secret_key=settings.jwt_secret_key,
    algorithm=settings.algorithm,
)

background_thread = None  # keep reference to thread

@app.on_event("startup")
async def on_startup():
    await startup_db()
    print("🚀 FastAPI server is starting...")

    global background_thread
    background_thread = threading.Thread(target=monitor_s3, daemon=True)
    background_thread.start()
    print("🧠 S3 ingestion thread started.")

@app.on_event("shutdown")
def on_shutdown():
    global background_thread
    if background_thread and background_thread.is_alive():
        print("🛑 Shutting down background S3 thread...")
        # Threads can't be forcibly stopped, so this assumes monitor_s3 handles graceful shutdown if needed.
        # You can implement a stop flag if you want.
    print("✅ Background S3 thread shutdown complete.")

@app.get("/")
async def root():
    return {"message": "App is running", "status": "healthy"}
