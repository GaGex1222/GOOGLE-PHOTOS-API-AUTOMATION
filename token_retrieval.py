import os
import pickle
import requests
import time
import webbrowser
import uuid
from datetime import datetime
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request

# Full Google Photos Library API scope for reading all media
SCOPES = [
    'https://www.googleapis.com/auth/photoslibrary.readonly',  # full library read
    'https://www.googleapis.com/auth/photospicker.mediaitems.readonly'  # for Picker UI
]

TOKEN_FILE = "token.pickle"
CLIENT_SECRET_FILE = "client_secret.json"

# --------------------------
# 1️⃣ OAuth / Get Credentials
# --------------------------
def get_credentials():
    creds = None
    if os.path.exists(TOKEN_FILE):
        with open(TOKEN_FILE, 'rb') as token:
            creds = pickle.load(token)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            # Exponential backoff for refresh
            for delay in [1, 2, 4, 8, 16]:
                try:
                    creds.refresh(Request())
                    break
                except Exception:
                    if delay == 16:
                        print("Failed to refresh credentials.")
                    time.sleep(delay)

        if not creds or not creds.valid:
            if not os.path.exists(CLIENT_SECRET_FILE):
                raise FileNotFoundError(f"Missing {CLIENT_SECRET_FILE} in folder!")
            flow = InstalledAppFlow.from_client_secrets_file(CLIENT_SECRET_FILE, SCOPES)
            creds = flow.run_local_server(port=8080)

        with open(TOKEN_FILE, 'wb') as token:
            pickle.dump(creds, token)

    return creds

# --------------------------
# 2️⃣ Start Picker Session
# --------------------------
def start_picker_flow():
    creds = get_credentials()
    url = 'https://photospicker.googleapis.com/v1/sessions'
    headers = {
        'Authorization': f'Bearer {creds.token}',
        'Content-type': 'application/json'
    }

    request_id = str(uuid.uuid4())
    data = {
        "pickingConfig": {
            "maxItemCount": 1000
        }
    }
    params = {"requestId": request_id}

    print(f"Creating Picker Session (Request ID: {request_id})...")
    response = requests.post(url, headers=headers, json=data, params=params)

    if response.status_code != 200:
        print(f"Error creating session ({response.status_code}): {response.text}")
        return

    res = response.json()
    picker_uri = res.get("pickerUri")
    session_id = res.get("id")

    if picker_uri and "/autoclose" not in picker_uri:
        picker_uri += "/autoclose"

    print(f"\n--- SESSION CREATED ---")
    print(f"ID: {session_id}")
    print(f"Opening browser to: {picker_uri}")

    webbrowser.open(picker_uri)
    input("\nOnce selection is complete and browser closes, press Enter to retrieve media...")

    get_picked_items(session_id, creds.token)

# --------------------------
# 3️⃣ Download Media Items
# --------------------------
def get_picked_items(session_id, token):
    """
    Downloads media items selected in Picker session.
    - Images: baseUrl=d
    - Videos: baseUrl=dv
    - Organizes into downloads/YYYY MONTH/
    """
    picker_api_url = "https://photospicker.googleapis.com/v1/mediaItems"
    headers = {"Authorization": f"Bearer {token}"}

    os.makedirs("downloads", exist_ok=True)

    next_page_token = None
    total_downloaded = 0

    print("\nRetrieving selected media items...\n")

    while True:
        params = {"sessionId": session_id}
        if next_page_token:
            params["pageToken"] = next_page_token

        response = requests.get(picker_api_url, headers=headers, params=params)
        if response.status_code != 200:
            print(f"Error retrieving items ({response.status_code}): {response.text}")
            return

        data = response.json()
        items = data.get("mediaItems", [])

        if not items and total_downloaded == 0:
            print("No items were picked.")
            return

        for item in items:
            media_file = item.get("mediaFile", {})
            filename = media_file.get("filename", "unknown_file")
            base_url = media_file.get("baseUrl")
            create_time = item.get("createTime")
            mime_type = media_file.get("mimeType", "")

            # Parse creation date for folder
            try:
                dt = datetime.fromisoformat(create_time.replace("Z", "+00:00"))
                year = dt.strftime("%Y")
                month = dt.strftime("%B").upper()
            except Exception:
                year = "UNKNOWN_YEAR"
                month = "UNKNOWN_MONTH"

            folder_path = os.path.join("downloads", f"{year} {month}")
            os.makedirs(folder_path, exist_ok=True)

            # Unique filename
            unique_filename = f"{item.get('id')}_{filename}"
            file_path = os.path.join(folder_path, unique_filename)

            try:
                # Detect type and set proper download URL
                if mime_type.startswith("video/"):
                    if not base_url:
                        print(f"Skipping video {filename} (missing baseUrl)")
                        continue
                    download_url = f"{base_url}=dv"
                else:
                    if not base_url:
                        print(f"Skipping image {filename} (missing baseUrl)")
                        continue
                    download_url = f"{base_url}=d"

                # Stream download safely
                with requests.get(download_url, headers=headers, stream=True) as r:
                    r.raise_for_status()
                    with open(file_path, "wb") as f:
                        for chunk in r.iter_content(chunk_size=8192):
                            if chunk:
                                f.write(chunk)

                print(f"✅ Downloaded: {unique_filename} → {year} {month}")
                total_downloaded += 1

            except Exception as e:
                print(f"❌ Failed to download {filename}: {e}")

        next_page_token = data.get("nextPageToken")
        if not next_page_token:
            break

    print(f"\nDownload complete. {total_downloaded} files saved in date-based folders.")

# --------------------------
# 4️⃣ Main
# --------------------------
if __name__ == '__main__':
    start_picker_flow()