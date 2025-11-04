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
@transaction.atomic
def update_phase_logic(user, data, managerIndex, API_KEY):
    mt5Account = data["mt5Account"]
    accountType = data["accountType"]
    currentPhase = int(data["currentPhase"])
    percent = Decimal(str(data["percent"]))
    maxProfit = Decimal(str(data["maxProfit"])) if data["maxProfit"] != "Infinity" else Decimal("Infinity")
    newPhase, phaseMessage = currentPhase, "No phase upgrade"
    new_mt5_account, new_deposit_id = None, None
    # --- Get limits dynamically from DB ---
    current_limit = AccountTypeLimits.objects.filter(
        accountType__iexact=accountType, phase=currentPhase
    ).first()
    next_limit = AccountTypeLimits.objects.filter(
        accountType__iexact=accountType, phase=currentPhase + 1
    ).first()
    demoOrLive = (current_limit.demoOrLive or "demo").lower() if current_limit else "demo"
    # # 🔧 Ensure user's demoOrLive is never null (even if no phase upgrade)
    # if not user.demoOrLive or user.demoOrLive.lower() != demoOrLive:
    #     user.demoOrLive = demoOrLive
    #     user.save(update_fields=["demoOrLive"])
        
    # --- Phase Upgrade Logic ---
    if maxProfit != Decimal("Infinity") and percent >= maxProfit and next_limit:
        newPhase = currentPhase + 1
        phaseMessage = f"Phase upgraded to {newPhase} for reaching {maxProfit}% target."
        demoOrLive = (next_limit.demoOrLive or demoOrLive).lower()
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
    # --- Update Challenge Records ---
    for ch in Challenge.objects.filter(userId=user, mt5Account=mt5Account):
        ch.demoOrLive = demoOrLive
        if newPhase > int(ch.phase or 0):
            ch.phase = newPhase
        ch.updatedAt = timezone.now()
        ch.save()
    return newPhase, demoOrLive, new_mt5_account, new_deposit_id, phaseMessage

#  3️⃣ HELPER: Transaction , TradingDays model update and Account Disable if dailyLoss and overAllLoss hit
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

                # Reset user and related challenges
                user.mt5Account = None
                user.accountType = None
                user.phase = 0
                user.save()
                for ch in Challenge.objects.filter(userId=user, mt5Account=final_mt5):
                   # ch.mt5Account = None
                   # ch.accountType = None
                    ch.reason="Daily Loss Reached"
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

        # --- When a new MT5 account is created, start fresh ---
        if new_mt5_account:
            required_Trading_Days = 1
            profitable_Trading_Days = 1 if profitNLoss > 0 else 0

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
                requiredTradingDays=str(required_Trading_Days),
                profitableTradingDays=str(profitable_Trading_Days),
                date=timezone.now(),
                createdAt=timezone.now(),
                updatedAt=timezone.now(),
            )

        else:
            # --- Count total trading days (distinct) ---
            total_existing_days = TradingDays.objects.filter(
                userId=user,
                challengeId=latest_challenge,
                mt5Account=str(final_mt5),
                date__lt=today
            ).values("date").distinct().count()
            required_Trading_Days = total_existing_days + 1

            # --- Get or create today’s trading record ---
            trading_day_today, created = TradingDays.objects.get_or_create(
                userId=user,
                challengeId=latest_challenge,
                mt5Account=str(final_mt5),
                date__date=today,
                defaults={
                    "accountType": user.accountType or "",
                    "accountSize": str(user.accountSize or "0"),
                    "deposit": str(user.deposit or "0"),
                    "profitNLoss": str(profitNLoss),
                    "maxProfit": str(percent),
                    "dailyLoss": str(txn.dailyLoss or "0"),
                    "overAllLoss": str(txn.overAllLoss or "0"),
                    "requiredTradingDays": str(required_Trading_Days),
                    "profitableTradingDays": "0",
                    "date": timezone.now(),
                    "createdAt": timezone.now(),
                    "updatedAt": timezone.now(),
                },
            )

            # --- Update if already exists ---
            if not created:
                if Decimal(str(profitNLoss)) > Decimal(trading_day_today.profitNLoss or "0"):
                    trading_day_today.profitNLoss = str(profitNLoss)
                if Decimal(str(percent)) > Decimal(trading_day_today.maxProfit or "0"):
                    trading_day_today.maxProfit = str(percent)
                if Decimal(str(txn.dailyLoss or "0")) > Decimal(trading_day_today.dailyLoss or "0"):
                    trading_day_today.dailyLoss = txn.dailyLoss
                if Decimal(str(txn.overAllLoss or "0")) > Decimal(trading_day_today.overAllLoss or "0"):
                    trading_day_today.overAllLoss = txn.overAllLoss
                trading_day_today.requiredTradingDays = str(required_Trading_Days)
                trading_day_today.updatedAt = timezone.now()
                trading_day_today.save()

            # --- Determine profitable days count AFTER updating ---
            last_record = TradingDays.objects.filter(
                userId=user,
                challengeId=latest_challenge,
                mt5Account=str(final_mt5)
            ).exclude(id=trading_day_today.id).order_by("-date").first()

            previous_profitable_days = int(last_record.profitableTradingDays or 0) if last_record else 0
            if Decimal(str(trading_day_today.profitNLoss)) > 0:
                trading_day_today.profitableTradingDays = str(previous_profitable_days + 1)
            else:
                trading_day_today.profitableTradingDays = str(previous_profitable_days)

            trading_day_today.save()

    except Exception as e:
        print(f"[TradingDays Save Error] {e}")

    return txn, mt5_disabled, disable_reason

