# Backend image for Hugging Face Spaces (Docker SDK) - serves the FastAPI app on port 7860.
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 HF_HOME=/app/.cache/huggingface

RUN useradd -m -u 1000 user
WORKDIR /app

# CPU-only torch keeps the image small; the rest comes from requirements.txt
COPY requirements.txt .
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu && pip install -r requirements.txt

COPY --chown=user . .
RUN mkdir -p data/index data/cache data/processed .cache && chown -R user /app
USER user

# The scraped FAQ spreadsheet is not in git. Fetch it at build time from a PRIVATE Hugging Face
# dataset repo: set the Space *variable* DATA_REPO (e.g. you/revolut-faq-data) and the Space *secret* HF_TOKEN (read access).
ARG DATA_REPO=""
RUN --mount=type=secret,id=HF_TOKEN,mode=0444,required=false python scripts/fetch_data.py

# Pre-build the vector index and download the embedding model into the image (faster cold starts)
RUN python -c "from rag.pipeline import RagPipeline; RagPipeline().retrieve('warm up')"

EXPOSE 7860
CMD ["python", "-m", "uvicorn", "server:app", "--host", "0.0.0.0", "--port", "7860"]
