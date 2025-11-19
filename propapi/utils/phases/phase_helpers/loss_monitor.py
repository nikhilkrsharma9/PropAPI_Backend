from decimal import Decimal
from django.conf import settings
import requests, logging
from django.utils import timezone


logger = logging.getLogger(__name__)
BASE_URL = settings.BASE_URL
EXTERNAL_KEY = settings.EXTERNAL_KEY


def check_and_disable_losses(challenge, txn, manager_index, profit_n_loss, account_size, over_all_limit, daily_limit):
    """Compute loss percentages and disable MT5 account if limits breached.
    Returns (disabled_bool, reason_str).
    """
    try:
        account_decimal = Decimal(str(account_size))
    except Exception:
        return False, "Invalid account size"
    if account_decimal <= 0:
        return False, "Invalid account size"

    if profit_n_loss < 0:
        loss_pct = (abs(profit_n_loss) / account_decimal * 100).quantize(Decimal("0.01"))
    else:
        loss_pct = Decimal("0.00")

    txn.dailyLoss = str(loss_pct)
    txn.overAllLoss = str(loss_pct)
    txn.save(update_fields=["dailyLoss", "overAllLoss"])

    over_hit = (over_all_limit != Decimal("Infinity") and loss_pct >= Decimal(str(over_all_limit)))
    daily_hit = (daily_limit != Decimal("Infinity") and loss_pct >= Decimal(str(daily_limit)))

    if over_hit or daily_hit:
        try:
            url = f"{BASE_URL}/api/mt5/EnableProfileAccount"
            params = {"Manager_Index": manager_index, "MT5Account": str(challenge.mt5Account), "Status": 0}
            resp = requests.get(url, params=params, headers={"x-api-key": EXTERNAL_KEY}, timeout=10)
            success = resp.status_code == 200
        except Exception as e:
            logger.exception("Disable request failed: %s", e)
            success = False

        reason = "MT5 account disabled due to " + ("overall" if over_hit else "") + (" & " if over_hit and daily_hit else "") + ("daily" if daily_hit else "")
        # Only persist closure if remote call succeeded
        if success:
            try:
                challenge.status = "Closed"
                challenge.reason = reason
                challenge.updatedAt = timezone.now()
                challenge.save(update_fields=["status", "reason", "updatedAt"])
                txn.status = "Closed"
                txn.save(update_fields=["status"])
            except Exception:
                logger.exception("Failed to persist closure")
        return True, reason

    return False, ""