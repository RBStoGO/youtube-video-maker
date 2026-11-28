# Run ONCE on your own computer to get a YouTube refresh token.
# Needs client_secret.json (downloaded from Google Cloud) in the same folder.
from google_auth_oauthlib.flow import InstalledAppFlow
flow = InstalledAppFlow.from_client_secrets_file(
    "client_secret.json", ["https://www.googleapis.com/auth/youtube"])
creds = flow.run_local_server(port=0)
print("\nYT_CLIENT_ID     =", creds.client_id)
print("YT_CLIENT_SECRET =", creds.client_secret)
print("YT_REFRESH_TOKEN =", creds.refresh_token)
