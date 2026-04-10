"""
Betfair Automated Betting - Main Orchestrator
Usage:
    python run_betting.py              # Dry-run: shows what would be placed, no real bets
    python py       # Live mode: places real bets (asks confirmation)
    python run_betting.py --live --auto  # Full auto: places bets without confirmation
"""
import argparse
import csv
import sys
from collections import defaultdict
from datetime import datetime, timedelta

import openpyxl
from betfair_auth import login, api_request, load_config
from excel_reader import read_predictions, mark_done
from value_bet import find_value_bets
from team_mapper import load_mapping, save_mapping, match_event


# Betfair Exchange: Match Odds market type
MATCH_ODDS_TYPE = "MATCH_ODDS"
# Soccer event type ID
SOCCER_TYPE_ID = "1"


def get_soccer_events(headers, date_from, date_to):
    """Fetch all soccer events in the given date range."""
    params = {
        "filter": {
            "eventTypeIds": [SOCCER_TYPE_ID],
            "marketStartTime": {
                "from": date_from.strftime("%Y-%m-%dT00:00:00Z"),
                "to": date_to.strftime("%Y-%m-%dT23:59:59Z"),
            },
        },
        "maxResults": "1000",
    }
    return api_request(headers, "listEvents", params)


def get_match_odds_market(headers, event_id):
    """Get the Match Odds market for a specific event."""
    params = {
        "filter": {
            "eventIds": [str(event_id)],
            "marketTypeCodes": [MATCH_ODDS_TYPE],
        },
        "maxResults": "1",
        "marketProjection": ["RUNNER_METADATA"],
    }
    markets = api_request(headers, "listMarketCatalogue", params)
    if not markets:
        return None
    return markets[0]


def get_market_odds(headers, market_id):
    """Get current best back prices for a market."""
    params = {
        "marketIds": [market_id],
        "priceProjection": {"priceData": ["EX_BEST_OFFERS"]},
    }
    books = api_request(headers, "listMarketBook", params)
    if not books:
        return None
    return books[0]


def extract_odds(market_catalogue, market_book):
    """
    Extract Home/Draw/Away odds from market data.
    Returns dict: {"home": float, "draw": float, "away": float}
    with selection IDs: {"home_sel": int, "draw_sel": int, "away_sel": int}
    """
    # Map runner names to selection IDs from catalogue
    runners_meta = {}
    for runner in market_catalogue.get("runners", []):
        meta = runner.get("runnerName", "")
        sel_id = runner["selectionId"]
        sort_priority = runner.get("sortPriority", 0)
        runners_meta[sel_id] = {"name": meta, "sort": sort_priority}

    # Get prices from book
    odds = {}
    for runner in market_book.get("runners", []):
        sel_id = runner["selectionId"]
        back_prices = runner.get("ex", {}).get("availableToBack", [])
        best_back = back_prices[0]["price"] if back_prices else 0

        meta = runners_meta.get(sel_id, {})
        sort = meta.get("sort", 0)

        # Betfair sorts: 1=Home, 2=Away, 3=Draw for Match Odds
        if sort == 1:
            odds["home"] = best_back
            odds["home_sel"] = sel_id
        elif sort == 2:
            odds["away"] = best_back
            odds["away_sel"] = sel_id
        elif sort == 3:
            odds["draw"] = best_back
            odds["draw_sel"] = sel_id

    return odds


def place_bet(headers, market_id, selection_id, stake, odds):
    """Place a BACK bet on Betfair Exchange."""
    params = {
        "marketId": market_id,
        "instructions": [{
            "handicap": "0",
            "orderType": "LIMIT",
            "selectionId": selection_id,
            "side": "BACK",
            "limitOrder": {
                "size": str(round(stake, 2)),
                "price": str(odds),
                "persistenceType": "LAPSE",
            },
        }],
    }
    return api_request(headers, "placeOrders", params)


# Betfair valid price ticks
BETFAIR_TICKS = (
    [(1.01, 2.00, 0.01), (2.00, 3.00, 0.02), (3.00, 4.00, 0.05),
     (4.00, 6.00, 0.10), (6.00, 10.00, 0.20), (10.00, 20.00, 0.50),
     (20.00, 30.00, 1.00), (30.00, 50.00, 2.00), (50.00, 100.00, 5.00),
     (100.00, 1001.00, 10.00)]
)


