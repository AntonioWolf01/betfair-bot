"""
Fetch all Betfair teams from our target leagues and build the mapping.
Non-interactive: prints results and saves mapping automatically.
"""
from datetime import datetime, timedelta
from betfair_auth import login, api_request, load_config
from excel_reader import read_predictions
from team_mapper import save_mapping
from thefuzz import fuzz

# Exact Betfair competition IDs for our leagues
TARGET_COMPETITIONS = {
    "10932509": "English Premier League",
    "81": "Italian Serie A",
    "55": "French Ligue 1",
    "117": "Spanish La Liga",
}


def main():
    config = load_config()
    headers = login(config)

    # Step 1: Find Bundesliga + secondary leagues
    print("Fetching all competitions to find Bundesliga...")
    comps = api_request(headers, "listCompetitions", {
        "filter": {"eventTypeIds": ["1"]}
    })

    target_ids = dict(TARGET_COMPETITIONS)

    for c in comps:
        name = c["competition"]["name"]
        cid = c["competition"]["id"]
        if "bundes" in name.lower() or "german" in name.lower():
            print(f"  Found: {name} (id: {cid})")
            if "2." not in name and "zweite" not in name.lower():
                target_ids[cid] = name
        if name in ("Italian Serie B", "French Ligue 2", "EFL Championship"):
            target_ids[cid] = name
            print(f"  Found: {name} (id: {cid})")
        if "segunda" in name.lower() and "spanish" in name.lower():
            target_ids[cid] = name
            print(f"  Found: {name} (id: {cid})")

    print(f"\nTarget competitions ({len(target_ids)}):")
    for cid, name in sorted(target_ids.items(), key=lambda x: x[1]):
        print(f"  {name} (id: {cid})")

    # Step 2: Fetch events per league
    all_bf_teams = {}

    date_from = datetime.now()
    date_to = date_from + timedelta(days=60)

    for comp_id, comp_name in target_ids.items():
        events = api_request(headers, "listEvents", {
            "filter": {
                "eventTypeIds": ["1"],
                "competitionIds": [str(comp_id)],
                "marketStartTime": {
                    "from": date_from.strftime("%Y-%m-%dT00:00:00Z"),
                    "to": date_to.strftime("%Y-%m-%dT23:59:59Z"),
                },
            },
            "maxResults": "200",
        })

        teams = set()
        for ev in events:
            name = ev["event"]["name"]
            if " v " in name:
                parts = name.split(" v ", 1)
                teams.add(parts[0].strip())
                teams.add(parts[1].strip())

        for t in teams:
            all_bf_teams[t] = comp_name

        print(f"\n  {comp_name}: {len(events)} events, {len(teams)} teams")
        for t in sorted(teams):
            print(f"    {t}")

    # Step 3: Read Excel teams
    matches, _ = read_predictions()
    excel_teams = set()
    for m in matches:
        excel_teams.add(m["home_team"])
        excel_teams.add(m["away_team"])
    excel_teams = sorted(excel_teams)

    bf_team_list = sorted(all_bf_teams.keys())

    # Step 4: Match
    print(f"\n{'='*60}")
    print(f"  MATCHING {len(excel_teams)} Excel teams -> {len(bf_team_list)} Betfair teams")
    print(f"{'='*60}\n")

    mapping = {}
    exact = []
    auto_matched = []
    unmatched = []

    for team in excel_teams:
        if team in all_bf_teams:
            exact.append((team, team))
            continue

        candidates = []
        for bf in bf_team_list:
            score = max(
                fuzz.ratio(team.lower(), bf.lower()),
                fuzz.token_sort_ratio(team.lower(), bf.lower()),
                fuzz.partial_ratio(team.lower(), bf.lower()),
            )
            candidates.append((bf, score))
        candidates.sort(key=lambda x: -x[1])

        best = candidates[0]
        if best[1] >= 80:
            mapping[team] = best[0]
            auto_matched.append((team, best[0], best[1]))
        else:
            unmatched.append((team, candidates[:3]))

    print("EXACT MATCHES:")
    for excel, bf in exact:
        print(f"  OK  {excel}")

    print(f"\nAUTO-MATCHED (score >= 80):")
    for excel, bf, score in auto_matched:
        print(f"  ~{score:3d}  {excel:40s} -> {bf}")

    print(f"\nUNMATCHED (need manual mapping):")
    for excel, top3 in unmatched:
        suggestions = " | ".join(f"{bf}({s})" for bf, s in top3)
        print(f"  ???  {excel:40s}  Best: {suggestions}")

    save_mapping(mapping)
    print(f"\nSaved {len(mapping)} auto-mappings to team_mapping.json")

    if unmatched:
        print(f"\n{len(unmatched)} teams still need manual mapping.")
        print("Edit team_mapping.json to add them manually.")


if __name__ == "__main__":
    main()
