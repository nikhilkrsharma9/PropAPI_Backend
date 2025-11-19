from django.utils import timezone
from ....models import TradingDays
import logging

logger = logging.getLogger(__name__)


def upsert_trading_day(user, challenge, mt5_account, profit_n_loss):
    """Ensure today's TradingDays row exists and update snapshot and counts."""
    try:
        today = timezone.localdate()
        td, created = TradingDays.objects.get_or_create(
            userId=user,
            challengeId=challenge,
            mt5Account=str(mt5_account),
            date=today,
            defaults={
                "accountType": challenge.accountType or "",
                "accountSize": str(challenge.accountSize or ""),
                "deposit": str(challenge.deposit or ""),
                "profitNLoss": str(profit_n_loss),
                "maxProfit": "0",
                "dailyLoss": "0",
                "overAllLoss": "0",
                "tradingDaysCount": "0",
                "profitableDaysCount": "0",
                "consistencyDaysCount": "0",
                "createdAt": timezone.now(),
                "updatedAt": timezone.now(),
            },
        )

        td.profitNLoss = str(profit_n_loss)
        td.updatedAt = timezone.now()
        td.save(update_fields=["profitNLoss", "updatedAt"])

        # recompute counts
        total_trading_days = TradingDays.objects.filter(challengeId=challenge).exclude(profitNLoss__in=["0", "0.0", "", None]).count()
        total_profitable_days = TradingDays.objects.filter(challengeId=challenge, profitNLoss__gt="0").count()
        td.tradingDaysCount = str(total_trading_days)
        td.profitableDaysCount = str(total_profitable_days)

        # optionally update maxProfit percentage and losses on row
        try:
            account_size_val = float(challenge.accountSize or 0)
            if account_size_val > 0:
                profit_val = float(profit_n_loss)
                profit_pct = (profit_val / account_size_val * 100) if profit_val > 0 else 0.0
                prev_max = float(td.maxProfit or 0)
                td.maxProfit = str(round(max(prev_max, profit_pct), 2))
                # daily/overall loss snapshot
                today_loss = abs((profit_val / account_size_val * 100)) if account_size_val > 0 and profit_val < 0 else 0.0
                prev_over = float(td.overAllLoss or 0)
                td.dailyLoss = f"{today_loss:.2f}"
                td.overAllLoss = f"{max(prev_over, today_loss):.2f}"
        except Exception:
            logger.exception("td snapshot update failed")

        td.save(update_fields=["tradingDaysCount", "profitableDaysCount", "maxProfit", "dailyLoss", "overAllLoss", "updatedAt", "consistencyDaysCount"])
        return td
    except Exception:
        logger.exception("upsert_trading_day failed")
        return None


def compute_trading_counts(challenge):
    qs = TradingDays.objects.filter(challengeId=challenge)
    trading = qs.exclude(profitNLoss__in=["0", "", None]).count()
    profitable = qs.filter(profitNLoss__gt="0").count()
    return trading, profitable