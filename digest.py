#!/usr/bin/env python3
"""
Scholar Digest — bi-weekly research summary for Soohwan.
Section 1: Gmail parsing (Google Scholar "related research" alerts)
Section 2: Semantic Scholar API search by curated keyword queries
Summarized via Claude API, delivered via SMTP.
"""

import os
import json
import base64
import hashlib
import smtplib
import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import anthropic
import feedparser
import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

# ──────────────────────────────────────────────
# CONFIG
# ──────────────────────────────────────────────
ANTHROPIC_API_KEY   = os.environ["ANTHROPIC_API_KEY"]
GMAIL_TOKEN_JSON    = os.environ["GMAIL_TOKEN_JSON"]      # JSON string of token.json
SMTP_HOST           = os.environ["SMTP_HOST"]             # e.g. smtp.gmail.com
SMTP_PORT           = int(os.environ.get("SMTP_PORT", 587))
SMTP_USER           = os.environ["SMTP_USER"]             # Gmail address (sender)
SMTP_PASSWORD       = os.environ["SMTP_PASSWORD"]         # Gmail App Password
RECIPIENT_EMAIL     = os.environ["RECIPIENT_EMAIL"]       # your existing email
SEEN_IDS_PATH       = "seen_ids.json"

# Semantic Scholar API
S2_API_BASE = "https://api.semanticscholar.org/graph/v1"
S2_HEADERS  = {"x-api-key": os.environ.get("S2_API_KEY", "")}  # optional but recommended

# Target venues for Section 2 filtering
TARGET_VENUES = {
    "CHI", "CSCW", "GROUP", "UIST", "IUI", "DIS", "FAccT", "C&C", "IMWUT",
    "IJHCI", "IJHCS", "arXiv", "arxiv"
}

# ──────────────────────────────────────────────
# KEYWORD QUERIES  (Semantic Scholar search syntax)
# Grouped by theme for structured digest output
# ──────────────────────────────────────────────
KEYWORD_GROUPS = {
    "AI Social Influence & Group Dynamics": [
        "AI social influence group decision making",
        "multi-agent persuasion compliance conversion",
        "LLM group behavior norm formation",
        "AI mediated collective intelligence",
        "majority minority influence artificial intelligence",
    ],
    "Group-Centered AI & Collective Experience": [
        "group-centered AI human-computer interaction",
        "collective user experience AI systems",
        "group experience GX HCI",
        "AI augmented collaboration power dynamics",
        "participatory AI design group fairness",
    ],
    "Minority Support & Dissenting Interventions": [
        "minority influence support system LLM",
        "AI devil's advocate dissent mediation",
        "counterargument reframing AI group",
        "power asymmetry AI mediation decision",
        "opinion diversity AI intervention",
    ],
    "Reflective Interfaces & Value Visualization": [
        "value conflict visualization group reflection",
        "reflective interface deliberation sensemaking",
        "participation asymmetry dashboard collaboration",
        "influence trajectory visualization CSCW",
        "value alignment visualization human AI",
    ],
    "LLM-Powered Group Systems": [
        "large language model group decision support",
        "LLM facilitation deliberation interface",
        "conversational agent group dynamics",
        "AI moderator collective discussion",
        "chatbot group polarization depolarization",
    ],
}

# ──────────────────────────────────────────────
# SEEN IDs  (persisted via GitHub Actions cache)
# ──────────────────────────────────────────────
def load_seen_ids() -> set:
    if os.path.exists(SEEN_IDS_PATH):
        with open(SEEN_IDS_PATH) as f:
            return set(json.load(f))
    return set()

def save_seen_ids(ids: set):
    with open(SEEN_IDS_PATH, "w") as f:
        json.dump(list(ids), f)

# ──────────────────────────────────────────────
# SECTION 1 — Gmail parsing
# ──────────────────────────────────────────────
def get_gmail_service():
    """Build Gmail API service from token stored in env."""
    token_data = json.loads(GMAIL_TOKEN_JSON)
    creds = Credentials.from_authorized_user_info(token_data, scopes=["https://www.googleapis.com/auth/gmail.readonly"])
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
    return build("gmail", "v1", credentials=creds)

def fetch_scholar_alert_papers(service, seen_ids: set) -> list[dict]:
    """Fetch unread Google Scholar 'related research' alert emails and parse papers."""
    # Search for Scholar alert emails not yet seen
    query = 'from:scholaralerts-noreply@google.com subject:"new related research"'
    result = service.users().messages().list(userId="me", q=query, maxResults=50).execute()
    messages = result.get("messages", [])

    papers = []
    for msg_meta in messages:
        msg_id = msg_meta["id"]
        if msg_id in seen_ids:
            continue
        seen_ids.add(msg_id)

        msg = service.users().messages().get(userId="me", id=msg_id, format="full").execute()
        body = _extract_email_body(msg)
        parsed = _parse_scholar_email(body, msg_id)
        papers.extend(parsed)

    return papers

