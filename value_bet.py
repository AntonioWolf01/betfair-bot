import math


def kelly_stake_fraction(prob, odds):
    """Kelly Criterion: MAX(0, (prob * odds - 1) / (odds - 1))"""
    if odds <= 1:
        return 0.0
    return max(0.0, (prob * odds - 1) / (odds - 1))


def round_stake_eur(fraction, bankroll):
    """
    Replica della formula Excel:
    =INT(K*bankroll) + IF(MOD(K*bankroll, 1) <= 0.39, 0, IF(MOD(K*bankroll, 1) <= 0.74, 0.5, 1))
    """
    raw = fraction * bankroll
    integer_part = math.floor(raw)
    decimal_part = raw - integer_part

    if decimal_part <= 0.39:
        rounding = 0.0
    elif decimal_part <= 0.74:
        rounding = 0.5
    else:
        rounding = 1.0

    return integer_part + rounding


def cashout_eur(prob, stake_eur):
    """
    Replica della formula Excel:
    =((1 / (prob + 0.01)) - 1) * stake_eur
    """
    if stake_eur <= 0:
        return 0.0
    return ((1.0 / (prob + 0.01)) - 1.0) * stake_eur


def find_value_bets(match, odds, bankroll):
    """
    For a single match, test all 3 outcomes (1, X, 2) and return value bets.

    match: dict with prob_home, prob_draw, prob_away, home_team, away_team, date
    odds: dict with "home", "draw", "away" (Betfair decimal odds)
    bankroll: float

    Returns list of dicts, one per value bet found.
    """
    outcomes = [
        ("1", "home", match["prob_home"], odds.get("home", 0)),
        ("X", "draw", match["prob_draw"], odds.get("draw", 0)),
        ("2", "away", match["prob_away"], odds.get("away", 0)),
    ]

    value_bets = []
    for bet_label, outcome_key, prob, odd in outcomes:
        if odd <= 1:
            continue

        fraction = kelly_stake_fraction(prob, odd)
        stake_eur = round_stake_eur(fraction, bankroll)

        if stake_eur > 0:
            co = cashout_eur(prob, stake_eur)
            value_bets.append({
                "date": match["date"],
                "home_team": match["home_team"],
                "away_team": match["away_team"],
                "bet": bet_label,
                "outcome_key": outcome_key,
                "prob": prob,
                "odds": odd,
                "kelly_fraction": fraction,
                "stake_eur": stake_eur,
                "cashout_eur": co,
            })

    return value_bets
