FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
RUN pip install --no-cache-dir influxdb-client==1.48.0
COPY producer.py .

CMD ["python", "producer.py"]
