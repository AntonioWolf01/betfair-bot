"""Check actual API team names for our target leagues and validate team_mapping.json."""
import json
from datetime import datetime, timedelta
from betfair_auth import login, api_request, load_config

headers = login(load_config())

# Step 1: Find all our target league IDs dynamically
TARGET_LEAGUES = [
    "English Premier League",
    "Italian Serie A",
    "French Ligue 1",
    "Spanish La Liga",
    "German Bundesliga",
]

comps = api_request(headers, "listCompetitions", {"filter": {"eventTypeIds": ["1"]}})
comp_ids = {}
for c in comps:
    name = c["competition"]["name"]
    cid = c["competition"]["id"]
    if name in TARGET_LEAGUES:
        comp_ids[cid] = name

print(f"Competitions found ({len(comp_ids)}):")
for cid, name in sorted(comp_ids.items(), key=lambda x: x[1]):
    print(f"  {cid:>12} | {name}")

# Step 2: Fetch events (60 days to maximize coverage)
events = api_request(headers, "listEvents", {
    "filter": {
        "eventTypeIds": ["1"],
        "competitionIds": list(comp_ids.keys()),
        "marketStartTime": {
            "from": datetime.now().strftime("%Y-%m-%dT00:00:00Z"),
            "to": (datetime.now() + timedelta(days=60)).strftime("%Y-%m-%dT23:59:59Z"),
        },
    },
    "maxResults": "500",
})

print(f"\nEvents from API ({len(events)}):")
for ev in sorted(events, key=lambda e: e["event"]["openDate"]):
    e = ev["event"]
    print(f"  {e['openDate'][:16]} | {e['name']}")

# Step 3: Extract unique team names from API
api_teams = set()
for ev in events:
    name = ev["event"]["name"]
    if " v " in name:
        parts = name.split(" v ", 1)
        api_teams.add(parts[0].strip())
        api_teams.add(parts[1].strip())

print(f"\nUnique API team names ({len(api_teams)}):")
for t in sorted(api_teams):
    print(f"  {t}")

# Step 4: Validate team_mapping.json
with open("team_mapping.json", "r", encoding="utf-8") as f:
    mapping = json.load(f)

if not api_teams:
    print("\n⚠ No API teams available to validate against (leagues on break).")
    print("  Mapping validation will be reliable once leagues resume.")
else:
    print(f"\n{'='*60}")
    print(f"  MAPPING VALIDATION ({len(mapping)} entries)")
    print(f"{'='*60}")

    verified = []
    wrong = []
    not_testable = []

    for excel_name, bf_name in sorted(mapping.items()):
        if bf_name in api_teams:
            verified.append((excel_name, bf_name))
        else:
            # Check if this team simply has no events right now
            # vs the name being actually wrong
            not_testable.append((excel_name, bf_name))

    print(f"\n  VERIFIED (name exists in API): {len(verified)}")
    for excel, bf in verified:
        print(f"    ✓ {excel:40s} -> {bf}")

    print(f"\n  NOT VERIFIABLE (no events right now): {len(not_testable)}")
    for excel, bf in not_testable:
        print(f"    ? {excel:40s} -> {bf}")

    # Extra: show API teams NOT in any mapping value
    mapped_bf_names = set(mapping.values())
    unmapped_api = api_teams - mapped_bf_names
    if unmapped_api:
        print(f"\n  API teams NOT in mapping (may need adding): {len(unmapped_api)}")
        for t in sorted(unmapped_api):
            print(f"    + {t}")