def _extract_email_body(msg: dict) -> str:
    """Extract plain-text or HTML body from Gmail message."""
    payload = msg.get("payload", {})
    parts = payload.get("parts", [payload])
    for part in parts:
        mime = part.get("mimeType", "")
        data = part.get("body", {}).get("data", "")
        if data and mime in ("text/plain", "text/html"):
            return base64.urlsafe_b64decode(data).decode("utf-8", errors="ignore")
    return ""

def _parse_scholar_email(body: str, source_id: str) -> list[dict]:
    """
    Extract paper title, authors, snippet, and URL from Scholar alert HTML.
    Scholar alert emails contain <h3> for titles and <div class='gs_rs'> for snippets.
    Falls back to simple heuristics for plain text.
    """
    from html.parser import HTMLParser

    class ScholarParser(HTMLParser):
        def __init__(self):
            super().__init__()
            self.papers = []
            self._current = {}
            self._in_h3 = False
            self._in_snippet = False
            self._capture_link = False

        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            if tag == "h3":
                self._in_h3 = True
                self._current = {"source": "gmail_alert", "source_id": source_id}
            if tag == "a" and self._in_h3:
                self._current["url"] = attrs.get("href", "")
            if tag == "div" and "gs_rs" in attrs.get("class", ""):
                self._in_snippet = True

        def handle_endtag(self, tag):
            if tag == "h3":
                self._in_h3 = False
            if tag == "div" and self._in_snippet:
                self._in_snippet = False
                if self._current.get("title"):
                    self.papers.append(self._current)
                    self._current = {}

        def handle_data(self, data):
            data = data.strip()
            if not data:
                return
            if self._in_h3 and not self._current.get("title"):
                self._current["title"] = data
            if self._in_snippet:
                self._current["snippet"] = self._current.get("snippet", "") + data

    parser = ScholarParser()
    parser.feed(body)
    return parser.papers

# ──────────────────────────────────────────────
# SECTION 2 — Semantic Scholar search
# ──────────────────────────────────────────────
def fetch_semantic_scholar_papers(seen_ids: set) -> dict[str, list[dict]]:
    """
    For each keyword group, search Semantic Scholar for papers
    published in the last 7 days, filtered by target venues.
    Returns dict keyed by group name.
    """
    cutoff = datetime.date.today() - datetime.timedelta(days=7)
    results_by_group: dict[str, list[dict]] = {}

    for group_name, queries in KEYWORD_GROUPS.items():
        group_papers = {}  # paperId → paper dict (deduplicate within group)

        for query in queries:
            try:
                resp = requests.get(
                    f"{S2_API_BASE}/paper/search",
                    headers=S2_HEADERS,
                    params={
                        "query": query,
                        "fields": "paperId,title,authors,year,publicationDate,venue,externalIds,abstract,url",
                        "limit": 20,
                        "publicationDateOrYear": f"{cutoff}:",
                    },
                    timeout=15,
                )
                if resp.status_code != 200:
                    continue
                data = resp.json()
            except Exception:
                continue

            for paper in data.get("data", []):
                pid = paper.get("paperId", "")
                if not pid or pid in seen_ids:
                    continue
                # Venue filter
                venue = paper.get("venue", "") or ""
                arxiv_id = (paper.get("externalIds") or {}).get("ArXiv")
                in_target = (
                    any(v.lower() in venue.lower() for v in TARGET_VENUES)
                    or arxiv_id is not None
                )
                if not in_target:
                    continue
                group_papers[pid] = {
                    "paperId": pid,
                    "title": paper.get("title", ""),
                    "authors": ", ".join(a["name"] for a in (paper.get("authors") or [])[:4]),
                    "year": paper.get("year"),
                    "venue": venue,
                    "abstract": (paper.get("abstract") or "")[:600],
                    "url": paper.get("url") or (f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id else ""),
                    "source": "semantic_scholar",
                }

        if group_papers:
            # Mark as seen
            seen_ids.update(group_papers.keys())
            results_by_group[group_name] = list(group_papers.values())

    return results_by_group

