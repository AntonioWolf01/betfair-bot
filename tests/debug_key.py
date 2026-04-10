from dotenv import load_dotenv
import os

load_dotenv("config.env")
key = os.getenv("BETFAIR_APP_KEY", "")
print(f"Key length: {len(key)}")
print(f"Has leading/trailing spaces: {key != key.strip()}")
print(f"First 4 chars: {key[:4]}...")
print(f"Last 4 chars: ...{key[-4:]}")
print(f"All alphanumeric: {key.strip().isalnum()}")
