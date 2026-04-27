FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Fix #6 (2026-04-27): standardise key path. The monolith Dockerfile uses
# /app/acp-license-server/keys (matching the in-app code's key-load path);
# this standalone Dockerfile previously diverged at /app/keys, which meant
# a customer running the standalone image lost the volume contract every
# other component expected and self-generated fresh keys at first boot
# (invalidating every previously-issued license on container restart).
RUN mkdir -p /app/acp-license-server/keys
VOLUME /app/acp-license-server/keys

EXPOSE 4000

CMD ["python", "app.py"]
