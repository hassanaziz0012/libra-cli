import os
import argparse
import re
import json
import urllib.parse
from typing import List, Dict, Tuple
from dotenv import load_dotenv
import os.path
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

# Load environment variables
load_dotenv()

CREDENTIALS_FILE = "credentials.json"
BASE_URL = "https://www.hassandev.me"

# Scopes required to interact with Drive and Docs APIs
SCOPES = [
    'https://www.googleapis.com/auth/drive',
    'https://www.googleapis.com/auth/documents'
]

def authenticate():
    creds = None
    # The file token.json stores the user's access and refresh tokens, and is
    # created automatically when the authorization flow completes for the first
    # time.
    if os.path.exists('token.json'):
        creds = Credentials.from_authorized_user_file('token.json', SCOPES)
        
    # If there are no (valid) credentials available, let the user log in.
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists('client_secret.json'):
                print("Error: client_secret.json not found. Please place it in the same directory.")
                return None, None
            flow = InstalledAppFlow.from_client_secrets_file(
                'client_secret.json', SCOPES)
            creds = flow.run_local_server(port=0)
        # Save the credentials for the next run
        with open('token.json', 'w') as token:
            token.write(creds.to_json())
            
    drive_service = build('drive', 'v3', credentials=creds)
    docs_service = build('docs', 'v1', credentials=creds)
    
    return drive_service, docs_service

def parse_markdown(md_text: str) -> List[Dict]:
    lines = md_text.split('\n')
    blocks = []
    
    for line in lines:
        line = line.strip()
        if not line:
            continue
            
        # Ignore imports
        if line.startswith('import '):
            continue
            
        # Ignore JSX start/end
        if line.startswith('<p') or line.startswith('</p>') or line.startswith('<SocialIcons') or line.startswith('<Note'):
            continue
            
        # Image matching
        img_match1 = re.search(r'<img\s+src="([^"]+)"\s*/>', line)
        img_match2 = re.search(r'!\[.*?\]\((.*?)\)', line)
        
        if img_match1 or img_match2:
            url = img_match1.group(1) if img_match1 else img_match2.group(1)
            if url.startswith('/'):
                url = BASE_URL + url
                
            if url.lower().endswith('.webp'):
                url = f"https://wsrv.nl/?url={urllib.parse.quote(url, safe='')}&output=png"
                
            blocks.append({'type': 'image', 'url': url})
            continue
            
        # Headings
        heading_match = re.match(r'^(#{1,6})\s+(.*)', line)
        if heading_match:
            level = len(heading_match.group(1))
            text = heading_match.group(2)
            blocks.append({'type': 'heading', 'level': level, 'text': text})
            continue
            
        # List items
        list_match = re.match(r'^[-*]\s+(.*)', line)
        if list_match:
            text = list_match.group(1)
            blocks.append({'type': 'list_item', 'text': text})
            continue
            
        # Otherwise paragraph
        blocks.append({'type': 'paragraph', 'text': line})
        
    return blocks

def process_inline_styles(text: str, current_index: int) -> Tuple[str, List[Dict]]:
    styles = []
    
    # Links [text](url)
    while True:
        m = re.search(r'\[([^\]]+)\]\(([^)]+)\)', text)
        if not m:
            break
        start = m.start()
        link_text = m.group(1)
        url = m.group(2)
        end = start + len(link_text)
        
        styles.append({
            'updateTextStyle': {
                'range': {'startIndex': current_index + start, 'endIndex': current_index + end},
                'textStyle': {'link': {'url': url}},
                'fields': 'link'
            }
        })
        text = text[:m.start()] + link_text + text[m.end():]

    # Bold **text**
    while True:
        m = re.search(r'\*\*([^*]+)\*\*', text)
        if not m:
            break
        start = m.start()
        bold_text = m.group(1)
        end = start + len(bold_text)
        
        styles.append({
            'updateTextStyle': {
                'range': {'startIndex': current_index + start, 'endIndex': current_index + end},
                'textStyle': {'bold': True},
                'fields': 'bold'
            }
        })
        text = text[:m.start()] + bold_text + text[m.end():]
        
    # Italic _text_
    while True:
        m = re.search(r'_([^_]+)_', text)
        if not m:
            break
        start = m.start()
        italic_text = m.group(1)
        end = start + len(italic_text)
        
        styles.append({
            'updateTextStyle': {
                'range': {'startIndex': current_index + start, 'endIndex': current_index + end},
                'textStyle': {'italic': True},
                'fields': 'italic'
            }
        })
        text = text[:m.start()] + italic_text + text[m.end():]

    return text, styles

