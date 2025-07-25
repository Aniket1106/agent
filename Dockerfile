FROM python:3.11.9

# Set working directory
WORKDIR /app

# Install Tesseract and build tools
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    libtesseract-dev \
    build-essential gcc g++ \
    python3-dev libffi-dev \
    && rm -rf /var/lib/apt/lists/*

# Upgrade pip
RUN pip install --upgrade pip

# Copy dependency file and install packages
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy app code
COPY . .

# Expose HTTPS port
EXPOSE 8001

# Use shell form CMD so $SSL_KEYFILE etc. are expanded by shell (from docker-compose env)
CMD uvicorn app.main:app --host 0.0.0.0 --port 8001 
    