#  4️⃣ Helper to disable account when profitable trading days not met
def disable_account_due_to_profitable_days(user, challenge, managerIndex, API_KEY, data, reason=None):
    """
    Disables MT5 account and nullifies user & challenge if requiredTradingDays completed
    but profitableTradingDays not reached.
    """
    BASE_URL = getattr(settings, "BASE_URL", "")
    final_mt5 = str(data.get("mt5Account", ""))
    disable_url = f"{BASE_URL}/api/mt5/EnableProfileAccount"
    params = {"Manager_Index": managerIndex, "MT5Account": final_mt5, "Status": 0}
    headers = {"x-api-key": API_KEY}
    mt5_disabled = False
    disable_reason = reason or "Profitable trading days not met after completing required trading days."
    try:
        requests.get(disable_url, headers=headers, params=params, timeout=10)
        mt5_disabled = True
        disable_reason = "MT5 disabled because profitable trading days not met"
    except Exception:
        disable_reason = "MT5 disable API failed but profitable trading days not met"
    # --- Nullify user & challenge ---
    user.mt5Account = None
    user.accountType = None
    user.phase = 0
    user.save(update_fields=["mt5Account", "accountType", "phase"])
    if challenge:
        challenge.mt5Account = None
        challenge.accountType = None
        challenge.phase = 0
        challenge.status = "Closed"
        challenge.reason = "Daily Loss Reached"
        challenge.save(update_fields=["mt5Account", "accountType", "phase", "status"])
    return mt5_disabled, disable_reason

