# LawPulse

**AI-assisted contract review for Pakistani legal practice**

[Live demo](https://lawpulse-demo-m246.vercel.app/) · [Engineering decisions](#engineering-decisions) · [Deployment guide](DEPLOYMENT.md)

LawPulse helps lawyers and business teams check obligations, spot conflicting terms and decide what to clarify before signing. It places the contract beside the AI review so readers can check each finding against the words of the agreement.

**React · Vite · FastAPI · Pydantic · MongoDB Atlas · Google Gemini**

## One agreement, two delivery dates

In the sample below, clause 3 says delivery is due on **1 May 2027**. Clause 4 says **2 May 2027**. The review flags the conflict and shows its limitations alongside the source. A reviewer can now ask the parties which deadline they intended and update both clauses consistently.

![LawPulse showing the conflicting delivery dates on the left and a medium-risk finding with review limitations on the right](docs/screenshots/analysis.png)

**Try the same example.** [Create a workspace](https://lawpulse-demo-m246.vercel.app/register), choose **Upload contract** and select `sample-4-commercial.txt`. Check the extracted text, then choose **Run analysis** if you consent to sending the sample to the provider. Results can vary between runs.

> The public demo accepts eight fictional samples only. Custom PDF and TXT uploads are disabled there. Never submit confidential material. AI findings and legal references require independent review by qualified counsel.

## Engineering decisions

| Challenge | Implementation |
| --- | --- |
| A valid JSON response can still misquote a contract. | [Pydantic schemas](app/models.py) check the response structure. A separate [evidence validator](app/service/evidence.py) checks quoted clauses against the document and supporting text against the referenced clauses before saving a review. |
| A user might open a contract URL belonging to another account. | [FastAPI routes](app/routes/contracts.py) query by both document ID and authenticated owner. The [session layer](app/auth.py) uses Argon2id password hashing and server-side sessions with secure, HTTP-only cookies in production. |
| A failed AI request could send the same document to a second provider. | The [provider layer](app/service/providers.py) supports Gemini and Groq. The live demo defaults to Gemini. Switching providers requires an explicit choice and fresh consent. |
| The browser and API run on different hosts. | [Vercel rewrites](frontend/vercel.json) route same-origin `/api` requests to FastAPI on Render. The browser keeps a strict same-site cookie, and the API checks the request origin and anti-forgery header. |

## Workspace tour

### Track reviews

The dashboard separates completed reviews from high or critical risks. The example shows one reviewed contract and zero high-risk items because the finding is rated medium.

![Dashboard with review counts, recent contracts and a timeline of uploads and analyses](docs/screenshots/dashboard.png)

### Reopen a saved analysis

Search by filename or filter by upload date. **Preview** opens the source text. **View analysis** returns to saved findings without another model request.

![Contracts page with filename search, date filter, risk label, preview and analysis actions](docs/screenshots/contracts.png)

### Create a workspace or sign in

| Registration | Returning users |
| --- | --- |
| ![Registration form with password guidance and the demo restriction](docs/screenshots/register.png) | ![Sign-in form with password visibility and a link to create an account](docs/screenshots/login.png) |

<details>
<summary><strong>Explore the full landing page</strong></summary>

The landing page introduces the review workflow with an illustrative termination clause. The React interface uses GSAP and Lenis on the landing page and keeps native scrolling in the document workspace.

![LawPulse landing page with an illustrative review, platform capabilities and Pakistani legal context](docs/screenshots/landing.png)

</details>

## Local verification

Use Python 3.13 in a virtual environment and Node.js 22. Run from the repository root. Backend tests use isolated data and mocked model responses.

```sh
python -m pip install -r requirements.txt -r requirements-dev.txt
python -m unittest discover -s tests
cd frontend
npm ci
npm test
npm run lint
npm run build
```

The [deployment guide](DEPLOYMENT.md) covers environment settings, local fictional PDF and TXT testing, and recovery. The checked-in [Render Blueprint](render.yaml) describes a Groq configuration. The live service uses Gemini.

### Password policy

The owner selected a seven-character minimum for demonstrations. This minimum is not recommended for a password-only production service handling confidential legal documents. Use a longer, unique passphrase. Registration accepts 7–128 characters and rejects blank passwords and overlong input without truncation.
