# Deploy: Cloudflare Pages (frontend) + Render (backend)

Current production setup: `https://revolut-chatbot.pages.dev` (Pages: root `web`, build `npm run build`, output `dist`, env `NODE_VERSION=20`, `VITE_API_URL=https://revolut-chatbot.onrender.com`) calling `https://revolut-chatbot.onrender.com`.

## Backend on Render (free) - `render.yaml`

The repo contains a Render Blueprint, so the service is created from the repo with one click.
Render builds from GitHub `main`: it installs CPU torch, downloads the private dataset (needs `DATA_REPO` + `HF_TOKEN`), builds the vector index and starts uvicorn.

1. Private dataset on Hugging Face: https://huggingface.co/new-dataset -> `revolut-faq-data` (**Private**) -> upload `scraped_revolut_personal_data.xlsx`; create a read token at https://huggingface.co/settings/tokens.
2. https://dashboard.render.com/blueprint/new?repo=https://github.com/Alihuseyn-Ismayilov/revolut-chatbot -> service name `revolut-chatbot` -> fill the prompted variables:

| Variable | Value |
|---|---|
| `DATA_REPO` | `<hf-user>/revolut-faq-data` |
| `HF_TOKEN` | the read token |
| `GEMINI_API_KEY` | your (new) Gemini key |
| `ALLOWED_ORIGINS` | your frontend URL, e.g. `https://revolut-chatbot.pages.dev` |
| `APP_PASSWORD` | optional access code |

3. After the first deploy: `https://revolut-chatbot.onrender.com/api/health`. Then set `VITE_API_URL=https://revolut-chatbot.onrender.com` on the Cloudflare Pages project and redeploy it.

Free-plan notes: 512 MB RAM (the app uses ~300 MB), the service sleeps after 15 min idle and takes about a minute to wake, and the per-IP rate limit plus the answer cache protect the Gemini free quota.

---

# Alternative: Hugging Face Space

# Deploy: Cloudflare Pages (frontend) + Hugging Face Space (backend)

```
browser -> https://<name>.pages.dev  (static React build)
                 |  fetch VITE_API_URL
                 v
           https://<user>-<space>.hf.space  (FastAPI in Docker, GEMINI_API_KEY as a Space secret)
```

## 1. Private dataset repo (keeps the scraped text out of public repos)

1. https://huggingface.co/new-dataset -> name `revolut-faq-data`, visibility **Private**.
2. Upload `scraped_revolut_personal_data.xlsx` to its root (Files -> Add file -> Upload).
3. https://huggingface.co/settings/tokens -> **New token** -> type *Fine-grained* (or Read) with read access to that dataset. Copy it once.

## 2. Create the Space

1. https://huggingface.co/new-space -> SDK **Gradio** (free; `make_hf_bundle.py` adds an `app.py` that starts the FastAPI server - use **Docker** + the root `Dockerfile` instead if your account offers it) -> hardware **CPU basic (free)** -> visibility **Public** (the Pages site must be able to call it).
2. Space -> **Settings -> Variables and secrets**:

| Type | Name | Value |
|---|---|---|
| Variable | `DATA_REPO` | `<your-user>/revolut-faq-data` |
| Variable | `ALLOWED_ORIGINS` | `https://<your-project>.pages.dev` |
| Secret | `HF_TOKEN` | the read token from step 1 |
| Secret | `GEMINI_API_KEY` | your (new) Gemini key |
| Secret | `APP_PASSWORD` | optional access code (leave unset for an open demo) |

## 3. Push the code to the Space

```bash
python deploy/make_hf_bundle.py                       # creates ./hf_space (app.py, no data, no secrets)
git clone https://huggingface.co/spaces/<user>/<space> space_repo
cp -r hf_space/. space_repo/
cd space_repo && git add -A && git commit -m "Deploy backend" && git push
```

(`git push` asks for your Hugging Face username and an access token with *write* permission.)
The first build takes ~5-10 minutes: it installs CPU torch, downloads the dataset, builds the vector index and caches the embedding model. When the Space shows **Running**, open `https://<user>-<space>.hf.space/api/health`.

## 4. Point the frontend at it

Cloudflare Pages -> your project -> **Settings -> Variables and secrets** (Production) -> add
`VITE_API_URL` = `https://<user>-<space>.hf.space` (no trailing slash) -> **Deployments -> Retry deployment**.

## Notes

- Free Spaces sleep after ~48 h idle; the first request after waking takes about a minute.
- Without `APP_PASSWORD` anyone with the link can use your Gemini free quota; the per-IP rate limit (20/min) and answer cache soften this. When the quota is exhausted the app falls back to retrieval-only answers.
- The Space is public, but its code is the same MIT code as GitHub; the dataset and keys stay private.
