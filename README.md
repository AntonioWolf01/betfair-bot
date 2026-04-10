# ⚽ Betfair Value Betting Bot

Automated value betting bot for the **Betfair Exchange**. It reads match predictions (probabilities) from an Excel spreadsheet, fetches live odds from the Betfair API, identifies value bets using the **Kelly Criterion**, and optionally places them — including automatic **lay cashout** orders.

Built for European soccer leagues (Premier League, Serie A, La Liga, Ligue 1, Bundesliga).

---

## Features

- **Value Bet Detection** — Compares your predicted probabilities against live Betfair Exchange odds to find positive expected value.
- **Kelly Criterion Staking** — Calculates optimal stake size based on edge and bankroll.
- **Automatic Lay Cashout** — After placing a back bet, immediately submits a lay order to lock in profit regardless of outcome.
- **Fuzzy Team Matching** — Maps team names from your spreadsheet to Betfair event names using fuzzy string matching, with a persistent mapping file.
- **Dry-Run Mode** — Preview all bets without risking real money. Switch to live mode when ready.
- **Bet Tracking** — Marks processed rows in the Excel file as `DONE` and exports CSV/Excel reports of all activity.
- **Certificate-Based Auth** — Authenticates via Betfair's non-interactive SSL certificate login.

## How It Works

```
Excel (predictions + probabilities)
        │
        ▼
  Read & filter ──► Betfair API (fetch live odds)
        │                    │
        ▼                    ▼
  Kelly Criterion ◄── Compare prob vs odds
        │
        ▼
  Value bets found?
    Yes ──► Place BACK bet ──► Place LAY cashout
    No  ──► Skip
        │
        ▼
  Update Excel (DONE) + CSV/Excel reports
```

## Project Structure

```
├── run_betting.py          # Main orchestrator — run this
├── betfair_auth.py         # Betfair API authentication (cert login + JSON-RPC)
├── excel_reader.py         # Reads predictions from Excel, marks rows as DONE
├── value_bet.py            # Kelly criterion, stake rounding, cashout calculation
├── team_mapper.py          # Fuzzy matching between Excel and Betfair team names
├── team_mapping.json       # Persistent team name mapping (Excel → Betfair)
├── config.env.example      # Template for API credentials
├── requirements.txt        # Python dependencies
├── tests/                  # Utility scripts for testing and building mappings
│   ├── test_connection.py      # Verify Betfair login works
│   ├── test_events.py          # Fetch upcoming events from the API
│   ├── test_mapping.py         # Test team matching against live events
│   ├── check_api_names.py      # Validate team_mapping.json against the API
│   ├── build_team_mapping.py   # Auto-build the mapping file from API data
│   └── debug_key.py            # Debug helper for API key issues
└── certs/                  # Your Betfair SSL certificate + key (not included)
```

## Prerequisites

- **Python 3.9+**
- A **Betfair account** with API access enabled
- A **Betfair Application Key** ([how to get one]([https://docs.developer.betfair.com/display/1smk3cen4v3lu3yomq5qye0ni/Application+Keys](https://developer.betfair.com/)))
- **SSL certificates** for non-interactive login ([guide](https://docs.developer.betfair.com/display/1smk3cen4v3lu3yomq5qye0ni/Non-Interactive+%28bot%29+login))

## Installation

```bash
# Clone the repository
git clone https://github.com/AntonioWolf01/betfair-value-betting.git
cd betfair-value-betting

# Create and activate a virtual environment
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS/Linux
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

## Configuration

1. **Copy the config template:**
   ```bash
   cp config.env.example config.env
   ```

2. **Edit `config.env`** with your Betfair credentials:
   ```env
   BETFAIR_USERNAME=your_betfair_username
   BETFAIR_PASSWORD=your_betfair_password
   BETFAIR_APP_KEY=your_betfair_app_key
   BETFAIR_CERT_PATH=certs/client-2048.crt
   BETFAIR_KEY_PATH=certs/client-2048.key
   ```

3. **Place your SSL certificate and key** in the `certs/` directory.

4. **Verify your connection:**
   ```bash
   python tests/test_connection.py
   ```

## How to Setup the Input File

The bot reads predictions from an Excel file (`.xlsx`). By default it looks for `predictions_1x2_format_for_betting.xlsx`, but you can specify a custom path with `--excel`.

### Required Spreadsheet Layout

The file must contain a sheet named **`Sheet1`** with the following structure:

| Column | Content | Format |
|--------|---------|--------|
| **A** | Match date | Date (e.g. `2026-04-05`) |
| **B** | Home team name | Text |
| **C** | Away team name | Text |
| **G** | Predicted probability — Home win | Decimal between 0 and 1 (e.g. `0.55`) |
| **H** | Predicted probability — Draw | Decimal between 0 and 1 (e.g. `0.25`) |
| **I** | Predicted probability — Away win | Decimal between 0 and 1 (e.g. `0.20`) |
| **N** | Status (leave blank or `DONE`) | Text — bot writes `DONE` after placing |
| **O3** | Bankroll | A single number in cell `O3` — your total bankroll in EUR |

- **Columns D–F and J–M** are unused by the bot (you can use them for your own notes or model data).
- **Row 1** is treated as a header row and is skipped.
- **Probabilities** in columns G, H, I should sum to approximately 1.0 for each match.
- **Team names** should use full, consistent names (e.g. `Bayern Munich`, `Paris Saint Germain`). The fuzzy matcher handles minor variations, but consistent naming helps accuracy. Check `team_mapping.json` for known aliases.

### Example

| A | B | C | ... | G | H | I | ... | N |
|---|---|---|-----|---|---|---|-----|---|
| Date | Home | Away | | P(Home) | P(Draw) | P(Away) | | Status |
| 2026-04-05 | Inter | Roma | | 0.656 | 0.210 | 0.134 | | |
| 2026-04-05 | Angers | Lyon | | 0.207 | 0.220 | 0.572 | | |

And cell **O3** contains a number like `500` (your bankroll in EUR).

## Usage

```bash
# Dry-run (default) — see what would be placed, no real money
python run_betting.py

# Dry-run with custom Excel file
python run_betting.py --excel my_predictions.xlsx

# Live mode — places real bets (asks for confirmation on each)
python run_betting.py --live

# Full auto — places bets without confirmation prompts
python run_betting.py --live --auto
```

### Output

Each run generates:
- **`report_YYYYMMDD_HHMMSS.csv`** — Detailed log of every bet evaluated (status, odds, stakes, Betfair IDs).
- **`bets_YYYYMMDD_HHMMSS.xlsx`** — Grouped summary of placed bets per match.

## How Value Detection Works

For each match and each outcome (Home / Draw / Away):

1. **Kelly fraction** = `(p × odds − 1) / (odds − 1)` where `p` is your predicted probability.
2. If the Kelly fraction is positive → you have an edge → the bot calculates a stake.
3. **Stake** is rounded to the nearest €0.50 increment using a custom rounding rule.
4. A **cashout target** is calculated to determine the lay order parameters.
5. In live mode, a **BACK** order is placed, immediately followed by a **LAY** order at a lower price to hedge profit.

## Disclaimer

This software is provided for **educational and personal use only**. Betting involves financial risk. Use at your own discretion and responsibility. The authors are not liable for any financial loss.

## License

MIT