# ──────────────────────────────────────────────
# CLAUDE — summarize & score
# ──────────────────────────────────────────────
def summarize_papers(papers: list[dict]) -> list[dict]:
    """
    For each paper, use Claude to generate:
    - one-sentence Korean/English summary
    - HCI relevance score (0–10) for Soohwan's research
    - relevance rationale (one phrase)
    """
    if not papers:
        return []

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    system_prompt = """You are a research assistant for Soohwan, a PhD candidate in HCI at UNIST.
His research focuses on: AI-mediated group dynamics, social influence in multi-agent settings,
Group-Centered AI, minority support systems, LLM-based interventions for group decision-making,
and reflective interfaces for value conflict visualization.
Target venues: ACM CHI, CSCW, GROUP, UIST, IUI, DIS, FAccT, C&C, IMWUT, IJHCI, IJHCS, arXiv.

For each paper, return ONLY valid JSON (no markdown) in this format:
{
  "summary": "<one sentence in English, max 25 words>",
  "score": <integer 0-10, relevance to Soohwan's research>,
  "rationale": "<3-5 word phrase explaining score>"
}"""

    enriched = []
    for paper in papers:
        content = f"Title: {paper.get('title','')}\nAuthors: {paper.get('authors','')}\nVenue: {paper.get('venue','')}\nAbstract: {paper.get('abstract') or paper.get('snippet','')}"
        try:
            msg = client.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=200,
                system=system_prompt,
                messages=[{"role": "user", "content": content}],
            )
            result = json.loads(msg.content[0].text)
            paper.update(result)
        except Exception:
            paper["summary"] = ""
            paper["score"] = 0
            paper["rationale"] = ""
        enriched.append(paper)

    # Sort by score descending
    enriched.sort(key=lambda p: p.get("score", 0), reverse=True)
    return enriched

# ──────────────────────────────────────────────
# EMAIL RENDERING
# ──────────────────────────────────────────────
SCORE_COLOR = {
    range(9, 11): "#1a6b3c",   # dark green
    range(7, 9):  "#2d9e5f",   # green
    range(5, 7):  "#e67e22",   # orange
    range(0, 5):  "#95a5a6",   # grey
}

def score_badge_color(score: int) -> str:
    for r, color in SCORE_COLOR.items():
        if score in r:
            return color
    return "#95a5a6"

def render_paper_card(paper: dict) -> str:
    score = paper.get("score", 0)
    color = score_badge_color(score)
    title = paper.get("title", "Untitled")
    authors = paper.get("authors", "")
    venue = paper.get("venue", "")
    summary = paper.get("summary", "")
    rationale = paper.get("rationale", "")
    url = paper.get("url", "#")

    return f"""
    <tr>
      <td style="padding:12px 0; border-bottom:1px solid #f0f0f0;">
        <table width="100%" cellpadding="0" cellspacing="0">
          <tr>
            <td style="width:36px; vertical-align:top; padding-top:2px;">
              <div style="
                width:32px; height:32px; border-radius:6px;
                background:{color}; color:#fff;
                font-size:12px; font-weight:700;
                text-align:center; line-height:32px;
              ">{score}</div>
            </td>
            <td style="padding-left:12px;">
              <a href="{url}" style="color:#1a1a2e; font-size:14px; font-weight:600; text-decoration:none; line-height:1.4;">
                {title}
              </a><br>
              <span style="color:#666; font-size:12px;">{authors}</span>
              {f'<span style="color:#999; font-size:11px;"> · {venue}</span>' if venue else ''}
              {f'<p style="margin:6px 0 0; color:#444; font-size:13px; line-height:1.5;">{summary}</p>' if summary else ''}
              {f'<span style="color:{color}; font-size:11px; font-weight:500;">{rationale}</span>' if rationale else ''}
            </td>
          </tr>
        </table>
      </td>
    </tr>"""

def render_section(title: str, emoji: str, papers: list[dict], description: str = "") -> str:
    if not papers:
        return ""
    cards = "".join(render_paper_card(p) for p in papers)
    return f"""
    <tr>
      <td style="padding:24px 0 8px;">
        <p style="margin:0 0 4px; font-size:11px; font-weight:700; letter-spacing:1.5px; color:#999; text-transform:uppercase;">{emoji} {title}</p>
        {f'<p style="margin:0 0 12px; font-size:12px; color:#aaa;">{description}</p>' if description else ''}
        <table width="100%" cellpadding="0" cellspacing="0">
          {cards}
        </table>
      </td>
    </tr>"""

