# Text-to-SQL Data Agent — API image.
# NOTE: this Dockerfile was written carefully but NOT built/tested in the
# author's sandbox (no Docker available there). It follows the standard
# python:slim pattern; build with:
#   docker build -t text2sql-data-agent .
#   docker run -p 8000:8000 -e GROQ_API_KEY=... text2sql-data-agent
FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ app/
COPY scripts/ scripts/

# The database is gitignored, so it is generated inside the image
# (deterministic, seeded — same data as a local run).
RUN python scripts/generate_data.py --db data/sales.db

EXPOSE 8000
CMD ["uvicorn", "app.api:app", "--host", "0.0.0.0", "--port", "8000"]
