# Ava Chatbot API

Ava Chatbot API is a FastAPI backend for secure, document-aware conversational AI. It integrates with MongoDB, AWS S3, ChromaDB, and Google Gemini LLM, supporting PPTX text extraction (including OCR for images) and JWT authentication.

---

## Features

- FastAPI backend with `/chat` endpoint
- JWT Bearer Authentication for all API endpoints
- MongoDB for chat and message storage
- ChromaDB vector store for document search
- PPTX text extraction from S3 (with OCR for images)
- Google Gemini LLM integration for answering queries
- Docker and docker-compose support

---

## Project Structure

```
ava-chatbotapi/
├── app/
│   ├── main.py                # FastAPI app entrypoint
│   ├── routers/
│   │   └── routes.py          # API route definitions
│   ├── db/
│   │   └── db.py              # MongoDB setup
│   ├── Utils/
│   │   ├── vector_store.py    # ChromaDB vector store setup
│   │   ├── file_utils1.py     # File and S3 utility functions
│   │   └── text_processing.py # PPTX text extraction and processing
│   └── middleware/
│       └── auth.py            # JWT Bearer Auth middleware
├── Bot_storage/               # Persistent vector store and binary data
├── requirements.txt           # Python dependencies
├── Dockerfile                 # Dockerfile for containerization
├── docker-compose.yml         # Docker Compose setup
├── .env                       # Environment variables (not committed)
└── ...
```

---

## Getting Started

### Prerequisites

- Python 3.8+
- Tesseract OCR (for image text extraction)
- Docker (optional)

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

4. **Set up your `.env` file:**
    ```env
    # JWT Auth
    JWT_SECRET_KEY=your_jwt_secret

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
    uvicorn app.main:app --reload --port 8001
    ```

6. **Access the API docs:**
    ```
    http://localhost:8001/docs
    ```

---

### Using Docker

1. **Build and run with Docker Compose:**
    ```sh
    docker-compose up --build
    ```
    The app will be available at `https://localhost:7001` (with SSL if configured).

---

## API Authentication

All endpoints require JWT Bearer Authentication.

- Pass your JWT token in the `Authorization: Bearer <token>` header.
- Obtain tokens via your authentication flow (see `middleware/auth.py`).

---

## API Endpoints

- `POST /chat` — Chat with the LLM (JSON body: see `ChatRequest` model in `routers/models.py`)

---

## MongoDB Setup

- Ensure MongoDB is running and accessible.
- Collections `chat_conversations` and `chat_messages` are created automatically.

---

## S3 & PPTX Extraction

- On startup, the app fetches `.pptx` files from the specified S3 bucket/folder and extracts text (including OCR for images).
- Extracted text is chunked and stored in the vector store for search.

---

## Google Gemini LLM

- Requires a valid `GOOGLE_API_KEY` in your `.env` file.
- Used for generating answers to chat queries.

---

## Storage Directory

- `Bot_storage/` contains all persistent vector store and binary data. **Do not delete or commit its contents.**

---

## Troubleshooting

- **Tesseract not found:** Ensure Tesseract is installed and available in your system PATH.
- **Missing environment variables:** The app will fail to start if required variables are missing.
- **MongoDB connection errors:** Check your URI, DB name, and that MongoDB is running.
- **S3 errors:** Ensure your AWS credentials and bucket/folder names are correct.

---

