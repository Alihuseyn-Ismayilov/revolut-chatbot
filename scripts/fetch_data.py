"""Build-time helper: download the FAQ spreadsheet from a private Hugging Face dataset repo.

    DATA_REPO=you/revolut-faq-data HF_TOKEN=hf_xxx python scripts/fetch_data.py

Skips if the file already exists. The token may also be mounted at /run/secrets/HF_TOKEN (Docker build secret).
"""
import os
import shutil
import sys
from pathlib import Path

DEST = Path(__file__).resolve().parent.parent / "data" / "scraped_revolut_personal_data.xlsx"

if DEST.exists():
    print(f"{DEST.name} already present - nothing to fetch")
    sys.exit(0)

repo = os.getenv("DATA_REPO", "").strip()
secret = Path("/run/secrets/HF_TOKEN")
token = os.getenv("HF_TOKEN") or (secret.read_text().strip() if secret.exists() else "")
if not repo or not token:
    sys.exit("Missing data: set DATA_REPO (Space variable) and HF_TOKEN (Space secret), or place "
             f"{DEST.name} in data/ before building.")

from huggingface_hub import hf_hub_download  # noqa: E402

path = hf_hub_download(repo_id=repo, filename=DEST.name, repo_type="dataset", token=token)
DEST.parent.mkdir(parents=True, exist_ok=True)
shutil.copy(path, DEST)
print(f"downloaded {DEST.name} from {repo}")