def build_html_email(
    gmail_papers: list[dict],
    s2_groups: dict[str, list[dict]],
    date_str: str,
) -> str:
    total = len(gmail_papers) + sum(len(v) for v in s2_groups.values())

    # Section 1
    sec1 = render_section(
        "Scholar Alerts — Related Research",
        "🔔",
        gmail_papers,
        "From researchers you follow on Google Scholar",
    ) if gmail_papers else ""

    # Section 2
    sec2_blocks = ""
    for group_name, papers in s2_groups.items():
        sec2_blocks += render_section(group_name, "📄", papers)

    return f"""<!DOCTYPE html>
<html>
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"></head>
<body style="margin:0; padding:0; background:#f5f5f7; font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#f5f5f7; padding:32px 16px;">
    <tr><td align="center">
      <table width="600" cellpadding="0" cellspacing="0" style="background:#ffffff; border-radius:12px; overflow:hidden; box-shadow:0 1px 3px rgba(0,0,0,0.08);">

        <!-- Header -->
        <tr>
          <td style="background:#1a1a2e; padding:28px 32px;">
            <p style="margin:0; font-size:11px; font-weight:700; letter-spacing:2px; color:#6c63ff; text-transform:uppercase;">Research Digest</p>
            <h1 style="margin:6px 0 0; font-size:22px; font-weight:700; color:#ffffff; letter-spacing:-0.3px;">
              {date_str}
            </h1>
            <p style="margin:8px 0 0; font-size:13px; color:#8888aa;">
              {total} new paper{"s" if total != 1 else ""} · Scored by relevance to your research
            </p>
          </td>
        </tr>

        <!-- Score legend -->
        <tr>
          <td style="padding:12px 32px; background:#f9f9fc; border-bottom:1px solid #ebebf0;">
            <table cellpadding="0" cellspacing="0">
              <tr>
                <td style="padding-right:16px; font-size:11px; color:#666;">Relevance score:</td>
                {''.join(f'<td style="padding-right:12px;"><span style="display:inline-block;width:20px;height:20px;border-radius:4px;background:{score_badge_color(s)};color:#fff;font-size:10px;font-weight:700;text-align:center;line-height:20px;">{s}</span><span style="font-size:11px;color:#888;"> {label}</span></td>' for s, label in [(9,"Core"),(7,"High"),(5,"Mid"),(3,"Low")])}
              </tr>
            </table>
          </td>
        </tr>

        <!-- Body -->
        <tr>
          <td style="padding:8px 32px 32px;">
            <table width="100%" cellpadding="0" cellspacing="0">
              {sec1}
              {sec2_blocks}
            </table>
          </td>
        </tr>

        <!-- Footer -->
        <tr>
          <td style="padding:20px 32px; background:#f9f9fc; border-top:1px solid #ebebf0;">
            <p style="margin:0; font-size:11px; color:#aaa; text-align:center;">
              Auto-generated by Scholar Digest · Sources: Google Scholar Alerts + Semantic Scholar API + Claude<br>
              Bi-weekly on Mon &amp; Thu · UNIST Expressive Computing Lab
            </p>
          </td>
        </tr>

      </table>
    </td></tr>
  </table>
</body>
</html>"""

# ──────────────────────────────────────────────
# EMAIL SENDING
# ──────────────────────────────────────────────
def send_email(html_body: str, subject: str):
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = SMTP_USER
    msg["To"]      = RECIPIENT_EMAIL
    msg.attach(MIMEText(html_body, "html"))

    with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
        server.ehlo()
        server.starttls()
        server.login(SMTP_USER, SMTP_PASSWORD)
        server.sendmail(SMTP_USER, RECIPIENT_EMAIL, msg.as_string())
    print(f"✅ Digest sent to {RECIPIENT_EMAIL}")

# ──────────────────────────────────────────────
# MAIN
# ──────────────────────────────────────────────
def main():
    today = datetime.date.today()
    date_str = today.strftime("%B %d, %Y")
    subject = f"Research Digest · {today.strftime('%a %b %d')}"

    seen_ids = load_seen_ids()

    # Section 1: Gmail Scholar alerts
    print("📬 Fetching Gmail Scholar alerts...")
    try:
        gmail_service = get_gmail_service()
        raw_gmail = fetch_scholar_alert_papers(gmail_service, seen_ids)
        gmail_papers = summarize_papers(raw_gmail)
        print(f"   {len(gmail_papers)} papers from Scholar alerts")
    except Exception as e:
        print(f"   ⚠️ Gmail fetch failed: {e}")
        gmail_papers = []

    # Section 2: Semantic Scholar
    print("🔍 Searching Semantic Scholar...")
    raw_s2 = fetch_semantic_scholar_papers(seen_ids)
    s2_groups = {}
    for group_name, papers in raw_s2.items():
        enriched = summarize_papers(papers)
        # Only include papers with score >= 5
        high_relevance = [p for p in enriched if p.get("score", 0) >= 5]
        if high_relevance:
            s2_groups[group_name] = high_relevance
        print(f"   {group_name}: {len(high_relevance)} relevant papers")

    # Build & send
    if not gmail_papers and not s2_groups:
        print("ℹ️  No new papers this round, skipping email.")
        save_seen_ids(seen_ids)
        return

    html = build_html_email(gmail_papers, s2_groups, date_str)
    send_email(html, subject)
    save_seen_ids(seen_ids)

if __name__ == "__main__":
    main()
