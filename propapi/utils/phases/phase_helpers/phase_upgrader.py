from decimal import Decimal
from django.utils import timezone
from rest_framework.test import APIRequestFactory
from ....models import AccountTypeLimits, Deposit
from ....utils.deposits.deposit_views import AddDeposit
import logging

logger = logging.getLogger(__name__)


def apply_phase_upgrade_if_eligible(
    user,
    challenge,
    percent,
    trading_ok=False,
    profitable_ok=False,
    manager_index=None,
    api_key=None
):
    """
    Option B behavior: update phase when eligible, but only create a new MT5/deposit
    (call internal AddDeposit) if challenge.autoMT5SwitchTF is True and manager_index/api_key provided.

    Returns:
    (new_phase, demo_or_live, new_mt5_account, new_deposit_id, message, trading_count, profitable_count, left_trading, req_trading, req_profitable)
    """
    current = int(challenge.phase or 1)
    acct = (challenge.accountType or "Basic").strip().capitalize()

    cur = AccountTypeLimits.objects.filter(
        accountType__iexact=acct,
        phase=current
    ).first()

    nxt = AccountTypeLimits.objects.filter(
        accountType__iexact=acct,
        phase=current + 1
    ).first()

    def safe(v):
        return Decimal("Infinity") if v is None else Decimal(str(v))

    max_profit = safe(cur.maxProfit) if cur else Decimal("Infinity")
    demo_or_live = (cur.demoOrLive or "demo").lower() if cur else "demo"

    # Requirement values stored in Challenge
    req_trading = int(getattr(challenge, "tradingDays", 0) or 0)
    req_profitable = int(getattr(challenge, "profitableDays", 0) or 0)

    # compute trading/profitable counts (safe)
    try:
        from .trading_days import compute_trading_counts
        trading_count, profitable_count = compute_trading_counts(challenge)
    except Exception:
        logger.exception("compute_trading_counts failed for challenge %s", getattr(challenge, "id", None))
        trading_count, profitable_count = 0, 0

    left_trading = max(req_trading - trading_count, 0)

    new_phase = current
    message_parts = []

    # ----------------------------------------------------
    # PHASE UPGRADE TRIGGERS (priority: maxProfit → profitableDays → tradingDays)
    # ----------------------------------------------------
    if max_profit != Decimal("Infinity") and percent >= max_profit and nxt:
        new_phase = current + 1
        message_parts.append(f"Reached maxProfit {max_profit}%")
    elif req_profitable > 0 and profitable_count >= req_profitable and nxt:
        new_phase = current + 1
        message_parts.append(f"Completed profitableDays {req_profitable}")
    elif trading_ok and req_trading > 0 and trading_count >= req_trading and nxt:
        new_phase = current + 1
        message_parts.append(f"Completed tradingDays {req_trading}")

    # No upgrade -> return early
    if new_phase == current:
        return (
            new_phase, demo_or_live, None, None,
            " | ".join(message_parts),
            trading_count, profitable_count, left_trading,
            req_trading, req_profitable
        )

    # ----------------------------------------------------
    # APPLY PHASE UPGRADE TO CHALLENGE
    # ----------------------------------------------------
    demo_or_live = (nxt.demoOrLive or demo_or_live).lower() if nxt else demo_or_live
    challenge.phase = new_phase
    challenge.demoOrLive = demo_or_live
    challenge.updatedAt = timezone.now()
    challenge.save(update_fields=["phase", "demoOrLive", "updatedAt"])
    message_parts.append(f"Phase set to {new_phase}")

    # ----------------------------------------------------
    # ONLY CREATE NEW MT5 ACCOUNT WHEN autoMT5SwitchTF IS TRUE
    # ----------------------------------------------------
    new_mt5 = None
    new_dep = None

    auto_switch_enabled = bool(getattr(challenge, "autoMT5SwitchTF", False))
    if not auto_switch_enabled:
        # We explicitly skip AddDeposit here (Option B)
        message_parts.append("autoMT5SwitchTF disabled — skipping AddDeposit (no new MT5 created)")
        return (
            new_phase, demo_or_live, new_mt5, new_dep,
            " | ".join(message_parts),
            trading_count, profitable_count, left_trading,
            req_trading, req_profitable
        )

    # If we reach here, auto-switch is enabled. Ensure manager_index and api_key exist.
    latest = Deposit.objects.filter(challengeId=challenge).order_by("-createdAt").first()
    if not latest:
        message_parts.append("No latest deposit to replicate — skipping AddDeposit")
        return (
            new_phase, demo_or_live, new_mt5, new_dep,
            " | ".join(message_parts),
            trading_count, profitable_count, left_trading,
            req_trading, req_profitable
        )

    if not manager_index or not api_key:
        message_parts.append("manager_index or api_key missing — cannot call AddDeposit")
        return (
            new_phase, demo_or_live, new_mt5, new_dep,
            " | ".join(message_parts),
            trading_count, profitable_count, left_trading,
            req_trading, req_profitable
        )

    # Build payload replicating latest deposit
    payload = {
        "managerIndex": manager_index,
        "userId": user.id,
        "challengeId": challenge.id,
        "deposit": latest.deposit,
        "balance": latest.accountSize,
        "status": "pending",
        "leverage": latest.leverage,
        "groupName": latest.groupName,
        "accountType": latest.accountType,
        "couponCode": latest.couponCode or "",
        "transactionId": "",
        "method": latest.method or "",
        "depositSS": latest.depositSS or "",
    }

    # Use the working factory method you used in the old code (req.headers style)
    try:
        factory = APIRequestFactory()
        req = factory.post("/prop/AddDeposit/", payload, format="json")
        # <-- Using the exact header method that worked in your old implementation:
        req.headers = {"x-api-key": api_key}

        logger.info("apply_phase_upgrade: calling internal AddDeposit for challenge=%s payload=%s", challenge.id, payload)
        resp = AddDeposit.as_view()(req)
        status = getattr(resp, "status_code", None)
        data = getattr(resp, "data", {}) or {}

        logger.info("apply_phase_upgrade: AddDeposit returned status=%s data=%s", status, data)

        if status == 201:
            # Robust extraction of mt5Account
            candidate = None
            candidate = data.get("data", {}).get("mt5Account") or data.get("mt5Account") or data.get("data")
            if isinstance(candidate, dict):
                candidate = candidate.get("mt5Account") or candidate.get("MT5Account") or None
            if candidate:
                new_mt5 = str(candidate)
                new_dep = data.get("data", {}).get("depositId") or data.get("depositId")
                # Link returned mt5Account only if it differs from current
                if str(new_mt5) != str(challenge.mt5Account):
                    try:
                        # Update challenge with new mt5Account and optionally passwords/accountSize/deposit if provided
                        adduser_data = data.get("adduser_response", {}).get("data", {}) or {}
                        if adduser_data:
                            challenge.masterPassword = adduser_data.get("Master_Pwd") or adduser_data.get("masterPassword") or challenge.masterPassword
                            challenge.investorPassword = adduser_data.get("Investor_Pwd") or adduser_data.get("investorPassword") or challenge.investorPassword

                        # Try to pick returned accountSize/deposit if present
                        acct_size = data.get("data", {}).get("accountSize") or data.get("accountSize")
                        if acct_size is not None:
                            challenge.accountSize = acct_size
                        dep_val = data.get("data", {}).get("deposit") or data.get("deposit")
                        if dep_val is not None:
                            challenge.deposit = dep_val

                        challenge.mt5Account = new_mt5
                        challenge.status = "Active"
                        challenge.reason = "Approved - Phase upgrade account"
                        challenge.updatedAt = timezone.now()
                        challenge.save(update_fields=["mt5Account", "masterPassword", "investorPassword", "accountSize", "deposit", "status", "reason", "updatedAt"])
                        message_parts.append("New MT5 account created and linked to challenge")
                    except Exception:
                        logger.exception("Failed linking new MT5 to challenge after AddDeposit success for challenge=%s", challenge.id)
                        message_parts.append("New MT5 returned but linking failed")
                else:
                    message_parts.append("AddDeposit returned same MT5 as current (no relink)")
            else:
                message_parts.append("AddDeposit succeeded but mt5Account not found in response")
        else:
            message_parts.append(f"AddDeposit failed with status {status}")
    except Exception:
        logger.exception("apply_phase_upgrade: internal AddDeposit invocation failed")
        message_parts.append("AddDeposit invocation exception")
    # ----------------------------------------------------
    # MANUAL LIVE / KYC ENFORCEMENT (AFTER EVERYTHING)
    # ----------------------------------------------------
    try:
        requested_demo_or_live = (nxt.demoOrLive or demo_or_live).lower() if nxt else demo_or_live

        # Next phase originally intended to be LIVE
        if requested_demo_or_live == "live":

            # This challenge must follow manual-live rules
            if getattr(challenge, "manualLiveChallengeTF", False):

                # User NOT KYC verified → force DEMO
                if not getattr(user, "kycVerified", False):

                    challenge.demoOrLive = "demo"
                    challenge.status = "awaiting_kyc"
                    challenge.reason = "KYC approval required"
                    challenge.updatedAt = timezone.now()
                    challenge.save(update_fields=["demoOrLive", "status", "reason", "updatedAt"])

                    # VERY IMPORTANT → return value for orchestrator
                    demo_or_live = "demo"

                    message_parts.append("Manual Live Enabled → KYC missing → Forced DEMO")
    except Exception:
        logger.exception("Manual live/KYC enforcement failed")

    return (
        new_phase, demo_or_live, new_mt5, new_dep,
        " | ".join(message_parts),
        trading_count, profitable_count, left_trading,
        req_trading, req_profitable
    )
