FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --no-cache-dir --disable-pip-version-check --only-binary=:all: -r requirements.txt
COPY furby.py furby_wake.py probe.py test_events.py ./
# lgpio creates its per-process notification FIFO in the working directory.
WORKDIR /tmp
USER 1000:1000
RUN python /app/test_events.py && python /app/furby_wake.py --help
ENTRYPOINT ["python", "/app/furby_wake.py"]
