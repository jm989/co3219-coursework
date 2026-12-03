FROM python:3.14-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY __main__.py continuity.py ollama.py polling.py task_api.py task_result.py v2.py ./worker/

USER 10001:10001
ENTRYPOINT ["python", "-m", "worker"]
