from ....models import Withdraw
from django.utils import timezone
from decimal import Decimal
import logging
logger = logging.getLogger(__name__)


def sync_withdraw(user, challenge, profit_n_loss):
    try:
        if (getattr(challenge, "demoOrLive", "") or "").lower() != "live":
            return
        total_profit = profit_n_loss if profit_n_loss > 0 else Decimal("0.00")
        w = Withdraw.objects.filter(user=user, challengeId=challenge).order_by("-createdAt").first()
        if w:
            w.totalProfit = total_profit
            w.leftProfit = max(total_profit - w.amount, Decimal("0.00"))
            w.updatedAt = timezone.now()
            w.save(update_fields=["totalProfit", "leftProfit", "updatedAt"])
        else:
            Withdraw.objects.create(
                user=user,
                challengeId=challenge,
                amount=Decimal("0.00"),
                totalProfit=total_profit,
                leftProfit=total_profit,
                status="pending",
                createdAt=timezone.now(),
            )
    except Exception:
        logger.exception("sync_withdraw failed")