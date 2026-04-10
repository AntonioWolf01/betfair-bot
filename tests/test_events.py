"""Test: fetch upcoming soccer events from Betfair to verify API works."""
from datetime import datetime, timedelta
from betfair_auth import login, api_request, load_config

config = load_config()
headers = login(config)

# Fetch soccer events for the next 7 days
date_from = datetime.now()
date_to = date_from + timedelta(days=7)

params = {
    "filter": {
        "eventTypeIds": ["1"],
        "marketStartTime": {
            "from": date_from.strftime("%Y-%m-%dT00:00:00Z"),
            "to": date_to.strftime("%Y-%m-%dT23:59:59Z"),
        },
    },
    "maxResults": "20",
}
events = api_request(headers, "listEvents", params)
print(f"Found {len(events)} soccer events in next 7 days:\n")
for ev in events[:20]:
    e = ev["event"]
    print(f"  {e['openDate'][:16]} | {e['name']} (id: {e['id']})")
