# LawPulse

Legal Intelligence Platform

Clarity in every clause. Confidence in every decision.

LawPulse supports AI-assisted contract review in the context of Pakistani law. Keep the demonstration in synthetic document mode. See [deployment preparation](DEPLOYMENT.md) for the [Vercel frontend](frontend/vercel.json), [Render backend](render.yaml), MongoDB Atlas setup and Groq demonstration configuration.

## Password policy

The owner selected a seven-character minimum for demonstrations. This minimum is not recommended for a password-only production service handling confidential legal documents. Use a longer, unique passphrase. Registration accepts 7–128 characters and rejects blank passwords and overlong input without truncation.

## Local verification

With development requirements installed, run `python -m unittest discover -s tests` from the repository root. The tests use isolated data and mocked model responses. In `frontend`, run `npm test`, `npm run lint` and `npm run build`.
