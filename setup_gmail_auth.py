#!/usr/bin/env python3
"""
Run this ONCE locally to generate Gmail OAuth token.
Outputs token.json content → paste into GitHub Secret GMAIL_TOKEN_JSON.

Usage:
  pip install google-auth-oauthlib google-auth-httplib2 google-api-python-client
  python setup_gmail_auth.py
"""

import json
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]

def main():
    print("=== Gmail OAuth Setup ===\n")
    print("Prerequisites:")
    print("1. Go to https://console.cloud.google.com/")
    print("2. Create a project (or select existing)")
    print("3. Enable 'Gmail API'")
    print("4. Create OAuth 2.0 credentials → Desktop App")
    print("5. Download credentials.json and place it here\n")

    input("Press Enter when credentials.json is ready...")

    flow = InstalledAppFlow.from_client_secrets_file("credentials.json", SCOPES)
    creds = flow.run_local_server(port=0)

    token_data = {
        "token": creds.token,
        "refresh_token": creds.refresh_token,
        "token_uri": creds.token_uri,
        "client_id": creds.client_id,
        "client_secret": creds.client_secret,
        "scopes": list(creds.scopes),
    }

    with open("token.json", "w") as f:
        json.dump(token_data, f, indent=2)

    print("\n✅ token.json saved!")
    print("\n>>> Copy the content below into GitHub Secret 'GMAIL_TOKEN_JSON':\n")
    print(json.dumps(token_data, indent=2))

if __name__ == "__main__":
    main()
