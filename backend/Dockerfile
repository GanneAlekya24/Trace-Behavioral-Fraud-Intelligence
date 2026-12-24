FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /srv/backend
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY alembic.ini .
COPY alembic alembic
COPY app app
COPY model_card model_card
RUN useradd --no-create-home trace
USER trace
CMD ["uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
