FROM python:3.12-slim

RUN pip install --no-cache-dir websockets==13.1

COPY relay.py /app/relay.py

EXPOSE 8443

CMD ["python", "/app/relay.py"]