def round_to_betfair_tick(price, direction="down"):
    """Round a price to the nearest valid Betfair tick."""
    if price < 1.01:
        return 1.01

    for low, high, increment in BETFAIR_TICKS:
        if low <= price < high:
            if direction == "down":
                return round(low + int((price - low) / increment) * increment, 2)
            else:
                val = low + int((price - low) / increment) * increment
                if val < price:
                    val += increment
                return round(min(val, high - increment), 2)
    return round(price, 2)


def calculate_lay_cashout(back_stake, back_odds, cashout_target, commission=0.05):
    """
    Calculate LAY order parameters for immediate cashout.

    After placing BACK(stake, odds), place LAY to guarantee cashout_target profit.

    Math (without commission):
      lay_odds  = (back_stake * back_odds) / (back_stake + cashout_target)
      lay_stake = back_stake + cashout_target

    Verification:
      If selection wins:  back_profit - lay_liability = cashout_target
      If selection loses:  lay_stake - back_stake     = cashout_target

    Returns dict with lay_odds and lay_stake, or None if not viable.
    """
    if cashout_target <= 0 or back_stake <= 0 or back_odds <= 1:
        return None

    lay_stake_raw = back_stake + cashout_target
    lay_odds_raw = (back_stake * back_odds) / (back_stake + cashout_target)

    # Must be a valid Betfair price (>= 1.01)
    if lay_odds_raw < 1.01:
        return None

    # Round to nearest valid Betfair tick (down = conservative, more likely to match)
    lay_odds = round_to_betfair_tick(lay_odds_raw, direction="down")

    # Recalculate lay_stake for the rounded odds to keep the hedge exact
    # From: back_stake*(back_odds-1) - lay_stake*(lay_odds-1) = guaranteed_profit
    # And:  lay_stake - back_stake = guaranteed_profit
    # => lay_stake = back_stake + guaranteed_profit
    # The guaranteed profit changes slightly with rounded odds:
    # profit_if_lose = lay_stake - back_stake
    # profit_if_win  = back_stake*(back_odds-1) - lay_stake*(lay_odds-1)
    # For equal profit: lay_stake = back_stake*back_odds / lay_odds
    lay_stake = round((back_stake * back_odds) / lay_odds, 2)

    # Verify: profit in both scenarios
    profit_win = back_stake * (back_odds - 1) - lay_stake * (lay_odds - 1)
    profit_lose = lay_stake - back_stake

    # Lay liability (amount at risk if selection wins)
    lay_liability = round(lay_stake * (lay_odds - 1), 2)

    return {
        "lay_odds": lay_odds,
        "lay_stake": lay_stake,
        "lay_liability": lay_liability,
        "profit_if_win": round(profit_win, 2),
        "profit_if_lose": round(profit_lose, 2),
    }


def place_lay_cashout(headers, market_id, selection_id, lay_stake, lay_odds):
    """Place a LAY LIMIT order for cashout. Persists in-play until matched or market closes."""
    params = {
        "marketId": market_id,
        "instructions": [{
            "handicap": "0",
            "orderType": "LIMIT",
            "selectionId": selection_id,
            "side": "LAY",
            "limitOrder": {
                "size": str(round(lay_stake, 2)),
                "price": str(lay_odds),
                "persistenceType": "PERSIST",
            },
        }],
    }
    return api_request(headers, "placeOrders", params)


def format_value_bet(vb, event_name=None):
    """Format a value bet for display."""
    match_str = f"{vb['home_team']} vs {vb['away_team']}"
    if event_name:
        match_str += f" (BF: {event_name})"

    lay = calculate_lay_cashout(vb["stake_eur"], vb["odds"], vb["cashout_eur"])
    lay_info = ""
    if lay:
        lay_info = (
            f"\n    LAY cashout: €{lay['lay_stake']:.2f} @ {lay['lay_odds']:.2f} "
            f"| Liability: €{lay['lay_liability']:.2f} "
            f"| Profit: €{lay['profit_if_win']:.2f}/€{lay['profit_if_lose']:.2f}"
        )

    return (
        f"  {vb['date']} | {match_str}\n"
        f"    Bet: {vb['bet']} | Odds: {vb['odds']:.2f} | "
        f"Stake: €{vb['stake_eur']:.2f} | Cashout: €{vb['cashout_eur']:.2f} | "
        f"Kelly: {vb['kelly_fraction']:.4f}"
        f"{lay_info}"
    )


