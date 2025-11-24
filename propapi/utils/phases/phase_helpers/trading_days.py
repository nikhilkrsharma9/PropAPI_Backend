from django.utils import timezone
from ....models import TradingDays
import logging
from ....models import TradingDays
from django.db.models import FloatField
from django.db.models.functions import Cast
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

        # --- CONSISTENCY DAYS COUNT + BROKEN SWITCH (LIVE + consistencyRequiredTF only) ---
        try:
            if ((challenge.demoOrLive or "").lower() == "live"
                    and getattr(challenge, "consistencyRequiredTF", False)):

                # Read & normalize ranges
                min_r = float(getattr(challenge, "consistencyMinRange", 0) or 0)
                max_r = float(getattr(challenge, "consistencyMaxRange", 0) or 0)
                if min_r > max_r:
                    min_r, max_r = max_r, min_r

                # Count consistency days (numeric comparison) — cast profitNLoss to float
                qs = TradingDays.objects.filter(challengeId=challenge).exclude(
                    profitNLoss__in=["", None, "0", "0.0"]
                )
                # annotate with numeric pnl and filter numerically
                qs = qs.annotate(
                    pnl_float=Cast('profitNLoss', FloatField())
                ).filter(
                    pnl_float__gte=min_r,
                    pnl_float__lte=max_r,
                )
                total_consistency_days = qs.count()
                td.consistencyDaysCount = str(total_consistency_days)
                
                # Determine today's membership and whether it's a trading day
                try:
                    profit_val = float(profit_n_loss)
                    is_trading_day = profit_val != 0
                except Exception:
                    profit_val = 0
                    is_trading_day = False

                today_in_range = (min_r <= profit_val <= max_r)
                new_broken = (is_trading_day and not today_in_range)

                # Only update Challenge boolean + reason when it actually changes
                if challenge.consistencyBroken != new_broken:
                    challenge.consistencyBroken = new_broken
                    challenge.reason = (
                        f"Consistency broken today: profit {profit_val} outside range [{min_r}, {max_r}]"
                        if new_broken else
                        "Consistency maintained today"
                    )
                    challenge.updatedAt = timezone.now()
                    challenge.save(update_fields=["consistencyBroken", "reason", "updatedAt"])
            else:
                # keep existing behavior for non-live / disabled
                td.consistencyDaysCount = td.consistencyDaysCount or "0"
        except Exception:
            logger.exception("Consistency logic failed")
        # --- end consistency block ---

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