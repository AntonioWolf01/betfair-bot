"""Quick test: verify Betfair login and API connection."""
from betfair_auth import login, api_request, load_config

config = load_config()
print("Testing login...")
headers = login(config)

print("Testing API call (listEventTypes)...")
result = api_request(headers, "listEventTypes", {"filter": {}})
for et in result[:5]:
    etype = et["eventType"]
    print(f"  {etype['id']}: {etype['name']} ({et['marketCount']} markets)")

print("\nConnection OK!")