def write_report(results, filename=None):
    """Write execution report to CSV."""
    if filename is None:
        filename = f"report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"

    fieldnames = [
        "date", "home_team", "away_team", "bet", "odds", "prob",
        "kelly_fraction", "stake_eur", "cashout_eur",
        "bf_event_name", "bf_market_id", "status", "bf_bet_id", "message",
    ]
    with open(filename, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in results:
            writer.writerow({k: r.get(k, "") for k in fieldnames})

    print(f"\n[REPORT] Saved to {filename}")


def write_grouped_excel(results, filename=None):
    """
    Export placed bets to Excel, grouped by match.
    Multiple bets on the same match are merged:
      Bet = "X2", Stake = sum of individual stakes.
    """
    if filename is None:
        filename = f"bets_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"

    # Group by (date, home_team, away_team)
    grouped = defaultdict(lambda: {"bets": [], "stake": 0.0})
    for r in results:
        if r.get("status") in ("DRY-RUN", "SUCCESS", "EXECUTABLE_ORDERS"):
            key = (str(r["date"]), r["home_team"], r["away_team"])
            grouped[key]["bets"].append(r["bet"])
            grouped[key]["stake"] += r["stake_eur"]

    if not grouped:
        return

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Bets"
    ws.append(["Date", "HomeTeam", "AwayTeam", "Bet", "Stake"])

    for (date, home, away), data in sorted(grouped.items()):
        bet_str = "".join(data["bets"])
        ws.append([date, home, away, bet_str, round(data["stake"], 2)])

    wb.save(filename)
    wb.close()
    print(f"[EXPORT] Grouped bets saved to {filename}")


def main():
    parser = argparse.ArgumentParser(description="Betfair Automated Value Betting")
    parser.add_argument("--live", action="store_true", help="Enable live betting (real money)")
    parser.add_argument("--auto", action="store_true", help="Skip confirmation prompts (use with --live)")
    parser.add_argument("--excel", default="predictions_1x2_format_for_betting.xlsx", help="Excel file path")
    args = parser.parse_args()

    mode = "DRY-RUN"
    if args.live:
        mode = "LIVE (AUTO)" if args.auto else "LIVE (CONFIRM)"

    print(f"{'='*60}")
    print(f"  BETFAIR AUTOMATED VALUE BETTING")
    print(f"  Mode: {mode}")
    print(f"  Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*60}\n")

    # 1. Read Excel
    print("[1/5] Reading predictions from Excel...")
    matches, bankroll = read_predictions(args.excel)
    total_matches = len(matches)

    # Filter out already-placed bets (Status = DONE)
    skipped = [m for m in matches if m["status"] == "DONE"]
    matches = [m for m in matches if m["status"] != "DONE"]
    print(f"  Found {total_matches} matches, Bankroll: €{bankroll:.2f}")
    if skipped:
        print(f"  Skipping {len(skipped)} already placed (DONE)")
    print(f"  Processing {len(matches)} matches\n")

    if not matches:
        print("All matches already placed. Nothing to do.")
        return

    # 2. Login to Betfair
    print("[2/5] Logging in to Betfair...")
    config = load_config()
    headers = login(config)

    # 3. Fetch events from Betfair
    print("[3/5] Fetching soccer events from Betfair Exchange...")
    all_dates = set(m["date"] for m in matches)
    date_from = min(all_dates)
    date_to = max(all_dates)
    # Extend range by 1 day for timezone safety
    events = get_soccer_events(headers, date_from, date_to + timedelta(days=1))
    print(f"  Found {len(events)} soccer events on Betfair\n")

    # 4. Match events, get odds, find value bets
    print("[4/5] Matching events and calculating value bets...")
    mapping = load_mapping()
    all_value_bets = []
    results = []
    unmatched = []

    for match in matches:
        event_id, event_name, confidence = match_event(
            match["home_team"], match["away_team"], events, mapping
        )

        if event_id is None:
            unmatched.append(f"  ? {match['home_team']} vs {match['away_team']} (no Betfair match found)")
            continue

        if confidence < 75:
            unmatched.append(
                f"  ? {match['home_team']} vs {match['away_team']} -> {event_name} (score: {confidence:.0f}, too low)"
            )
            continue

        # Get market and odds
        market_cat = get_match_odds_market(headers, event_id)
        if market_cat is None:
            unmatched.append(f"  ? {match['home_team']} vs {match['away_team']} (no Match Odds market)")
            continue

        market_id = market_cat["marketId"]
        market_book = get_market_odds(headers, market_id)
        if market_book is None:
            continue

        odds = extract_odds(market_cat, market_book)
        if not all(k in odds for k in ("home", "draw", "away")):
            unmatched.append(f"  ? {match['home_team']} vs {match['away_team']} (incomplete odds)")
            continue

        # Find value bets (recalculate with live odds - option b)
        value_bets = find_value_bets(match, odds, bankroll)

        for vb in value_bets:
            vb["bf_event_name"] = event_name
            vb["bf_market_id"] = market_id
            vb["row_num"] = match["row_num"]
            # Store selection ID for placing bets
            sel_key = vb["outcome_key"] + "_sel"
            vb["bf_selection_id"] = odds.get(sel_key)
            all_value_bets.append(vb)

    # Show unmatched
    if unmatched:
        print(f"\n  Unmatched events ({len(unmatched)}):")
        for u in unmatched:
            print(u)

    # 5. Display and optionally place bets
    print(f"\n{'='*60}")
    print(f"  VALUE BETS FOUND: {len(all_value_bets)}")
    total_stake = sum(vb["stake_eur"] for vb in all_value_bets)
    print(f"  TOTAL STAKE: €{total_stake:.2f}")
    print(f"{'='*60}\n")

    if not all_value_bets:
        print("No value bets found. Nothing to do.")
        return

    for i, vb in enumerate(all_value_bets, 1):
        print(f"[{i}] {format_value_bet(vb, vb.get('bf_event_name'))}")

    # Place bets
    placed_rows = set()

    if args.live:
        print(f"\n{'='*60}")
        print(f"  PLACING BETS ({mode})")
        print(f"{'='*60}\n")

        for i, vb in enumerate(all_value_bets, 1):
            match_str = f"{vb['home_team']} vs {vb['away_team']}"
            bet_desc = f"Bet {vb['bet']} @ {vb['odds']:.2f}, €{vb['stake_eur']:.2f}"

            if not args.auto:
                answer = input(f"  [{i}] {match_str} - {bet_desc}. Place? (y/n/q): ").strip().lower()
                if answer == "q":
                    print("  Aborted by user.")
                    break
                if answer != "y":
                    results.append({**vb, "status": "SKIPPED", "message": "User declined"})
                    continue

            try:
                resp = place_bet(
                    headers,
                    vb["bf_market_id"],
                    vb["bf_selection_id"],
                    vb["stake_eur"],
                    vb["odds"],
                )
                status = resp.get("status", "UNKNOWN")
                instructions = resp.get("instructionReports", [{}])
                bet_id = instructions[0].get("betId", "") if instructions else ""
                msg = instructions[0].get("errorCode", "OK") if instructions else ""

                results.append({**vb, "status": status, "bf_bet_id": bet_id, "message": msg})
                print(f"  [{i}] {match_str} -> {status} (betId: {bet_id})")

                if status in ("SUCCESS", "EXECUTABLE_ORDERS"):
                    placed_rows.add(vb["row_num"])

                    # Immediate LAY cashout
                    lay = calculate_lay_cashout(vb["stake_eur"], vb["odds"], vb["cashout_eur"])
                    if lay:
                        try:
                            lay_resp = place_lay_cashout(
                                headers,
                                vb["bf_market_id"],
                                vb["bf_selection_id"],
                                lay["lay_stake"],
                                lay["lay_odds"],
                            )
                            lay_status = lay_resp.get("status", "UNKNOWN")
                            lay_instr = lay_resp.get("instructionReports", [{}])
                            lay_bid = lay_instr[0].get("betId", "") if lay_instr else ""
                            print(f"       LAY cashout -> {lay_status} "
                                  f"(€{lay['lay_stake']:.2f} @ {lay['lay_odds']:.2f}, betId: {lay_bid})")
                        except Exception as e:
                            print(f"       LAY cashout -> ERROR: {e}")

            except Exception as e:
                results.append({**vb, "status": "ERROR", "message": str(e)})
                print(f"  [{i}] {match_str} -> ERROR: {e}")
    else:
        # Dry-run: add all to results
        for vb in all_value_bets:
            results.append({**vb, "status": "DRY-RUN", "message": ""})
        print("\n  [DRY-RUN] No bets placed. Use --live to place real bets.")

    # Mark placed rows as DONE in the source Excel
    if placed_rows:
        mark_done(args.excel, placed_rows)
        print(f"\n[STATUS] Marked {len(placed_rows)} rows as DONE in {args.excel}")

    # Save reports
    write_report(results)
    write_grouped_excel(results)
    save_mapping(mapping)


if __name__ == "__main__":
    main()
