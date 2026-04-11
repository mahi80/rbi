FROM python:3.12-slim

WORKDIR /app

# Install system deps
RUN apt-get update && apt-get install -y --no-install-recommends gcc && rm -rf /var/lib/apt/lists/*

# Install Python deps (context is repo root)
COPY clients/niveshai/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Install ACP SDK from local source
COPY acp-sdk /app/acp-sdk
RUN pip install --no-cache-dir /app/acp-sdk

# Copy application
COPY clients/niveshai/src/ /app/src/

WORKDIR /app/src

EXPOSE 5001

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "5001"]
