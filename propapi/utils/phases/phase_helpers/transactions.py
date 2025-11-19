from django.utils import timezone
from ....models import Transactions
import logging
logger = logging.getLogger(__name__)


def create_or_update_txn(user, challenge, mt5_account, phase, demo_or_live):
    today = timezone.localdate()
    txn, created = Transactions.objects.get_or_create(
        userId=user,
        challengeId=challenge,
        mt5Account=str(mt5_account),
        defaults={
            "phase": phase,
            "demoOrLive": demo_or_live,
            "accountType": challenge.accountType,
            "deposit": challenge.deposit,
            "accountSize": challenge.accountSize,
            "dailyLoss": "0.0",
            "overAllLoss": "0.0",
            "dailyLossDate": today,
            "createdAt": timezone.now(),
            "updatedAt": timezone.now(),
        },
    )
    if getattr(txn, "dailyLossDate", None) != today:
        txn.dailyLoss = "0.0"
        txn.dailyLossDate = today
    txn.phase = phase
    txn.demoOrLive = demo_or_live
    txn.accountType = challenge.accountType
    txn.deposit = challenge.deposit
    txn.accountSize = challenge.accountSize
    txn.updatedAt = timezone.now()
    txn.save(update_fields=["phase", "demoOrLive", "accountType", "deposit", "accountSize", "dailyLoss", "dailyLossDate", "updatedAt"])
    return txn