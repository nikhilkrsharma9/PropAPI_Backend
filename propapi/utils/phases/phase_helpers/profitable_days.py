from ....models import TradingDays
import logging

logger = logging.getLogger(__name__)


def check_profitable_days(challenge, trading_count, profitable_count):
    reqT = int(getattr(challenge, "tradingDays", 0) or 0)
    reqP = int(getattr(challenge, "profitableDays", 0) or 0)

    remaining_days = max(reqT - trading_count, 0)
    needed_profitable = max(reqP - profitable_count, 0)

    impossible = reqP > 0 and reqT > 0 and remaining_days < needed_profitable

    eligible = True
    reason = ""
    if reqP > 0:
        if profitable_count >= reqP:
            eligible = True
        else:
            eligible = False
            reason = f"Only {profitable_count}/{reqP} profitable days"
    return impossible, eligible, reason