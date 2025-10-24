import pytz
from django.utils import timezone
from ..models import Transactions

def reset_daily_loss():
    ist = pytz.timezone("Asia/Kolkata")
    now = timezone.now().astimezone(ist)  # full datetime with time
    txns = Transactions.objects.all()
    for txn in txns:
        txn.dailyLoss = "0.0"
        txn.dailyLossDate = now.date()  # keep date in model
        txn.save()
    print(f"✅ Reset dailyLoss for all transactions at {now.strftime('%d-%b-%Y %I:%M:%S %p %Z')}")