#  5️⃣ MASTER HELPER WRAPPER (UPDATED)
@transaction.atomic
def phase_helper(user, managerIndex, API_KEY):
    from ...models import TradingDays, Challenge
    # --- Fetch MT5 data ---
    data, _, status = fetch_mt5_and_calculate(user, managerIndex, API_KEY)
    if "error" in data:
        return data, status
    # --- Fetch latest challenge ---
    latest_challenge = Challenge.objects.filter(userId=user).order_by("-createdAt").first()
    # --- Get current phase & account info ---
    current_phase = int(data.get("currentPhase", 0))
    account_type = user.accountType
    # ✅ Get required values directly from User model
    requiredTradingDays = int(user.passedTradingDays or 0)
    profitableDaysRequired = int(user.profitableTradingDaysRequired or 0)
    # ✅ Latest TradingDays for progress tracking
    latest_day = None
    profitableTradingDays = 0
    completedTradingDays = 0
    if latest_challenge:
        latest_day = (
            TradingDays.objects.filter(
                userId=user,
                challengeId=latest_challenge,
                mt5Account=str(data.get("mt5Account", "")),
            ).order_by("-date").first()
        )
        if latest_day:
            profitableTradingDays = int(latest_day.profitableTradingDays or 0)
            completedTradingDays = int(latest_day.requiredTradingDays or 0)
    # ✅ Calculate remaining & needed profitable days
    remaining_days = max(requiredTradingDays - completedTradingDays, 0)
    needed_profitable = max(profitableDaysRequired - profitableTradingDays, 0)
    # ✅ PROFITABLE DAY CONDITION CHECK (for phase upgrade)
    eligible_for_phase_upgrade = True
    phaseMessage = ""
    if profitableDaysRequired > 0 and profitableTradingDays < profitableDaysRequired:
        eligible_for_phase_upgrade = False
        phaseMessage = (
            f"Phase upgrade halted: only {profitableTradingDays} profitable days "
            f"(need {profitableDaysRequired} for phase {current_phase})."
        )
    # 🚨 Disablement: when it’s impossible to reach required profitable days
    if (
        profitableDaysRequired > 0
        and requiredTradingDays > 0
        and remaining_days < needed_profitable
    ):
        mt5_disabled, disable_reason = disable_account_due_to_profitable_days(
            user,
            latest_challenge,
            managerIndex,
            API_KEY,
            data,
            reason=(
                f"Impossible to reach required profitable days: "
                f"{profitableTradingDays}/{profitableDaysRequired} achieved, "
                f"{remaining_days} days left."
            ),
        )
        phaseMessage = disable_reason
        response = {
            "message": phaseMessage,
            "userId": user.id,
            "mt5Account": None,
            "phase": current_phase,
            "status": "disabled_due_to_unreachable_profitable_days",
        }
        return response, 200
    # ✅ PHASE UPGRADE LOGIC (with profitable day check)
    if eligible_for_phase_upgrade:
        newPhase, demoOrLive, new_mt5, new_dep, phaseMessage = update_phase_logic(
            user, data, managerIndex, API_KEY
        )
    else:
        # newPhase = data["currentPhase"]
        # demoOrLive = latest_challenge.demoOrLive if latest_challenge else user.demoOrLive
        # new_mt5, new_dep = None, None
        newPhase = data["currentPhase"]
        demoOrLive = (
            getattr(latest_challenge, "demoOrLive", None)
            or data.get("demoOrLive")
            or "demo"
        )
        new_mt5, new_dep = None, None

        # 🔄 Sync latest challenge’s demoOrLive if missing
        if latest_challenge and not latest_challenge.demoOrLive:
            latest_challenge.demoOrLive = demoOrLive
            latest_challenge.updatedAt = timezone.now()
            latest_challenge.save(update_fields=["demoOrLive", "updatedAt"])
        
    # --- Update transactions & trading days ---
    txn, mt5_disabled, disable_reason = update_trading_and_txn(
        user, data, managerIndex, API_KEY, newPhase, demoOrLive, new_mt5_account=new_mt5
    )
    if mt5_disabled:
        phaseMessage += f" | {disable_reason}"
    # --- Fetch updated TradingDays for response ---
    todayProfitable = False
    if latest_challenge:
        latest_days = (
            TradingDays.objects.filter(
                userId=user,
                challengeId=latest_challenge,
                mt5Account=str(data.get("mt5Account", "")),
            ).order_by("-date").first()
        )
        if latest_days:
            requiredTradingDays = int(user.passedTradingDays or 0)
            profitableTradingDays = int(latest_days.profitableTradingDays or 0)
            todayProfitable = Decimal(str(latest_days.profitNLoss or "0")) > 0
    # --- Final API Response ---
    response = {
        "message": (
            phaseMessage
            if "halted" in phaseMessage
            else (
                phaseMessage
                if newPhase > data["currentPhase"]
                else "Phase, type, losses, and days updated successfully"
            )
        ),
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
        "requiredTradingDays": str(requiredTradingDays),
        "profitableTradingDays": str(profitableTradingDays),
        "todayProfitable": todayProfitable,
    }
    if new_mt5:
        response["newMT5Account"] = new_mt5
    if new_dep:
        response["newDepositId"] = new_dep

    return response, 200

#  5️⃣ MAIN API ENDPOINT
class ProfitablePhaseUpdateDaily(APIView):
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