def build_requests(blocks: List[Dict]) -> List[Dict]:
    requests = []
    current_index = 1
    
    for block in blocks:
        if block['type'] == 'heading':
            text, styles = process_inline_styles(block['text'], current_index)
            text_to_insert = text + "\n"
            requests.append({
                "insertText": {"location": {"index": current_index}, "text": text_to_insert}
            })
            requests.append({
                "updateParagraphStyle": {
                    "range": {"startIndex": current_index, "endIndex": current_index + len(text_to_insert)},
                    "paragraphStyle": {"namedStyleType": f"HEADING_{block['level']}"},
                    "fields": "namedStyleType"
                }
            })
            requests.extend(styles)
            current_index += len(text_to_insert)
            
        elif block['type'] == 'paragraph':
            text, styles = process_inline_styles(block['text'], current_index)
            text_to_insert = text + "\n"
            requests.append({
                "insertText": {"location": {"index": current_index}, "text": text_to_insert}
            })
            requests.append({
                "updateParagraphStyle": {
                    "range": {"startIndex": current_index, "endIndex": current_index + len(text_to_insert)},
                    "paragraphStyle": {"namedStyleType": "NORMAL_TEXT"},
                    "fields": "namedStyleType"
                }
            })
            requests.extend(styles)
            current_index += len(text_to_insert)
            
        elif block['type'] == 'list_item':
            text, styles = process_inline_styles(block['text'], current_index)
            text_to_insert = text + "\n"
            requests.append({
                "insertText": {"location": {"index": current_index}, "text": text_to_insert}
            })
            requests.append({
                "createParagraphBullets": {
                    "range": {"startIndex": current_index, "endIndex": current_index + len(text_to_insert)},
                    "bulletPreset": "BULLET_DISC_CIRCLE_SQUARE"
                }
            })
            requests.extend(styles)
            current_index += len(text_to_insert)
            
        elif block['type'] == 'image':
            requests.append({
                "insertText": {"location": {"index": current_index}, "text": "\n"}
            })
            requests.append({
                "insertInlineImage": {
                    "location": {"index": current_index},
                    "uri": block['url'],
                    "objectSize": {"width": {"magnitude": 400, "unit": "PT"}}
                }
            })
            current_index += 2

    return requests

def create_google_doc(docs_service, drive_service, title: str, folder_id: str) -> str:
    # Create the document
    doc = docs_service.documents().create(body={'title': title}).execute()
    doc_id = doc.get('documentId')
    
    # Move it to the specified folder
    if folder_id:
        file = drive_service.files().get(fileId=doc_id, fields='parents').execute()
        previous_parents = ",".join(file.get('parents', []))
        
        drive_service.files().update(
            fileId=doc_id,
            addParents=folder_id,
            removeParents=previous_parents,
            fields='id, parents'
        ).execute()
        
    return doc_id

def main():
    parser = argparse.ArgumentParser(description="Convert MDX file to Google Doc")
    parser.add_argument("filepath", help="Path to the MDX file")
    args = parser.parse_args()

    if not os.path.exists(args.filepath):
        print(f"Error: File '{args.filepath}' not found.")
        return

    folder_id = os.environ.get("GOOGLE_DRIVE_FOLDER_ID")
    if not folder_id:
        print("Error: GOOGLE_DRIVE_FOLDER_ID not set in environment.")
        return

    print("Authenticating...")
    drive_service, docs_service = authenticate()
    if not drive_service or not docs_service:
        print("Failed to authenticate.")
        return

    print(f"Reading {args.filepath}...")
    with open(args.filepath, 'r', encoding='utf-8') as f:
        md_text = f.read()

    filename = os.path.basename(args.filepath)
    title = os.path.splitext(filename)[0].replace("-", " ").title()

    print(f"Creating Google Doc '{title}'...")
    doc_id = create_google_doc(docs_service, drive_service, title, folder_id)
    print(f"Document created with ID: {doc_id}")

    print("Parsing MDX...")
    blocks = parse_markdown(md_text)
    
    print("Building API requests...")
    requests = build_requests(blocks)
    
    if requests:
        print(f"Sending {len(requests)} update requests to Google Docs...")
        try:
            docs_service.documents().batchUpdate(
                documentId=doc_id,
                body={'requests': requests}
            ).execute()
            print("Successfully populated the document!")
        except Exception as e:
            print(f"Error updating document: {e}")
    else:
        print("No content to insert.")

if __name__ == '__main__':
    main()
