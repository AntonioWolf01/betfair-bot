import json
import os
from thefuzz import fuzz


MAPPING_FILE = "team_mapping.json"

# Known aliases: Excel name -> Betfair name
# This will be populated automatically on first run and can be manually edited
DEFAULT_ALIASES = {
    "RasenBallsport Leipzig": "RB Leipzig",
    "Borussia M.Gladbach": "B. Monchengladbach",
    "Parma Calcio 1913": "Parma",
    "FC Cologne": "FC Koln",
    "FC Heidenheim": "1. FC Heidenheim 1846",
    "Mainz 05": "Mainz",
    "St. Pauli": "FC St Pauli",
    "Hamburger SV": "Hamburg",
    "AC Milan": "Milan",
    "Athletic Club": "Ath Bilbao",
    "Paris Saint Germain": "Paris St-G",
}


def load_mapping():
    if os.path.exists(MAPPING_FILE):
        with open(MAPPING_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return dict(DEFAULT_ALIASES)


def save_mapping(mapping):
    with open(MAPPING_FILE, "w", encoding="utf-8") as f:
        json.dump(mapping, f, indent=2, ensure_ascii=False)


def fuzzy_match_team(excel_name, betfair_names, mapping=None):
    """
    Find the best matching Betfair team name for an Excel team name.

    1. Check exact match
    2. Check mapping table
    3. Fuzzy match with threshold 75
    """
    if mapping is None:
        mapping = {}

    # Exact match
    if excel_name in betfair_names:
        return excel_name, 100

    # Mapping lookup
    mapped = mapping.get(excel_name)
    if mapped and mapped in betfair_names:
        return mapped, 100

    # Fuzzy match
    best_score = 0
    best_match = None
    for bf_name in betfair_names:
        score = max(
            fuzz.ratio(excel_name.lower(), bf_name.lower()),
            fuzz.partial_ratio(excel_name.lower(), bf_name.lower()),
            fuzz.token_sort_ratio(excel_name.lower(), bf_name.lower()),
        )
        if score > best_score:
            best_score = score
            best_match = bf_name

    return best_match, best_score


def match_event(home_team, away_team, betfair_events, mapping=None):
    """
    Find the Betfair event matching a home/away team pair.

    betfair_events: list of dicts with 'event' key containing 'id', 'name'
    Returns: (event_id, event_name, confidence) or (None, None, 0)
    """
    if mapping is None:
        mapping = load_mapping()

    # Resolve mapped names
    bf_home = mapping.get(home_team, home_team).lower()
    bf_away = mapping.get(away_team, away_team).lower()

    best_event = None
    best_score = 0

    for ev in betfair_events:
        event_name = ev["event"]["name"]
        # Betfair event names: "Team1 v Team2"
        if " v " in event_name:
            parts = event_name.split(" v ", 1)
        elif " vs " in event_name:
            parts = event_name.split(" vs ", 1)
        else:
            continue

        if len(parts) != 2:
            continue

        ev_team1 = parts[0].strip().lower()
        ev_team2 = parts[1].strip().lower()

        # Score: how well do our mapped names match the event teams?
        h_score1 = fuzz.ratio(bf_home, ev_team1)
        h_score2 = fuzz.ratio(bf_home, ev_team2)
        a_score1 = fuzz.ratio(bf_away, ev_team1)
        a_score2 = fuzz.ratio(bf_away, ev_team2)

        # Home should match one team, away the other
        score = max(
            (h_score1 + a_score2) / 2,
            (h_score2 + a_score1) / 2,
        )

        if score > best_score:
            best_score = score
            best_event = ev

    if best_event and best_score >= 70:
        return best_event["event"]["id"], best_event["event"]["name"], best_score

    return None, None, 0
