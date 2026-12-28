FROM python:3.13.18-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY garmin_sync.py .
USER 10001:10001
CMD ["python", "-u", "/app/garmin_sync.py"]
