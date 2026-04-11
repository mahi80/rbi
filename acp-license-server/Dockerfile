FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Keys generated on first run if not mounted
VOLUME /app/keys

EXPOSE 4000

CMD ["python", "app.py"]
