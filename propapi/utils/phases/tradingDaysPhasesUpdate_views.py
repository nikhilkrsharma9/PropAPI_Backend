from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory
from django.utils import timezone
from django.conf import settings
from django.db import transaction
from decimal import Decimal, getcontext
from ...models import User, Deposit, Challenge, Transactions, AccountTypeLimits, TradingDays, Withdraw
from ..deposits.deposit_views import AddDeposit
import requests, time, logging

getcontext().prec = 10
BASE_URL = settings.BASE_URL
EXTERNAL_KEY = settings.EXTERNAL_KEY
API_KEY = settings.API_KEY

logger = logging.getLogger(__name__)

# ------------------------------------------------------------------------
# MT5 fetch (single-account)
# ------------------------------------------------------------------------
def fetch_mt5_and_calculate(user, challenge, managerIndex, API_KEY):
    if not challenge.mt5Account:
        return {"error": "Challenge does not have any MT5 account yet"}, None, 404

    mt5Account = challenge.mt5Account
    url = f"{BASE_URL}/api/mt5/GetUserInfoByAccounts"
    payload = {"Manager_Index": int(managerIndex), "MT5Accounts": [int(mt5Account)]}
    headers = {"Content-Type": "application/json", "x-api-key": EXTERNAL_KEY}

    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=15)
        resp.raise_for_status()
        external_data = resp.json()
    except requests.exceptions.RequestException as e:
        logger.exception("MT5 fetch failed: %s", e)
        return {"error": f"External API failed: {str(e)}"}, None, 500

    if not isinstance(external_data, list) or not external_data:
        return {"error": "Invalid or empty response from MT5 server"}, None, 400

    acc_info = external_data[0]
    account_size = Decimal(str(challenge.accountSize or 0))
    equity = Decimal(str(acc_info.get("Equity", 0)))
    unrealized = Decimal(str(acc_info.get("UnRealizedPL", 0)))
    profitNLoss = equity - account_size
    percent = (profitNLoss / account_size * 100).quantize(Decimal("0.01")) if account_size > 0 else Decimal("0.00")

    accountType = (challenge.accountType or "Basic").strip().capitalize()
    currentPhase = int(challenge.phase or 1)

    limits_obj = AccountTypeLimits.objects.filter(accountType__iexact=accountType, phase=currentPhase).first()

    def _safe_limit(val):
        return Decimal("Infinity") if val is None else Decimal(str(val))

    if limits_obj:
        maxProfit = _safe_limit(limits_obj.maxProfit)
        overAllLossLimit = _safe_limit(limits_obj.overAllLossLimit)
        dailyLossLimit = _safe_limit(limits_obj.dailyLossLimit)
    else:
        maxProfit, overAllLossLimit, dailyLossLimit = Decimal("Infinity"), Decimal("5"), Decimal("8")

    return {
        "mt5Account": mt5Account,
        "accountType": accountType,
        "account_size": account_size,
        "profitNLoss": profitNLoss,
        "percent": percent,
        "unrealized": unrealized,
        "maxProfit": maxProfit,
        "overAllLossLimit": overAllLossLimit,
        "dailyLossLimit": dailyLossLimit,
        "currentPhase": currentPhase,
    }, None, 200


