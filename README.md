# Scholar Digest 🔬

Bi-weekly research digest for Soohwan — auto-curated, Claude-summarized, relevance-scored.

**Delivers every Monday & Thursday at 9:00 AM KST.**

---

## What it does

| Section | Source | Content |
|---|---|---|
| 🔔 Scholar Alerts | Gmail API | "Related research" alerts from researchers you follow |
| 📄 Auto-curated | Semantic Scholar API | New papers matching your research themes, filtered by target venues |

Each paper gets:
- ✏️ One-sentence summary (Claude)
- 🎯 Relevance score 0–10 (Claude, calibrated to your research profile)
- 🏷️ Rationale phrase

Only papers with score ≥ 5 appear in the digest.

---

## Setup (one-time, ~20 min)

### 1. Google Scholar → Gmail

Change your Scholar alert email to a Gmail address:
- [scholar.google.com](https://scholar.google.com) → ☰ → Alerts → Edit → change email

### 2. Gmail API credentials

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create project → **Enable Gmail API**
3. OAuth consent screen → External → add your Gmail as test user
4. Credentials → **Create OAuth 2.0 Client ID** → Desktop App → Download `credentials.json`

### 3. Generate Gmail token (run locally once)

```bash
pip install google-auth-oauthlib google-auth-httplib2 google-api-python-client
python setup_gmail_auth.py
```

Copy the printed JSON — this is your `GMAIL_TOKEN_JSON` secret.

### 4. Semantic Scholar API key (optional but recommended)

- Register at [api.semanticscholar.org](https://api.semanticscholar.org/graph/v1)
- Free tier: 100 req/5 min (sufficient for this digest)

### 5. Gmail App Password (for SMTP sending)

1. Gmail account → Security → 2-Step Verification → **App Passwords**
2. Create password for "Mail" → copy the 16-char password

### 6. GitHub Secrets

Go to your repo → Settings → Secrets → Actions → add these:

| Secret | Value |
|---|---|
| `ANTHROPIC_API_KEY` | Your Anthropic API key |
| `GMAIL_TOKEN_JSON` | Output from `setup_gmail_auth.py` |
| `SMTP_USER` | Your Gmail address |
| `SMTP_PASSWORD` | Gmail App Password (16 chars) |
| `RECIPIENT_EMAIL` | Your existing email (digest destination) |
| `S2_API_KEY` | Semantic Scholar API key (optional) |

### 7. Push & test

```bash
git add .
git commit -m "init scholar digest"
git push
```

Then: **Actions tab → Scholar Digest → Run workflow** to test manually.

---

## Keyword themes (Section 2)

Calibrated to your research profile. Edit `KEYWORD_GROUPS` in `src/digest.py`:

- AI Social Influence & Group Dynamics
- Group-Centered AI & Collective Experience
- Minority Support & Dissenting Interventions
- Reflective Interfaces & Value Visualization
- LLM-Powered Group Systems

---

## File structure

```
scholar-digest/
├── src/
│   └── digest.py          # main script
├── setup_gmail_auth.py    # one-time OAuth setup
├── requirements.txt
├── seen_ids.json          # auto-managed via GitHub Actions cache
└── .github/
    └── workflows/
        └── digest.yml
```
