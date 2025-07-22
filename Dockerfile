FROM python:3.11.9

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    libtesseract-dev \
    build-essential gcc g++ \
    python3-dev libffi-dev \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --upgrade pip

COPY requirements.txt .

# ✅ Add your environment variables here
ENV AUTH_USERNAME = "BOT-AI"  # Placeholder username
ENV AUTH_PASSWORD = "EcArEErS@#111928"   # Placeholder password

RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
