#!/usr/bin/env python3
"""Download PDF attachments from Gmail messages matching a query.

One-time setup:
  1. Go to https://console.cloud.google.com/ -> create (or pick) a project.
  2. Enable the Gmail API (APIs & Services -> Library -> Gmail API).
  3. APIs & Services -> Credentials -> Create Credentials -> OAuth client ID
     -> Application type "Desktop app". Download the JSON and save it as
     credentials.json next to this script.
  4. pip install google-api-python-client google-auth-oauthlib

Usage:
  python3 download_gmail_attachments.py                # W folio/ledger PDFs
  python3 download_gmail_attachments.py --query 'from:hyatt.com has:attachment filename:pdf' --out hyatt_pdfs

The first run opens a browser window to authorize read-only Gmail access;
the token is cached in token.json for subsequent runs.
"""

import argparse
import base64
import os
import re

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]

DEFAULT_QUERY = (
    "from:Robert.Didonato@whotels.com {subject:folio subject:ledger} "
    "has:attachment after:2024/08/01"
)


def get_service():
    creds = None
    if os.path.exists("token.json"):
        creds = Credentials.from_authorized_user_file("token.json", SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file("credentials.json", SCOPES)
            creds = flow.run_local_server(port=0)
        with open("token.json", "w") as f:
            f.write(creds.to_json())
    return build("gmail", "v1", credentials=creds)


def iter_pdf_parts(payload):
    stack = [payload]
    while stack:
        part = stack.pop()
        stack.extend(part.get("parts", []))
        filename = part.get("filename") or ""
        if filename.lower().endswith(".pdf"):
            yield filename, part["body"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--query", default=DEFAULT_QUERY, help="Gmail search query")
    ap.add_argument("--out", default="folio_pdfs", help="Output directory")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    svc = get_service()

    message_ids, token = [], None
    while True:
        resp = (
            svc.users()
            .messages()
            .list(userId="me", q=args.query, pageToken=token, maxResults=500)
            .execute()
        )
        message_ids += [m["id"] for m in resp.get("messages", [])]
        token = resp.get("nextPageToken")
        if not token:
            break
    print(f"{len(message_ids)} matching messages")

    saved = 0
    for mid in message_ids:
        msg = svc.users().messages().get(userId="me", id=mid, format="full").execute()
        headers = {h["name"]: h["value"] for h in msg["payload"].get("headers", [])}
        subject = headers.get("Subject", "no-subject")
        date = headers.get("Date", "")
        m = re.search(r"(\d{1,2}) (\w{3}) (\d{4})", date)
        stamp = f"{m.group(3)}-{m.group(2)}-{int(m.group(1)):02d}" if m else mid
        for filename, body in iter_pdf_parts(msg["payload"]):
            att_id = body.get("attachmentId")
            if att_id:
                att = (
                    svc.users()
                    .messages()
                    .attachments()
                    .get(userId="me", messageId=mid, id=att_id)
                    .execute()
                )
                data = att["data"]
            else:
                data = body.get("data", "")
            content = base64.urlsafe_b64decode(data)
            safe_subject = re.sub(r"[^\w\- ]", "", subject).strip().replace(" ", "_")
            path = os.path.join(args.out, f"{stamp}_{safe_subject}_{filename}")
            with open(path, "wb") as f:
                f.write(content)
            saved += 1
            print(f"saved {path}")
    print(f"done: {saved} PDFs in {args.out}/")


if __name__ == "__main__":
    main()
