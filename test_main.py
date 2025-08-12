# from fastapi import FastAPI
# from fastapi.openapi.utils import get_openapi
# from app.routers.routes import router
# from db.db import startup_db
# from Utils.vector_store import vector_store
# from Utils.text_processing import extract_text_from_pptx
# import boto3, os
# from dotenv import load_dotenv, find_dotenv
# from app.middleware.auth import BearerAuthMiddleware

# load_dotenv(".env.test")

# s3_client = boto3.client("s3",
#     aws_access_key_id=os.getenv("AWS_ACCESS_KEY"),
#     aws_secret_access_key=os.getenv("AWS_SECRET_KEY")
# )

# JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY")
# ALGORITHM = os.getenv("ALGORITHM")
# S3_BUCKET_NAME = os.getenv("S3_BUCKET_NAME")
# S3_PPTX_FOLDER = os.getenv("S3_PPTX_FOLDER")

# app = FastAPI()

# def custom_openapi():
#     if app.openapi_schema:
#         return app.openapi_schema
#     openapi_schema = get_openapi(
#         title="PPTX QA API (Test)",
#         version="1.0.0",
#         description="Swagger UI enabled for testing with Bearer token",
#         routes=app.routes,
#     )
#     openapi_schema["components"]["securitySchemes"] = {
#         "BearerAuth": {
#             "type": "http",
#             "scheme": "bearer",
#             "bearerFormat": "JWT"
#         }
#     }
#     openapi_schema["security"] = [{"BearerAuth": []}]
#     app.openapi_schema = openapi_schema
#     return app.openapi_schema

# app.openapi = custom_openapi

# app.add_middleware(
#     BearerAuthMiddleware,
#     secret_key=JWT_SECRET_KEY,
#     algorithm=ALGORITHM,
# )

# app.include_router(router)

# @app.on_event("startup")
# async def on_startup():
#     await startup_db()
#     print("🧪 [TEST MODE] Checking for new PPTX files in S3...")
#     extract_text_from_pptx(vector_store, s3_client, S3_BUCKET_NAME, S3_PPTX_FOLDER)
