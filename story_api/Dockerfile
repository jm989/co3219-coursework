# Build from the repository root: docker build --platform linux/arm64 -f story_api/Dockerfile .
ARG PYTHON_IMAGE=python:3.14-slim
FROM ${PYTHON_IMAGE}
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
COPY story_api/requirements.lock /tmp/requirements.lock
RUN python -m pip install --no-cache-dir --require-hashes --only-binary=:all: -r /tmp/requirements.lock
COPY story_api/*.py /app/story_api/
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "story_api.app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
