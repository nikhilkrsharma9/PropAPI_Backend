from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory
from django.utils import timezone
from django.conf import settings
from django.db import transaction
from decimal import Decimal, getcontext
from ...models import User, Deposit, Challenge, Transactions, AccountTypeLimits, TradingDays
from ..deposits.deposit_views import AddDeposit
import requests
getcontext().prec = 10
BASE_URL = settings.BASE_URL

#  1️⃣ HELPER: FETCH MT5 ACCOUNT & CALCULATE BASIC VALUES
def fetch_mt5_and_calculate(user, managerIndex, API_KEY):
    if not user.mt5Account:
        return {"error": "User does not have any MT5 account yet"}, None, 404
    mt5Account = user.mt5Account
    url = f"{BASE_URL}/api/mt5/GetUserInfoByAccounts"
    payload = {"Manager_Index": int(managerIndex), "MT5Accounts": [int(mt5Account)]}
    headers = {"Content-Type": "application/json", "x-api-key": API_KEY}
    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=15)
        resp.raise_for_status()
        external_data = resp.json()
    except requests.exceptions.RequestException as e:
        return {"error": f"External API failed: {str(e)}"}, None, 500
    if not isinstance(external_data, list) or not external_data:
        return {"error": "Invalid or empty response from MT5 server"}, None, 400
    acc_info = external_data[0]
    account_size = Decimal(str(user.accountSize or 0))
    equity = Decimal(str(acc_info.get("Equity", 0)))
    unrealized = Decimal(str(acc_info.get("UnRealizedPL", 0)))
    profitNLoss = equity - account_size
    percent = (profitNLoss / account_size * 100).quantize(Decimal("0.01")) if account_size > 0 else Decimal("0.00")
    accountType = (user.accountType or "Basic").strip().capitalize()
    currentPhase = getattr(user, "phase", 1) or 1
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
    
