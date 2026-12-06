"""Assemble a ready-to-push Hugging Face Space folder (code + Dockerfile + Space README, no data, no secrets).

    python deploy/make_hf_bundle.py          # writes ./hf_space/
"""
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "hf_space"

SPACE_README = """---
title: Revolut Help Assistant (Unofficial)
emoji: 💬
colorFrom: indigo
colorTo: blue
sdk: gradio
sdk_version: 5.9.1
python_version: "3.11"
app_file: app.py
pinned: false
license: mit
short_description: Unofficial RAG demo over the public Revolut Help Centre (learning only)
---

# Revolut Help Assistant - backend API (unofficial)

FastAPI backend of an **unofficial, educational** RAG chatbot over the public Revolut Help Centre.
Not affiliated with Revolut. Source and docs: https://github.com/Alihuseyn-Ismayilov/revolut-chatbot

`GET /api/health` - status · `POST /api/chat` - streamed, cited answers (SSE)
"""

# The free "Gradio" SDK runs `python app.py`: fetch the private dataset, then serve the FastAPI app on 7860.
APP_PY = """import subprocess
import sys

import uvicorn

# DATA_REPO (variable) + HF_TOKEN (secret) are read from the environment; skipped if the data is already there
subprocess.run([sys.executable, "scripts/fetch_data.py"], check=True)

from server import app  # noqa: E402  (builds the vector index on startup)

# ZeroGPU hardware refuses to start unless a @spaces.GPU function exists. We never use the GPU
# (CPU embeddings), so register a no-op one when the `spaces` package is present.
try:
    import spaces

    @spaces.GPU
    def _noop():
        return None
except Exception:
    pass

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=7860)
"""

SPACE_REQUIREMENTS = """--extra-index-url https://download.pytorch.org/whl/cpu
torch
""" + (ROOT / "requirements.txt").read_text(encoding="utf-8")

if OUT.exists():
    shutil.rmtree(OUT)
OUT.mkdir()

for name in ["server.py", "LICENSE"]:
    shutil.copy(ROOT / name, OUT / name)
shutil.copytree(ROOT / "rag", OUT / "rag", ignore=shutil.ignore_patterns("__pycache__"))
(OUT / "scripts").mkdir()
shutil.copy(ROOT / "scripts" / "fetch_data.py", OUT / "scripts" / "fetch_data.py")
(OUT / "README.md").write_text(SPACE_README, encoding="utf-8")
(OUT / "app.py").write_text(APP_PY, encoding="utf-8")
(OUT / "requirements.txt").write_text(SPACE_REQUIREMENTS, encoding="utf-8")

print(f"Space bundle ready: {OUT}")
for p in sorted(OUT.rglob("*")):
    if p.is_file():
        print("  ", p.relative_to(OUT))
