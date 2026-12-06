# Security policy

This is an educational project. If you find a security issue (for example a prompt-injection bypass, a leaked secret or a way to abuse the API quota), please open a GitHub issue **without** posting any real credentials, or contact the maintainer privately through their GitHub profile.

## Secrets

- `GEMINI_API_KEY` and `APP_PASSWORD` belong in `.env` (git-ignored) or in your host's secret store - never in the repository.
- If a key is ever committed or shared, revoke it in Google AI Studio and create a new one.

## Scope

The project is not affiliated with Revolut and must not be used with real customer data. Do not enter card numbers, PINs or passwords into the chatbot.