# ------------------------------------------------------------------------
# TradingDays update per challenge (ensure today's row is present & updated)
# ------------------------------------------------------------------------
def update_trading_day_for_challenge(user, challenge, mt5Account, profitNLoss):
    """
    Updates or creates today's TradingDays row.
    Also handles:
    - tradingDaysCount
    - profitableDaysCount
    - consistencyDaysCount (percentage-based)
    """
    try:
        today = timezone.localdate()
        td, created = TradingDays.objects.get_or_create(
            userId=user,
            challengeId=challenge,
            mt5Account=str(mt5Account),
            date=today,
            defaults={
                "accountType": challenge.accountType or "",
                "accountSize": str(challenge.accountSize or ""),
                "deposit": str(challenge.deposit or ""),
                "profitNLoss": str(profitNLoss),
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

        # Update today's P/L snapshot
        td.profitNLoss = str(profitNLoss)
        td.updatedAt = timezone.now()
        td.save(update_fields=["profitNLoss", "updatedAt"])

        # Recalculate trading + profitable days
        total_trading_days = TradingDays.objects.filter(
            challengeId=challenge
        ).exclude(profitNLoss__in=["0", "0.0", "", None]).count()

        total_profitable_days = TradingDays.objects.filter(
            challengeId=challenge,
            profitNLoss__gt="0"
        ).count()

        td.tradingDaysCount = str(total_trading_days)
        td.profitableDaysCount = str(total_profitable_days)
        td.save(update_fields=["tradingDaysCount", "profitableDaysCount"])

        # =========================================================
        # ⭐ CONSISTENCY LOGIC — LIVE ONLY ⭐
        # =========================================================
        if challenge.demoOrLive.lower() == "live" and challenge.consistencyRequiredTF:

            account_size_val = float(challenge.accountSize or 0)
            profit_val = float(profitNLoss)

            # avoid divide by zero
            if account_size_val > 0:
                # Convert P/L to percentage
                profit_pct = (profit_val / account_size_val * 100) if profit_val > 0 else 0

                min_range = float(getattr(challenge, "consistencyMinRange", 0))
                max_range = float(getattr(challenge, "consistencyMaxRange", 0))

                is_consistent = True

                # Must be positive
                if profit_val <= 0:
                    is_consistent = False

                # Minimum % rule
                if min_range > 0 and profit_pct < min_range:
                    is_consistent = False

                # Maximum % rule
                if max_range > 0 and profit_pct > max_range:
                    is_consistent = False

                # Get previous day record
                last_day = TradingDays.objects.filter(
                    userId=user,
                    challengeId=challenge,
                    mt5Account=str(mt5Account)
                ).exclude(id=td.id).order_by("-date").first()

                previous_count = 0
                if last_day and last_day.consistencyDaysCount:
                    previous_count = int(last_day.consistencyDaysCount)

                # Decide new count
                if is_consistent:
                    new_count = previous_count + 1
                else:
                    new_count = previous_count

                    # If consistency is required and today is inconsistent → permanently break
                    if challenge.consistencyRequiredTF:
                        challenge.consistencyBroken = True
                        challenge.save(update_fields=["consistencyBroken"])

                td.consistencyDaysCount = str(new_count)
                td.save(update_fields=["consistencyDaysCount"])

        # =========================================================

        return td

    except Exception as e:
        logger.exception("update_trading_day_for_challenge error: %s", e)
        return None


# ------------------------------------------------------------------------
# Phase upgrade for a challenge (tradingDays or maxProfit)
# ------------------------------------------------------------------------
@transaction.atomic
def update_phase_logic(user, challenge, data, managerIndex, API_KEY):
    mt5Account = data["mt5Account"]
    accountType = data["accountType"]
    currentPhase = int(data["currentPhase"])
    percent = Decimal(str(data["percent"]))
    newPhase, phaseMessage = currentPhase, "No phase upgrade"
    new_mt5_account, new_deposit_id = None, None

    current_limit = AccountTypeLimits.objects.filter(accountType__iexact=accountType, phase=currentPhase).first()
    next_limit = AccountTypeLimits.objects.filter(accountType__iexact=accountType, phase=currentPhase + 1).first()

    maxProfit = Decimal(str(current_limit.maxProfit or "Infinity")) if current_limit else Decimal("Infinity")
    demoOrLive = (current_limit.demoOrLive or "demo").lower() if current_limit else "demo"
    requiredTradingDays = int(challenge.tradingDays or 0)

    # Update TradingDays row for today (if profitNLoss != 0 we still write; requirement said it compares tradingDaysCount)
    td = update_trading_day_for_challenge(user, challenge, mt5Account, data["profitNLoss"])

    # Use the recomputed counts (safe fallback if td is None)
    if td:
        try:
            tradingDaysCount = int(td.tradingDaysCount or 0)
        except Exception:
            tradingDaysCount = TradingDays.objects.filter(challengeId=challenge).exclude(profitNLoss__in=["0", "", None]).count()
        try:
            profitableDaysCount = int(td.profitableDaysCount or 0)
        except Exception:
            profitableDaysCount = TradingDays.objects.filter(challengeId=challenge, profitNLoss__gt="0").count()
    else:
        tradingDaysCount = TradingDays.objects.filter(challengeId=challenge).exclude(profitNLoss__in=["0", "", None]).count()
        profitableDaysCount = TradingDays.objects.filter(challengeId=challenge, profitNLoss__gt="0").count()

    leftTradingDays = max(requiredTradingDays - tradingDaysCount, 0)

    # Phase upgrade conditions:
    #  - reach maxProfit % (if finite) OR
    #  - complete requiredTradingDays (profitable days)
    if maxProfit != Decimal("Infinity") and percent >= maxProfit and next_limit:
        newPhase = currentPhase + 1
        phaseMessage = f"Phase upgraded to {newPhase} for reaching {maxProfit}% target."
    elif requiredTradingDays > 0 and profitableDaysCount >= requiredTradingDays and next_limit:
        newPhase = currentPhase + 1
        phaseMessage = f"Phase upgraded to {newPhase} for completing {requiredTradingDays} profitable days."

    if newPhase > currentPhase:
        challenge.phase = newPhase
        # Keep demoOrLive consistent with next limits if present
        demoOrLive = (next_limit.demoOrLive or demoOrLive).lower() if next_limit else demoOrLive
        challenge.demoOrLive = demoOrLive
        challenge.updatedAt = timezone.now()
        challenge.save(update_fields=["phase", "demoOrLive", "updatedAt"])

        # replicate deposit for next phase from latest deposit for this challenge (if any)
        latest_deposit = Deposit.objects.filter(challengeId=challenge).order_by("-createdAt").first()
        if latest_deposit:
            deposit_payload = {
                "managerIndex": managerIndex,
                "userId": user.id,
                "challengeId": challenge.id,
                "deposit": latest_deposit.deposit,
                "balance": latest_deposit.accountSize,
                "status": "pending",
                "leverage": latest_deposit.leverage,
                "groupName": latest_deposit.groupName,
                "accountType": latest_deposit.accountType,
                "couponCode": latest_deposit.couponCode or "",
                "transactionId": "",
                "method": latest_deposit.method or "",
                "depositSS": latest_deposit.depositSS or "",
            }
            factory = APIRequestFactory()
            req = factory.post("/prop/AddDeposit/", deposit_payload, format="json")
            req.headers = {"x-api-key": API_KEY}
            add_resp = AddDeposit.as_view()(req)
            if getattr(add_resp, "status_code", None) == 201:
                resp_json = getattr(add_resp, "data", {}) or {}
                new_mt5_account = resp_json.get("data", {}).get("mt5Account") or resp_json.get("mt5Account") or resp_json.get("data")
                if isinstance(new_mt5_account, dict):
                    new_mt5_account = new_mt5_account.get("mt5Account")
                new_deposit_id = resp_json.get("data", {}).get("depositId") or resp_json.get("depositId")
                phaseMessage += " | New MT5 account created."
            else:
                phaseMessage += " | AddDeposit failed."

    # sync demo/live for challenges belonging to same user+mt5 (keeps them in sync)
    for ch in Challenge.objects.filter(userId=user, mt5Account=mt5Account):
        needs = False
        if ch.demoOrLive != demoOrLive:
            ch.demoOrLive = demoOrLive
            needs = True
        if int(ch.phase or 0) < newPhase:
            ch.phase = newPhase
            needs = True
        if needs:
            ch.updatedAt = timezone.now()
            ch.save(update_fields=["demoOrLive", "phase", "updatedAt"])

    return (
        newPhase,
        demoOrLive,
        new_mt5_account,
        new_deposit_id,
        phaseMessage,
        tradingDaysCount,
        leftTradingDays,
        requiredTradingDays,
    )


# ------------------------------------------------------------------------
# Loss monitor + disable (per-challenge)
# - Only treat negative P/L as losses (no abs() misuse)
# ------------------------------------------------------------------------
# ------------------------------------------------------------------------
# Loss monitor + disable (per-challenge)
# DailyLoss and OverAllLoss are calculated from same base (profitNLoss)
# DailyLoss resets each new day.
# ------------------------------------------------------------------------
def monitor_and_disable_losses_for_challenge(challenge, txn, managerIndex, API_KEY,
                                             profitNLoss, unrealized, account_size,
                                             overAllLossLimit, dailyLossLimit):
    mt5_disabled = False
    disable_reason = ""

    try:
        account_size_decimal = Decimal(str(account_size))
        if account_size_decimal <= 0:
            return False, "Invalid account size"
    except Exception:
        return False, "Invalid account size"

    # --- Calculate both from same base (profitNLoss)
    overAllLossPercent = ((-profitNLoss) / account_size_decimal * 100).quantize(Decimal("0.01")) if profitNLoss < 0 else Decimal("0.00")

    # Reset dailyLoss each new day
    today = timezone.localdate()
    if txn.dailyLossDate != today:
        txn.dailyLossDate = today
        txn.dailyLoss = "0.00"

    # DailyLoss uses same formula as overall loss but resets daily
    dailyLossPercent = overAllLossPercent

    # Update fields
    txn.overAllLoss = str(overAllLossPercent)
    txn.dailyLoss = str(dailyLossPercent)
    txn.updatedAt = timezone.now()
    txn.save(update_fields=["overAllLoss", "dailyLoss", "dailyLossDate", "updatedAt"])

    # --- Check limits
    over_limit_hit = (overAllLossLimit != Decimal("Infinity")) and (overAllLossPercent >= overAllLossLimit)
    daily_limit_hit = (dailyLossLimit != Decimal("Infinity")) and (dailyLossPercent >= dailyLossLimit)

    if over_limit_hit or daily_limit_hit:
        disable_url = f"{BASE_URL}/api/mt5/EnableProfileAccount"
        params = {"Manager_Index": managerIndex, "MT5Account": str(challenge.mt5Account), "Status": 0}
        headers = {"x-api-key": EXTERNAL_KEY}
        try:
            requests.get(disable_url, params=params, headers=headers, timeout=10)
            mt5_disabled = True
            reason_parts = []
            if over_limit_hit:
                reason_parts.append(f"overall loss {overAllLossPercent}%")
            if daily_limit_hit:
                reason_parts.append(f"daily loss {dailyLossPercent}%")
            disable_reason = "MT5 account disabled due to " + " & ".join(reason_parts)

            # mark challenge closed & txn closed
            try:
                challenge.status = "Closed"
                challenge.reason = disable_reason
                challenge.updatedAt = timezone.now()
                challenge.save(update_fields=["status", "reason", "updatedAt"])
            except Exception:
                logger.exception("Failed to mark challenge closed after disable")

            try:
                txn.status = "Closed"
                txn.updatedAt = timezone.now()
                txn.save(update_fields=["status", "updatedAt"])
            except Exception:
                logger.exception("Failed to close txn after disable")
        except Exception as e:
            mt5_disabled = True
            disable_reason = f"MT5 disable attempt failed: {e}"

    return mt5_disabled, disable_reason



# ------------------------------------------------------------------------
# Transactions update/create (per challenge)
# ------------------------------------------------------------------------
@transaction.atomic
def update_trading_and_txn(user, challenge, data, managerIndex, API_KEY, newPhase, demoOrLive, new_mt5_account=None):
    original_mt5 = data["mt5Account"]
    profitNLoss = data["profitNLoss"]
    unrealized = data["unrealized"]
    account_size = data["account_size"]
    overAllLossLimit = data["overAllLossLimit"]
    dailyLossLimit = data["dailyLossLimit"]

    final_mt5 = new_mt5_account or original_mt5

    txn, _ = Transactions.objects.get_or_create(
        userId=user,
        challengeId=challenge,
        mt5Account=final_mt5,
        defaults={
            "phase": newPhase,
            "demoOrLive": demoOrLive,
            "dailyLoss": "0.0",
            "overAllLoss": "0.0",
            "dailyLossDate": timezone.localdate(),
        },
    )

    # Reset daily loss tracker if new day
    today = timezone.localdate()
    if txn.dailyLossDate != today:
        txn.dailyLoss = "0.0"
        txn.dailyLossDate = today

    txn.phase = newPhase
    txn.demoOrLive = demoOrLive
    txn.accountType = challenge.accountType
    txn.deposit = challenge.deposit
    txn.accountSize = challenge.accountSize
    txn.updatedAt = timezone.now()
    txn.save()

    # Monitor losses and disable if necessary
    mt5_disabled, disable_reason = monitor_and_disable_losses_for_challenge(
        challenge, txn, managerIndex, API_KEY, profitNLoss, unrealized, account_size, overAllLossLimit, dailyLossLimit
    )

    return txn, mt5_disabled, disable_reason


# ------------------------------------------------------------------------
# Master per-challenge wrapper
# ------------------------------------------------------------------------
@transaction.atomic
def phase_helper(user, challenge, managerIndex, API_KEY):
    data, _, status = fetch_mt5_and_calculate(user, challenge, managerIndex, API_KEY)
    if "error" in data:
        return data, status
    # 🚨 BLOCK PROCESSING IF CHALLENGE IS ALREADY CLOSED
    if challenge.status and challenge.status.lower() == "closed":
        return {
            "error": "This challenge is already closed and the MT5 account is disabled.",
            "challengeId": challenge.id,
            "reason": challenge.reason,
        }, 403
    (
        newPhase,
        demoOrLive,
        new_mt5,
        new_dep,
        phaseMessage,
        tradingDays,
        leftTradingDays,
        requiredTradingDays,
    ) = update_phase_logic(user, challenge, data, managerIndex, API_KEY)

    txn, mt5_disabled, disable_reason = update_trading_and_txn(
        user, challenge, data, managerIndex, API_KEY, newPhase, demoOrLive, new_mt5_account=new_mt5
    )

    if mt5_disabled:
        phaseMessage = (phaseMessage + " | " if phaseMessage else "") + disable_reason

        # =====================================================
    # Withdraw tracking (ONLY when challenge is LIVE)
    # =====================================================
    try:
        # No withdraw tracking for DEMO accounts
        if challenge.demoOrLive.lower() != "live":
            logger.debug(f"[Withdraw Skipped] DEMO Challenge {challenge.id} (User {user.id})")
        else:
            # LIVE → update or create withdraw entry
            totalProfit = data["profitNLoss"] if data["profitNLoss"] > 0 else Decimal("0.00")

            withdraw_obj = Withdraw.objects.filter(user=user, challengeId=challenge).order_by('-createdAt').first()

            if withdraw_obj:
                previous_total = withdraw_obj.totalProfit
                previous_left = withdraw_obj.leftProfit

                new_total = totalProfit
                new_left = max(new_total - withdraw_obj.amount, Decimal("0.00"))

                withdraw_obj.totalProfit = new_total
                withdraw_obj.leftProfit = new_left
                withdraw_obj.updatedAt = timezone.now()
                withdraw_obj.save(update_fields=["totalProfit", "leftProfit", "updatedAt"])

                logger.debug(
                    f"[Withdraw Sync LIVE] User={user.id} | Challenge={challenge.id} | "
                    f"PrevTotal={previous_total}→{new_total} | PrevLeft={previous_left}→{new_left}"
                )
            else:
                Withdraw.objects.create(
                    user=user,
                    challengeId=challenge,
                    amount=Decimal("0.00"),
                    totalProfit=totalProfit,
                    leftProfit=totalProfit,
                    status="pending",
                    createdAt=timezone.now(),
                )
                logger.debug(f"[Withdraw Init LIVE] User={user.id} | Challenge={challenge.id} | Profit={totalProfit}")
    except Exception as e:
        logger.exception(f"Withdraw update failed: User={user.id} | Challenge={challenge.id} | {e}")

    response_payload = {
        "message": phaseMessage if newPhase > data["currentPhase"] else "Phase, trading days, and losses updated successfully",
        "challengeId": challenge.id,
        "userId": user.id,
        "mt5Account": challenge.mt5Account,
        "profitNLoss %": f"{data['percent']} %",
        "phase": newPhase,
        "profitNLoss": str(data["profitNLoss"]),
        "unrealizedLoss": str(data["unrealized"]),
        "demoOrLive": demoOrLive,
        "overAllLoss": txn.overAllLoss,
        "dailyLoss": txn.dailyLoss,
        "accountType": challenge.accountType,
        "tradingDays": tradingDays,
        "requiredTradingDays": requiredTradingDays,
        "leftTradingDays": leftTradingDays,
        "transactionId": txn.id if getattr(txn, "id", None) else None,
        "status": challenge.status,
        "reason": challenge.reason,
    }
    if new_mt5:
        response_payload["newMT5Account"] = new_mt5
    if new_dep:
        response_payload["newDepositId"] = new_dep

    return response_payload, 200


# ------------------------------------------------------------------------
# API View (per-challenge)
# ------------------------------------------------------------------------
class PhaseUpdateDaily(APIView):
    def post(self, request):
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error": "missing x-api-key"}, status=400)
        if XAPI_KEY != API_KEY:
            return Response({"error": "invalid x-api-key"}, status=400)

        userId = request.data.get("userId")
        challengeId = request.data.get("challengeId")
        managerIndex = request.data.get("managerIndex")
        if not userId or not challengeId or managerIndex is None:
            return Response({"error": "userId, challengeId, managerIndex required"}, status=400)

        try:
            user = User.objects.get(id=userId)
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=404)

        try:
            challenge = Challenge.objects.get(id=challengeId, userId=user)
        except Challenge.DoesNotExist:
            return Response({"error": "Challenge not found for this user"}, status=404)

        with transaction.atomic():
            resp, status = phase_helper(user, challenge, managerIndex, API_KEY)
        return Response(resp, status=status)
