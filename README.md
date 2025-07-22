# Bot

This project is a Python-based application for chat, AWS S3-based PPTX text extraction, vector storage, and LLM-powered Q&A. It features a FastAPI backend, MongoDB for chat history, and ChromaDB for vector storage. Docker support is provided for easy deployment.

## Features

- FastAPI backend with `/chat` and `/new_chat` endpoints
- HTTP Basic Authentication for all API endpoints
- MongoDB for chat and message storage
- ChromaDB vector store for document search
- PPTX text extraction from S3 (with OCR for images)
- Google Gemini LLM integration for answering queries
- Docker and docker-compose support

## Project Structure

```
Bot/
  ├── Bot_storage/       # Persistent vector store and binary data
  │   └── <uuid>/        # ChromaDB data files (auto-generated)
  ├── chat.py            # Chat-related logic
  ├── config.py          # Configuration settings
  ├── docker-compose.yml # Docker Compose setup
  ├── Dockerfile         # Dockerfile for containerization
  ├── main.py            # FastAPI app entrypoint
  ├── file_utils1.py     # File and S3 utility functions
  ├── llm_chain.py       # LLM and embedding logic
  ├── requirements.txt   # Python dependencies
  ├── search.py          # Search utilities
  ├── text_processing.py # PPTX text extraction and processing
  ├── vector_store.py    # ChromaDB vector store setup
  ├── routes.py          # API route definitions
  ├── auth_http.py       # HTTP Basic Auth logic
  ├── models.py          # Pydantic models for API
  └── ...
```

## Getting Started

### Prerequisites

- Python 3.8+
- Tesseract OCR (for image text extraction)
- (Optional) Docker

### Installation

1. Clone the repository:
    ```sh
    git clone https://github.com/<your-username>/<your-repo>.git
    cd <your-repo>
    ```

2. Install Python dependencies:
    ```sh
    pip install -r requirements.txt
    ```

3. Install Tesseract OCR:
    - **Windows:** Download from [here](https://github.com/tesseract-ocr/tesseract/wiki)
    - **Linux:** `sudo apt-get install tesseract-ocr`
    - **macOS:** `brew install tesseract`

4. Set up your `.env` file in the project root with the following variables:
    ```env
    # Authentication
    AUTH_USERNAME=your_username
    AUTH_PASSWORD=your_password

    # MongoDB
    MONGODB_URI=mongodb://localhost:27017
    MONGODB_DB=your_db_name

    # AWS S3
    AWS_ACCESS_KEY=your_aws_access_key
    AWS_SECRET_KEY=your_aws_secret_key
    S3_BUCKET_NAME=your_bucket_name
    S3_PPTX_FOLDER=your/pptx/folder/

    # Google Gemini API
    GOOGLE_API_KEY=your_google_api_key

    # JWT Configuration
    JWT_SECRET_KEY=your_jwt_secret_key
    ```

5. Run the FastAPI app:
    ```sh
    uvicorn main:app --reload --port 8001
    ```

6. Open your browser and go to:
    ```
    http://localhost:8001/docs
    ```
    to access the interactive API documentation (Swagger UI).

### Using Docker

1. Build and run with Docker Compose:
    ```sh
    docker-compose up --build
    ```
    This will map the app to `http://localhost:8001` by default.

## API Authentication

All endpoints are protected with HTTP Basic Authentication.

- Credentials are loaded from environment variables (`AUTH_USERNAME`, `AUTH_PASSWORD`).
- To test endpoints in Swagger UI (`/docs`), click "Authorize" and enter your credentials.
- Example with curl:
    ```sh
    curl -u your_username:your_password -X POST http://localhost:8001/chat -d '{"query": "your question"}' -H "Content-Type: application/json"
    ```

## API Endpoints

- `POST /chat` — Chat with the LLM (requires JSON body: `{ "query": "..." }`)
- `POST /new_chat` — Start a new chat session (returns a new conversation ID)

## MongoDB Setup

- You must have a running MongoDB instance (local or remote).
- Set `MONGODB_URI` and `MONGODB_DB` in your `.env` file.
- Collections `chat_conversations` and `chat_messages` are created automatically.

## S3 & PPTX Extraction

- On startup, the app fetches `.pptx` files from the specified S3 bucket/folder and extracts text (including OCR for images).
- Requires valid AWS credentials and S3 bucket/folder in `.env`.
- Extracted text is chunked and stored in the vector store for search.

## Google Gemini LLM

- Requires a valid `GOOGLE_API_KEY` in your `.env` file.
- Used for generating answers to chat queries.

## Storage Directory

- `Bot_storage/` contains all persistent vector store and binary data. Do **not** delete or commit its contents.

## Troubleshooting

- **Tesseract not found:** Ensure Tesseract is installed and available in your system PATH.
- **Missing environment variables:** The app will fail to start if required variables are missing.
- **MongoDB connection errors:** Check your URI, DB name, and that MongoDB is running.
- **S3 errors:** Ensure your AWS credentials and bucket/folder names are correct.

## License

Specify your license here (e.g., MIT, Apache 2.0, etc.) 