from decimal import Decimal
from django.utils import timezone
from django.db import transaction
import logging

from .mt5_client import mt5_fetch_accounts
from .trading_days import upsert_trading_day, compute_trading_counts
from .profitable_days import check_profitable_days
from .phase_upgrader import apply_phase_upgrade_if_eligible
from .transactions import create_or_update_txn
from .loss_monitor import check_and_disable_losses
from .withdraws import sync_withdraw
from ....models import Challenge, AccountTypeLimits, TradingDays

logger = logging.getLogger(__name__)


@transaction.atomic
def phase_helper(user, challenge, manager_index, api_key):
    """
    Master orchestrator with feature toggles:
    - tradingDaysTF
    - profitableDaysTF
    - autoMT5SwitchTF
    - consistencyRequiredTF (still exists but handled independently)
    """
    # ----------------------------------------
    # Basic validation
    # ----------------------------------------
    if not user or not challenge:
        return {"error": "User and Challenge required"}, 400

    if manager_index is None or api_key is None:
        return {"error": "managerIndex and x-api-key required"}, 400

    if not challenge.mt5Account:
        return {"error": "Challenge has no MT5 account"}, 404

    if str(challenge.status).lower() == "closed":
        return {"error": "Challenge already closed"}, 403

    # ----------------------------------------
    # Fetch MT5 Snapshot
    # ----------------------------------------
    mt5_map, mt5_err = mt5_fetch_accounts(manager_index, [challenge.mt5Account])

    if mt5_err:
        return {"error": mt5_err}, 502

    if not mt5_map or int(challenge.mt5Account) not in mt5_map:
        return {"error": "MT5 data missing"}, 425

    acc = mt5_map[int(challenge.mt5Account)]
    account_size = Decimal(str(challenge.accountSize or 0))
    equity = Decimal(str(acc.get("Equity", 0)))
    unrealized = Decimal(str(acc.get("UnRealizedPL", 0)))
    profit_n_loss = equity - account_size

    percent = (
        (profit_n_loss / account_size * 100).quantize(Decimal("0.01"))
        if account_size > 0 else Decimal("0.00")
    )

    # ----------------------------------------
    # Feature toggles from Challenge model
    # ----------------------------------------
    use_trading_days = bool(getattr(challenge, "tradingDaysTF", False))
    use_profitable_days = bool(getattr(challenge, "profitableDaysTF", False))
    auto_mt5_switch = bool(getattr(challenge, "autoMT5SwitchTF", False))
    use_consistency = bool(getattr(challenge, "consistencyRequiredTF", True))

    # ----------------------------------------
    # Trading / Profitable days bookkeeping
    # ----------------------------------------
    if (use_trading_days or use_profitable_days or use_consistency) and profit_n_loss != 0:
        upsert_trading_day(user, challenge, challenge.mt5Account, profit_n_loss)

    trading_count, profitable_count = compute_trading_counts(challenge)

    # ----------------------------------------
    # Profitable Days Impossible Condition
    # ----------------------------------------
    if use_profitable_days:
        impossible, eligible_profitable, reason_profitable = check_profitable_days(
            challenge, trading_count, profitable_count
        )

        if impossible:
            challenge.status = "Closed"
            challenge.reason = "Impossible to reach required profitable days"
            challenge.updatedAt = timezone.now()
            challenge.save(update_fields=["status", "reason", "updatedAt"])

            return {
                "message": "Challenge disabled due to impossible profitable-days condition",
                "reason": challenge.reason
            }, 200
    else:
        eligible_profitable = True

    # ----------------------------------------
    # Phase Upgrade (Option C logic)
    # ----------------------------------------
    mgr_index = manager_index if auto_mt5_switch else None
    api_k = api_key if auto_mt5_switch else None

    (
        new_phase, demo_or_live, new_mt5_account, new_deposit_id, phase_msg,
        trading_after, profitable_after, left_trading,
        req_trading, req_profitable
    ) = apply_phase_upgrade_if_eligible(
        user,
        challenge,
        percent,
        trading_ok=(use_trading_days and trading_count >= getattr(challenge, "tradingDays", 0)),
        profitable_ok=(use_profitable_days and profitable_count >= getattr(challenge, "profitableDays", 0)),
        manager_index=mgr_index,
        api_key=api_k
    )
    # ----------------------------------------------------
    # FINAL ENFORCEMENT: Manual Live Rule
    # ----------------------------------------------------
    if getattr(challenge, "manualLiveChallengeTF", False):

        # If user not KYC verified → force demo everywhere
        if not getattr(user, "kycVerified", False):

            demo_or_live = "demo"  # <-- critical for sync
            challenge.demoOrLive = "demo"
            challenge.status = "awaiting_kyc"
            challenge.reason = "KYC approval required"
            challenge.updatedAt = timezone.now()
            challenge.save(update_fields=["demoOrLive", "status", "reason", "updatedAt"])


    # ----------------------------------------
    # Sync all challenge records that share same MT5
    # ----------------------------------------
    sync_count = 0
    try:
        for ch in Challenge.objects.filter(userId=user, mt5Account=challenge.mt5Account):
            needs = False

            if ch.demoOrLive != demo_or_live:
                ch.demoOrLive = demo_or_live
                needs = True

            if int(getattr(ch, "phase", 0)) < int(new_phase):
                ch.phase = new_phase
                needs = True

            if needs:
                ch.updatedAt = timezone.now()
                ch.save(update_fields=["demoOrLive", "phase", "updatedAt"])
                sync_count += 1
    except Exception:
        logger.exception("Failed syncing challenges")

    # ----------------------------------------
    # Update/Create Transaction
    # ----------------------------------------
    final_mt5 = new_mt5_account or challenge.mt5Account

    try:
        txn = create_or_update_txn(user, challenge, final_mt5, new_phase, demo_or_live)
    except Exception:
        logger.exception("Transaction update failed")
        return {"error": "Transaction update failed"}, 500

    # ----------------------------------------
    # Loss Monitoring
    # ----------------------------------------
    limits = AccountTypeLimits.objects.filter(
        accountType__iexact=(challenge.accountType or "Basic"),
        phase=new_phase
    ).first()

    over_limit = Decimal(str(limits.overAllLossLimit)) if limits and limits.overAllLossLimit else Decimal("Infinity")
    daily_limit = Decimal(str(limits.dailyLossLimit)) if limits and limits.dailyLossLimit else Decimal("Infinity")

    disabled, disable_reason = check_and_disable_losses(
        challenge, txn, manager_index,
        profit_n_loss, account_size,
        over_limit, daily_limit
    )

    if disabled:
        phase_msg = (phase_msg + " | " if phase_msg else "") + disable_reason

    # ----------------------------------------
    # Withdraw Sync
    # ----------------------------------------
    try:
        sync_withdraw(user, challenge, profit_n_loss)
    except Exception:
        logger.exception("withdraw sync failed")

    # ----------------------------------------
    # Base Response
    # ----------------------------------------
    response = {
        "message": phase_msg or ("Upgraded" if new_mt5_account else "Updated"),
        "userId": user.id,
        "challengeId": challenge.id,
        "mt5Account": challenge.mt5Account,
        "profitNLoss %": f"{percent} %",
        "phase": new_phase,
        "profitNLoss": str(profit_n_loss),
        "unrealizedLoss": str(unrealized),
        "demoOrLive": demo_or_live,
        "overAllLoss": txn.overAllLoss,
        "dailyLoss": txn.dailyLoss,
        "accountType": challenge.accountType,
        "syncChallengesUpdated": sync_count,
        "transactionId": getattr(txn, "id", None),
        "status": challenge.status,
        "reason": challenge.reason,
    }

    # ----------------------------------------
    # Conditional Outputs Based on Feature Toggles
    # ----------------------------------------

    # TRADING DAYS
    if use_trading_days:
        response.update({
            "tradingDaysEnabled": True,
            "tradingDaysCount": trading_count,
            "requiredTradingDays": getattr(challenge, "tradingDays", 0),
            "leftTradingDays": max((getattr(challenge, "tradingDays", 0) - trading_count), 0),
        })
    else:
        response["tradingDaysEnabled"] = False

    # PROFITABLE DAYS
    if use_profitable_days:
        response.update({
            "profitableDaysEnabled": True,
            "profitableDaysCount": profitable_count,
            "requiredProfitableDays": getattr(challenge, "profitableDays", 0),
            "eligibleProfitable": eligible_profitable,
        })
    else:
        response["profitableDaysEnabled"] = False

    # AUTO MT5 SWITCH
    if auto_mt5_switch:
        response["autoMT5SwitchEnabled"] = True
        if new_mt5_account:
            response["newMT5Account"] = new_mt5_account
        if new_deposit_id:
            response["newDepositId"] = new_deposit_id
    else:
        response["autoMT5SwitchEnabled"] = False

    # CONSISTENCY
    if getattr(challenge, "consistencyRequiredTF", False):
        response.update({
            "consistencyRequiredTF": True,
            "consistencyBroken": getattr(challenge, "consistencyBroken", False),
        })
    else:
        response["consistencyRequiredTF"] = False

    # ----------------------------------------
    # LIMITED TradingDays SNAPSHOT (ONLY TF-based)
    # ----------------------------------------
    if use_trading_days or use_profitable_days or getattr(challenge, "consistencyRequiredTF", False):
        latest_td = TradingDays.objects.filter(
            userId=user,
            challengeId=challenge
        ).order_by("-date").first()

        if latest_td:
            td_snapshot = {}

            if use_trading_days:
                td_snapshot.update({
                    "td_dailyLoss": latest_td.dailyLoss,
                    "td_overAllLoss": latest_td.overAllLoss,
                    "td_maxProfit": latest_td.maxProfit,
                })

            if use_profitable_days:
                td_snapshot.update({
                    "td_profitableDaysCount": latest_td.profitableDaysCount,
                })

            # ----------- INSERT B HERE -----------
            if getattr(challenge, "consistencyRequiredTF", False):
                td_snapshot.update({
                    "td_consistencyDaysCount": latest_td.consistencyDaysCount,
                })
            # -------------------------------------

            if td_snapshot:
                response["tradingDaySnapshot"] = td_snapshot

    return response, 200
