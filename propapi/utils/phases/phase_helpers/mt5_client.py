# file: phase_helpers/mt5_client.py

import requests
import time
import logging
from django.conf import settings

logger = logging.getLogger(__name__)
BASE_URL = settings.BASE_URL
EXTERNAL_KEY = settings.EXTERNAL_KEY


def mt5_fetch_accounts(manager_index, accounts, retries=5, timeout=15):
    """Return (result_map, error_msg).
    result_map is {int(mt5_account): dict}
    On error returns (None, error_message).
    """
    if not accounts:
        return {}, None

    url = f"{BASE_URL}/api/mt5/GetUserInfoByAccounts"
    headers = {"Content-Type": "application/json", "x-api-key": EXTERNAL_KEY}
    payload = {"Manager_Index": int(manager_index), "MT5Accounts": [int(a) for a in accounts]}

    backoff = 1.0
    for attempt in range(1, retries + 1):
        try:
            resp = requests.post(url, json=payload, headers=headers, timeout=timeout)
            if resp is None:
                time.sleep(backoff)
                backoff *= 2
                continue
            if resp.status_code == 200:
                try:
                    data = resp.json()
                except ValueError:
                    return None, "MT5 returned invalid JSON"
                if not isinstance(data, list):
                    return None, "MT5 returned unexpected shape"
                out = {}
                for acc in data:
                    acc_id = (
                        acc.get("Login")
                        or acc.get("login")
                        or acc.get("MT5Account")
                        or acc.get("Account")
                        or acc.get("LoginId")
                        or acc.get("LoginNumber")
                    )
                    if acc_id is None:
                        continue
                    try:
                        out[int(acc_id)] = acc
                    except Exception:
                        continue
                return out, None
            elif resp.status_code in (429, 500, 502, 503, 504):
                logger.warning("MT5 fetch attempt %d got %d; retrying", attempt, resp.status_code)
                time.sleep(backoff)
                backoff *= 2
                continue
            else:
                return None, f"MT5 fetch failed {resp.status_code}: {resp.text[:200]}"
        except requests.RequestException as e:
            logger.exception("MT5 fetch request exception on attempt %d: %s", attempt, e)
            time.sleep(backoff)
            backoff *= 2
    return None, "MT5 fetch exhausted retries"

