import os
import requests
from dotenv import load_dotenv

# Betfair Italy uses .it endpoints for cert login
CERT_LOGIN_URL = "https://identitysso-cert.betfair.it/api/certlogin"
EXCHANGE_URL = "https://api.betfair.com/exchange/betting/rest/v1.0/"

def load_config():
    load_dotenv("config.env")
    return {
        "username": os.getenv("BETFAIR_USERNAME"),
        "password": os.getenv("BETFAIR_PASSWORD"),
        "app_key": os.getenv("BETFAIR_APP_KEY"),
        "cert_path": os.getenv("BETFAIR_CERT_PATH", "certs/client-2048.crt"),
        "key_path": os.getenv("BETFAIR_KEY_PATH", "certs/client-2048.key"),
    }


def login(config=None):
    if config is None:
        config = load_config()

    resp = requests.post(
        CERT_LOGIN_URL,
        data={"username": config["username"], "password": config["password"]},
        cert=(config["cert_path"], config["key_path"]),
        headers={"X-Application": config["app_key"]},
    )
    resp.raise_for_status()
    data = resp.json()

    if data.get("loginStatus") != "SUCCESS":
        raise RuntimeError(f"Betfair login failed: {data.get('loginStatus')}")

    session_token = data["sessionToken"]
    print(f"[AUTH] Login successful. Session token acquired.")

    return {
        "X-Application": config["app_key"],
        "X-Authentication": session_token,
        "Content-Type": "application/json",
    }


def api_request(headers, operation, params):
    """Call Betfair JSON-RPC API endpoint."""
    url = "https://api.betfair.com/exchange/betting/json-rpc/v1"
    payload = {
        "jsonrpc": "2.0",
        "method": f"SportsAPING/v1.0/{operation}",
        "params": params,
        "id": 1,
    }
    # Try global endpoint first, then Italian endpoint
    resp = requests.post(url, json=payload, headers=headers)
    resp.raise_for_status()
    result = resp.json()
    if "error" in result:
        err = result["error"]
        err_data = err.get("data", {}).get("APINGException", {})
        if err_data.get("errorCode") == "INVALID_APP_KEY":
            # Retry with Italian exchange endpoint
            url_it = "https://api.betfair.it/exchange/betting/json-rpc/v1"
            resp = requests.post(url_it, json=payload, headers=headers)
            resp.raise_for_status()
            result = resp.json()
            if "error" in result:
                raise RuntimeError(f"Betfair API error: {result['error']}")
        else:
            raise RuntimeError(f"Betfair API error: {err}")
    return result.get("result", result)
