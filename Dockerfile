# Container for Railway (or any Docker host).
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/opt/hf-cache

RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Download the notes-search model at build time so restarts are fast
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')"

COPY . .

# Set up the database (Postgres if DATABASE_URL is set, else SQLite), then start the app.
# Railway sets $PORT; default to 8501 when running locally.
CMD python -c "from memory.long_term_db import init_db, USE_POSTGRES; init_db(); print('Database ready:', 'Postgres' if USE_POSTGRES else 'SQLite')" && streamlit run app.py --server.port=${PORT:-8501} --server.address=0.0.0.0 --server.headless=true
