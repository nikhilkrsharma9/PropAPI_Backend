from ..models import Transactions
from django.utils import timezone

def reset_daily_loss():
    today = timezone.localdate()
    txns = Transactions.objects.all()
    for txn in txns:
        txn.dailyLoss = "0.0"
        txn.dailyLossDate = today
        txn.save()
    print(f"✅ Reset dailyLoss for all transactions at {today}")