#  2️⃣ HELPER: PHASE LOGIC, DEMO/LIVE, DEPOSIT CREATION (DYNAMIC)
#     -> NOTE: returns new_mt5_account if AddDeposit created one
@transaction.atomic
def update_phase_logic(user, data, managerIndex, API_KEY):
    mt5Account = data["mt5Account"]
    accountType = data["accountType"]
    currentPhase = int(data["currentPhase"])
    percent = Decimal(str(data["percent"]))
    newPhase, phaseMessage = currentPhase, "No phase upgrade"
    new_mt5_account, new_deposit_id = None, None
    # --- Get current and next phase limits dynamically ---
    current_limit = AccountTypeLimits.objects.filter(
        accountType__iexact=accountType, phase=currentPhase
    ).first()
    next_limit = AccountTypeLimits.objects.filter(
        accountType__iexact=accountType, phase=currentPhase + 1
    ).first()
    # Default fallback values
    maxProfit = Decimal(str(current_limit.maxProfit or "Infinity")) if current_limit else Decimal("Infinity")
    demoOrLive = (current_limit.demoOrLive or "demo").lower() if current_limit else "demo"
    # --- Phase Upgrade Logic (Dynamic) ---
    if maxProfit != Decimal("Infinity") and percent >= maxProfit and next_limit:
        newPhase = currentPhase + 1
        phaseMessage = f"Phase upgraded to {newPhase} for reaching {maxProfit}% target."
        demoOrLive = (next_limit.demoOrLive or demoOrLive).lower()  # only upgrade after reaching new phase
    # --- Phase Upgrade Action ---
    if newPhase > currentPhase:
        user.phase = newPhase
        user.demoOrLive = demoOrLive
        user.updatedAt = timezone.now()
        user.save()
        latest_deposit = Deposit.objects.filter(userId=user).order_by("-createdAt").first()
        if latest_deposit:
            deposit_data = {
                "managerIndex": managerIndex,
                "userId": user.id,
                "challengeId": latest_deposit.challengeId.id if latest_deposit.challengeId else None,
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
            # --- Trigger AddDeposit to generate next-phase MT5 account ---
            factory = APIRequestFactory()
            new_request = factory.post("/prop/AddDeposit/", deposit_data, format="json")
            new_request.headers = {"x-api-key": API_KEY}
            add_deposit_view = AddDeposit.as_view()
            add_deposit_response = add_deposit_view(new_request)
            if getattr(add_deposit_response, "status_code", None) == 201:
                response_json = getattr(add_deposit_response, "data", {}) or {}
                new_mt5_account = (
                    response_json.get("data", {}).get("mt5Account")
                    or response_json.get("mt5Account")
                    or response_json.get("data")
                )
                if isinstance(new_mt5_account, dict):
                    new_mt5_account = new_mt5_account.get("mt5Account")
                new_deposit_id = (
                    response_json.get("data", {}).get("depositId")
                    or response_json.get("depositId")
                )
                phaseMessage += " | New MT5 account created."
                try:
                    user.mt5Account = new_mt5_account
                    user.save(update_fields=["mt5Account", "updatedAt"])
                except Exception:
                    pass
            else:
                phaseMessage += " | AddDeposit failed."

    # --- Update Challenge ---
    for ch in Challenge.objects.filter(userId=user, mt5Account=mt5Account):
        ch.demoOrLive = demoOrLive
        if newPhase > int(ch.phase or 0):
            ch.phase = newPhase
        ch.updatedAt = timezone.now()
        ch.save()
    return newPhase, demoOrLive, new_mt5_account, new_deposit_id, phaseMessage

#  3️⃣ HELPER: TRANSACTIONS, LOSS CHECK, TRADING DAYS
#     -> now accepts new_mt5_account to decide final mt5
@transaction.atomic
def update_trading_and_txn(user, data, managerIndex, API_KEY, newPhase, demoOrLive, new_mt5_account=None):
    # original mt5 from data (before AddDeposit)
    original_mt5 = data["mt5Account"]
    profitNLoss = data["profitNLoss"]
    percent = data["percent"]
    unrealized = data["unrealized"]
    account_size = data["account_size"]
    overAllLossLimit = data["overAllLossLimit"]
    dailyLossLimit = data["dailyLossLimit"]
    # --- Decide which MT5 account to use for Transactions and TradingDays ---
    final_mt5 = new_mt5_account or original_mt5

    # --- Transactions record tied to the final mt5 account ---
    txn, _ = Transactions.objects.get_or_create(
        userId=user, mt5Account=final_mt5,
        defaults={
            "phase": newPhase,
            "demoOrLive": demoOrLive,
            "overAllLoss": "0.0",
            "dailyLoss": "0.0",
            "dailyLossDate": timezone.localdate(),
        }
    )
    previous_phase = txn.phase or 0
    txn.phase = newPhase
    txn.demoOrLive = demoOrLive
    txn.accountType = user.accountType
    txn.deposit = user.deposit
    txn.accountSize = user.accountSize
    # Track current account journey (instead of just "Enabled")
    if newPhase > int(previous_phase):
        txn.status = f"Upgraded {previous_phase}→{newPhase}"
    else:
        txn.status = f"Phase {newPhase}"
    # Try to find the related Challenge by final_mt5 or fallback to user's latest
    try:
        challenge = Challenge.objects.filter(userId=user, mt5Account=final_mt5).first()
        if not challenge:
            challenge = Challenge.objects.filter(userId=user).order_by('-createdAt').first()
    except Exception:
        challenge = None

    if challenge:
        txn.challengeId = challenge
    today = timezone.localdate()
    if txn.dailyLossDate != today:
        txn.dailyLoss = "0.0"
        txn.dailyLossDate = today
        txn.save(update_fields=["dailyLoss", "dailyLossDate"])
    mt5_disabled, disable_reason = False, ""
    # --- Loss Logic ---
    if profitNLoss < 0:
        overAllLossPercent = (abs(profitNLoss / account_size) * 100).quantize(Decimal("0.01")) if account_size > 0 else Decimal("0.00")
        dailyLossPercent = (abs(unrealized / account_size) * 100).quantize(Decimal("0.01")) if account_size > 0 else Decimal("0.00")
        if dailyLossPercent > Decimal(txn.dailyLoss or "0"):
            txn.dailyLoss = str(dailyLossPercent)
        if overAllLossPercent > Decimal(txn.overAllLoss or "0"):
            txn.overAllLoss = str(overAllLossPercent)
        over_limit_hit = overAllLossPercent >= overAllLossLimit if overAllLossLimit != Decimal("Infinity") else False
        daily_limit_hit = dailyLossPercent >= dailyLossLimit if dailyLossLimit != Decimal("Infinity") else False
        if over_limit_hit or daily_limit_hit:
            disable_url = f"{BASE_URL}/api/mt5/EnableProfileAccount"
            params = {"Manager_Index": managerIndex, "MT5Account": final_mt5, "Status": 0}
            headers = {"x-api-key": API_KEY}
            try:
                requests.get(disable_url, headers=headers, params=params, timeout=10)
                mt5_disabled = True
                disable_reason = "MT5 disabled due to "
                if over_limit_hit:
                    disable_reason += f"overall loss {overAllLossPercent}% "
                if daily_limit_hit:
                    disable_reason += f"daily loss {dailyLossPercent}%"
                # Reset user and related challenges (use final_mt5 only if it's the active one)
                user.mt5Account = None
                user.accountType = None
                user.phase = 0
                user.save()
                for ch in Challenge.objects.filter(userId=user, mt5Account=final_mt5):
                   # ch.mt5Account = None
                   # ch.accountType = None
                    ch.reason = "Daily Loss Reached"
                    ch.status="Closed"
                   # ch.phase = 0
                    ch.save()
                    # updating txn.status
                    txn.status="Closed"
                    txn.save
            except Exception:
                mt5_disabled = True
                disable_reason = "MT5 disable failed but loss exceeded"
    txn.updatedAt = timezone.now()
    txn.save()
    # --- TradingDays Save / Update (RESET when new MT5 created) ---
    try:
        latest_challenge = Challenge.objects.filter(userId=user).order_by("-createdAt").first()
        today = timezone.localdate()
        # If a new MT5 was just created, start fresh for that account:
        if new_mt5_account:
            # required days reset to 1 for the new MT5 account
            required_profitable_days = 1
            # Force creation of a new TradingDays row for the new MT5 account for today
            TradingDays.objects.create(
                userId=user,
                challengeId=latest_challenge,
                mt5Account=str(final_mt5),
                accountType=user.accountType or "",
                accountSize=str(user.accountSize or "0"),
                deposit=str(user.deposit or "0"),
                profitNLoss=str(profitNLoss),
                maxProfit=str(percent),
                dailyLoss=str(txn.dailyLoss or "0"),
                overAllLoss=str(txn.overAllLoss or "0"),
                requiredProfitableDays=str(required_profitable_days),
                date=timezone.now(),
                createdAt=timezone.now(),
                updatedAt=timezone.now(),
            )
        else:
            # No new MT5 — increment based on previous rows for the same mt5Account
            # Count only previous trading days for this mt5Account (before today)
            total_existing_days = TradingDays.objects.filter(
                userId=user,
                challengeId=latest_challenge,
                mt5Account=str(final_mt5),
                date__lt=today
            ).count()
            if total_existing_days == 0:
                required_profitable_days = 1
            else:
                required_profitable_days = min(total_existing_days + 1, user.passedTradingDays or (total_existing_days + 1))
            # Try to find today's record for this mt5 (or any existing day for same user/challenge/date)
            trading_day = TradingDays.objects.filter(
                userId=user,
                challengeId=latest_challenge,
                mt5Account=str(final_mt5),
                date__date=today
            ).first()
            # If exact mt5+date row not found, fall back to any enabled day for today (older flow)
            if not trading_day:
                trading_day = TradingDays.objects.filter(
                    userId=user,
                    challengeId=latest_challenge,
                    date__date=today
                ).first()
            # fallback to latest previous day if still none
            if not trading_day:
                trading_day = TradingDays.objects.filter(
                    userId=user,
                    challengeId=latest_challenge,
                    mt5Account=str(final_mt5),
                    date__date__lte=today
                ).order_by("-date").first()
            if trading_day:
                # Update existing record
                trading_day.mt5Account = str(final_mt5)
                trading_day.accountType = user.accountType or ""
                trading_day.accountSize = str(user.accountSize or "0")
                trading_day.deposit = str(user.deposit or "0")
                if Decimal(str(profitNLoss)) > Decimal(trading_day.profitNLoss or "0"):
                    trading_day.profitNLoss = str(profitNLoss)
                if Decimal(str(percent)) > Decimal(trading_day.maxProfit or "0"):
                    trading_day.maxProfit = str(percent)
                if Decimal(str(txn.dailyLoss or "0")) > Decimal(trading_day.dailyLoss or "0"):
                    trading_day.dailyLoss = txn.dailyLoss
                if Decimal(str(txn.overAllLoss or "0")) > Decimal(trading_day.overAllLoss or "0"):
                    trading_day.overAllLoss = txn.overAllLoss
                trading_day.requiredProfitableDays = str(required_profitable_days)
                trading_day.updatedAt = timezone.now()
                trading_day.save()
            else:
                # Create new row for today for this mt5Account
                TradingDays.objects.create(
                    userId=user,
                    challengeId=latest_challenge,
                    mt5Account=str(final_mt5),
                    accountType=user.accountType or "",
                    accountSize=str(user.accountSize or "0"),
                    deposit=str(user.deposit or "0"),
                    profitNLoss=str(profitNLoss),
                    maxProfit=str(percent),
                    dailyLoss=str(txn.dailyLoss or "0"),
                    overAllLoss=str(txn.overAllLoss or "0"),
                    requiredProfitableDays=str(required_profitable_days),
                    date=timezone.now(),
                    createdAt=timezone.now(),
                    updatedAt=timezone.now(),
                )
    except Exception as e:
        print(f"[TradingDays Save Error] {e}")
    return txn, mt5_disabled, disable_reason

#  4️⃣ MASTER HELPER WRAPPER
@transaction.atomic
def phase_helper(user, managerIndex, API_KEY):
    data, _, status = fetch_mt5_and_calculate(user, managerIndex, API_KEY)
    if "error" in data:
        return data, status
    newPhase, demoOrLive, new_mt5, new_dep, phaseMessage = update_phase_logic(user, data, managerIndex, API_KEY)
    # pass new_mt5 into trading update so it can reset/create rows for new account
    txn, mt5_disabled, disable_reason = update_trading_and_txn(user, data, managerIndex, API_KEY, newPhase, demoOrLive, new_mt5_account=new_mt5)
    if mt5_disabled:
        phaseMessage += f" | {disable_reason}"
    response = {
        "message": phaseMessage if newPhase > data["currentPhase"] else "Phase, type, and losses updated successfully",
        "userId": user.id,
        "mt5Account": data["mt5Account"],
        "profitNLoss %": f"{data['percent']} %",
        "phase": newPhase,
        "profitNLoss": str(data["profitNLoss"]),
        "unrealizedLoss": str(data["unrealized"]),
        "demoOrLive": demoOrLive,
        "overAllLoss": txn.overAllLoss,
        "dailyLoss": txn.dailyLoss,
        "accountType": user.accountType,
    }
    if new_mt5:
        response["newMT5Account"] = new_mt5
    if new_dep:
        response["newDepositId"] = new_dep
    return response, 200

#  5️⃣ MAIN API ENDPOINT
class PhaseUpdateDaily(APIView):
    def post(self, request):
        userId = request.data.get("userId")
        managerIndex = request.data.get("managerIndex")
        API_KEY = request.headers.get("x-api-key")
        if not userId or managerIndex is None or API_KEY is None:
            return Response({"error": "userId, managerIndex, and x-api-key required"}, status=400)
        try:
            user = User.objects.get(id=userId)
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=404)
        with transaction.atomic():
            resp, status = phase_helper(user, managerIndex, API_KEY)
        return Response(resp, status=status)
