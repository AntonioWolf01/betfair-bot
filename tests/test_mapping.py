"""Test the team mapping against actual Betfair events."""
from datetime import datetime, timedelta
from betfair_auth import login, api_request, load_config
from team_mapper import load_mapping, match_event

config = load_config()
headers = login(config)

# Fetch all soccer events next 7 days
events = api_request(headers, "listEvents", {
    "filter": {
        "eventTypeIds": ["1"],
        "marketStartTime": {
            "from": datetime.now().strftime("%Y-%m-%dT00:00:00Z"),
            "to": (datetime.now() + timedelta(days=7)).strftime("%Y-%m-%dT23:59:59Z"),
        },
    },
    "maxResults": "1000",
})
print(f"Total events: {len(events)}\n")

# Test a few known team pairs
mapping = load_mapping()
test_pairs = [
    ("Toulouse", "Paris Saint Germain"),  # Should match the Ligue 1 event
    ("Rayo Vallecano", "Elche"),          # Should match the La Liga event
    ("Elche", "Rayo Vallecano"),          # Reversed
    ("Bayern Munich", "Union Berlin"),    # Probably not available now
    ("AC Milan", "Torino"),               # Probably not available now
]

for home, away in test_pairs:
    eid, ename, score = match_event(home, away, events, mapping)
    if eid:
        print(f"  MATCH  {home} vs {away} -> {ename} (score: {score:.0f})")
    else:
        print(f"  MISS   {home} vs {away} -> no event found")
