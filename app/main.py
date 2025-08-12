from fastapi import FastAPI
from dotenv import load_dotenv
from app.routers.routes import router
from app.db.db import startup_db
from app.middleware.auth import BearerAuthMiddleware
from config import settings

load_dotenv()

app = FastAPI() # Initialize FastAPI application
app.include_router(router) # Include the main router for the application endpoints

app.add_middleware(
    BearerAuthMiddleware,
    secret_key=settings.jwt_secret_key,
    algorithm=settings.algorithm,
)

@app.on_event("startup")
async def on_startup(): 
    await startup_db() # Initialize the database connection
    print("🚀 FastAPI server is starting...")

@app.on_event("shutdown")
def on_shutdown():
    print("✅ FastAPI shutdown complete.")

@app.get("/")
async def root():
    return {"message": "App is running", "status": "healthy"}
