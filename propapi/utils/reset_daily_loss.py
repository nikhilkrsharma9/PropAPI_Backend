from decimal import Decimal
from django.utils import timezone
from ..models import Transactions

def reset_daily_loss():
    now = timezone.localtime()  # uses server local time, automatic universal

    Transactions.objects.update(
        dailyLoss=Decimal("0.0"),
        dailyLossDate=now.date()
    )

    print(f"Reset dailyLoss for all transactions at {now}")
    return now
