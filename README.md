# Ava Chatbot API

Ava Chatbot API is a Python-based FastAPI application for intelligent chat, AWS S3-based PPTX text extraction (with OCR for images), vector storage using ChromaDB, and LLM-powered Q&A using Google Gemini. It supports MongoDB for chat history and is fully containerized with Docker.

## Features

- FastAPI backend with `/chat` and `/chat-history` endpoints
- JWT Bearer authentication middleware for all API endpoints
- MongoDB for chat and message storage
- ChromaDB vector store for document search
- PPTX text extraction from S3 (with OCR for images)
- Google Gemini LLM integration for answering queries
- Docker and docker-compose support

## Project Structure

```
ava-chatbotapi/
├── app/
│   └── main.py                # FastAPI app entrypoint
├── Bot_storage/               # Persistent vector store and binary data
├── Utils/
│   ├── chat.py                # Chat history utilities
│   ├── file_utils1.py         # File and S3 utility functions
│   ├── llm_chain.py           # LLM and embedding logic
│   ├── prompt.py              # Prompt template for LLM
│   ├── search.py              # Hybrid search utilities
│   ├── text_processing.py     # PPTX text extraction and processing
│   └── vector_store.py        # ChromaDB vector store setup
├── db/
│   └── db.py                  # MongoDB connection and collections
├── routers/
│   ├── models.py              # Pydantic models for API
│   └── routes.py              # API route definitions
├── middleware/
│   ├── __init__.py
│   └── auth.py                # JWT Bearer Auth middleware
├── config.py                  # Configuration settings
├── requirements.txt           # Python dependencies
├── Dockerfile                 # Dockerfile for containerization
├── docker-compose.yml         # Docker Compose setup
├── README.md                  # Project documentation
└── ...
```

## Getting Started

### Prerequisites

- Python 3.8+
- Tesseract OCR (for image text extraction)
- MongoDB (local or remote)
- (Optional) Docker

### Installation

1. **Clone the repository:**
    ```sh
    git clone https://github.com/<your-username>/<your-repo>.git
    cd ava-chatbotapi
    ```

2. **Install Python dependencies:**
    ```sh
    pip install -r requirements.txt
    ```

3. **Install Tesseract OCR:**
    - **Windows:** Download from [here](https://github.com/tesseract-ocr/tesseract/wiki)
    - **Linux:** `sudo apt-get install tesseract-ocr`
    - **macOS:** `brew install tesseract`

4. **Set up your `.env` file in the project root:**
    ```env
    # JWT Auth
    JWT_SECRET_KEY=your_jwt_secret
    ALGORITHM=HS256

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
    ```

5. **Run the FastAPI app:**
    ```sh
    uvicorn app.main:app --reload --port 7001
    ```

6. **Open your browser and go to:**
    ```
    http://localhost:7001/docs
    ```
    to access the interactive API documentation (Swagger UI).

### Using Docker

1. **Build and run with Docker Compose:**
    ```sh
    docker-compose up --build
    ```
    The app will be available at `https://localhost:7001` (with SSL if certs are provided).

## API Authentication

All endpoints are protected with JWT Bearer authentication.

- Pass your JWT token in the `Authorization: Bearer <token>` header.
- Example with curl:
    ```sh
    curl -H "Authorization: Bearer <your_token>" -X POST https://localhost:7001/chat -d '{"query": "your question"}' -H "Content-Type: application/json"
    ```

## API Endpoints

- `POST /chat` — Chat with the LLM (requires JSON body: `{ ... }`)
- `GET /chat-history/{id_student_course}/{convo_id}` — Retrieve chat history for a conversation
- `POST /history/summary/{id_student_course}` — Get summary of all conversations for a user

## MongoDB Setup

- You must have a running MongoDB instance.
- Set `MONGODB_URI` and `MONGODB_DB` in your `.env` file.
- Collections `chat_conversation` and `chat_message` are created automatically.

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