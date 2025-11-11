from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory
from django.utils import timezone
from django.conf import settings
from django.db import transaction
from decimal import Decimal, getcontext
from ...models import User, Deposit, Challenge, Transactions, AccountTypeLimits, TradingDays, Withdraw
from ..deposits.deposit_views import AddDeposit
import requests

getcontext().prec = 10
BASE_URL = settings.BASE_URL
EXTERNAL_KEY = settings.EXTERNAL_KEY
API_KEY = settings.API_KEY


#  1️⃣ HELPER: FETCH MT5 ACCOUNT & CALCULATE BASIC VALUES
def fetch_mt5_and_calculate(user, managerIndex, API_KEY):
    if not user.mt5Account:
        return {"error": "User does not have any MT5 account yet"}, None, 404

    mt5Account = user.mt5Account
    url = f"{BASE_URL}/api/mt5/GetUserInfoByAccounts"
    payload = {"Manager_Index": int(managerIndex), "MT5Accounts": [int(mt5Account)]}
    headers = {"Content-Type": "application/json", "x-api-key": EXTERNAL_KEY}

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


#  2️⃣ PHASE UPGRADE LOGIC
@transaction.atomic
def update_phase_logic(user, data, managerIndex, API_KEY):
    mt5Account = data["mt5Account"]
    accountType = data["accountType"]
    currentPhase = int(data["currentPhase"])
    percent = Decimal(str(data["percent"]))
    newPhase, phaseMessage = currentPhase, "No phase upgrade"
    new_mt5_account, new_deposit_id = None, None
    upgrade_reason = "none"

    # --- Fetch limits for current/next phase ---
    current_limit = AccountTypeLimits.objects.filter(
        accountType__iexact=accountType, phase=currentPhase
    ).first()
    next_limit = AccountTypeLimits.objects.filter(
        accountType__iexact=accountType, phase=currentPhase + 1
    ).first()

    maxProfit = Decimal(str(current_limit.maxProfit or "Infinity")) if current_limit else Decimal("Infinity")
    demoOrLive = (current_limit.demoOrLive or "demo").lower() if current_limit else "demo"

    # ✅ requiredTradingDays = user.tradingDays
    requiredTradingDays = int(user.tradingDays or 0)

    # ✅ Dynamically count profitable trading days
    profitable_days_qs = TradingDays.objects.filter(
        userId=user,
        mt5Account=str(mt5Account),
        profitNLoss__gt="0"
    ).values_list("date__date", flat=True).distinct()

    tradingDays = profitable_days_qs.count()

    # ✅ If current MT5 shows profit but no record yet, count today as an additional day
    if data["profitNLoss"] > 0:
        today = timezone.localdate()
        has_today_entry = TradingDays.objects.filter(
            userId=user,
            mt5Account=str(mt5Account),
            date__date=today
        ).exists()
        if not has_today_entry:
            tradingDays += 1

    # ✅ Compute left days dynamically
    leftTradingDays = max(requiredTradingDays - tradingDays, 0)

    # ✅ Phase upgrade logic
    if maxProfit != Decimal("Infinity") and percent >= maxProfit and next_limit:
        newPhase = currentPhase + 1
        upgrade_reason = "profit_target"
        phaseMessage = f"Phase upgraded to {newPhase} for reaching {maxProfit}% target."
    elif tradingDays >= requiredTradingDays and requiredTradingDays > 0 and next_limit:
        newPhase = currentPhase + 1
        upgrade_reason = "profitable_days"
        phaseMessage = f"Phase upgraded to {newPhase} for completing {requiredTradingDays} profitable days."

    # --- Phase upgrade action ---
    if newPhase > currentPhase:
        user.phase = newPhase
        user.updatedAt = timezone.now()
        user.save(update_fields=["phase", "updatedAt"])
        demoOrLive = (next_limit.demoOrLive or demoOrLive).lower() if next_limit else demoOrLive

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

    # --- Update Challenge demo/live ---
    for ch in Challenge.objects.filter(userId=user, mt5Account=mt5Account):
        ch.demoOrLive = demoOrLive
        if newPhase > int(ch.phase or 0):
            ch.phase = newPhase
        ch.updatedAt = timezone.now()
        ch.save()

    # Return everything required for response
    return (
        newPhase,
        demoOrLive,
        new_mt5_account,
        new_deposit_id,
        phaseMessage,
        tradingDays,
        leftTradingDays,
        requiredTradingDays,
    )


#  3️⃣ TRANSACTIONS + TRADING DAYS (original kept same)
@transaction.atomic
def update_trading_and_txn(user, data, managerIndex, API_KEY, newPhase, demoOrLive, new_mt5_account=None):
    original_mt5 = data["mt5Account"]
    profitNLoss = data["profitNLoss"]
    percent = data["percent"]
    unrealized = data["unrealized"]
    account_size = data["account_size"]
    overAllLossLimit = data["overAllLossLimit"]
    dailyLossLimit = data["dailyLossLimit"]

    final_mt5 = new_mt5_account or original_mt5

    txn, _ = Transactions.objects.get_or_create(
        userId=user,
        mt5Account=final_mt5,
        defaults={
            "phase": newPhase,
            "demoOrLive": demoOrLive,
            "overAllLoss": "0.0",
            "dailyLoss": "0.0",
            "dailyLossDate": timezone.localdate(),
        },
    )
    previous_phase = txn.phase or 0
    txn.phase = newPhase
    txn.demoOrLive = demoOrLive
    txn.accountType = user.accountType
    txn.deposit = user.deposit
    txn.accountSize = user.accountSize
    txn.status = f"Upgraded {previous_phase}→{newPhase}" if newPhase > int(previous_phase) else f"Phase {newPhase}"

    challenge = Challenge.objects.filter(userId=user, mt5Account=final_mt5).first() or Challenge.objects.filter(
        userId=user
    ).order_by("-createdAt").first()
    if challenge:
        txn.challengeId = challenge

    today = timezone.localdate()
    if txn.dailyLossDate != today:
        txn.dailyLoss = "0.0"
        txn.dailyLossDate = today
        txn.save(update_fields=["dailyLoss", "dailyLossDate"])

    mt5_disabled, disable_reason = False, ""
    if profitNLoss < 0:
        overAllLossPercent = (
            abs(profitNLoss / account_size) * 100
        ).quantize(Decimal("0.01")) if account_size > 0 else Decimal("0.00")
        dailyLossPercent = (
            abs(unrealized / account_size) * 100
        ).quantize(Decimal("0.01")) if account_size > 0 else Decimal("0.00")
        if dailyLossPercent > Decimal(txn.dailyLoss or "0"):
            txn.dailyLoss = str(dailyLossPercent)
        if overAllLossPercent > Decimal(txn.overAllLoss or "0"):
            txn.overAllLoss = str(overAllLossPercent)
        over_limit_hit = (
            overAllLossPercent >= overAllLossLimit if overAllLossLimit != Decimal("Infinity") else False
        )
        daily_limit_hit = (
            dailyLossPercent >= dailyLossLimit if dailyLossLimit != Decimal("Infinity") else False
        )
        if over_limit_hit or daily_limit_hit:
            disable_url = f"{BASE_URL}/api/mt5/EnableProfileAccount"
            params = {"Manager_Index": managerIndex, "MT5Account": final_mt5, "Status": 0}
            headers = {"x-api-key": API_KEY}
            try:
                requests.get(disable_url, headers=headers, params=params, timeout=10)
                mt5_disabled = True
                disable_reason = "MT5 disabled due to limit breach"
                user.mt5Account = None
                user.phase = 0
                user.accountType = None
                user.save()
                for ch in Challenge.objects.filter(userId=user, mt5Account=final_mt5):
                    ch.reason = "Loss Limit Hit"
                    ch.status = "Closed"
                    ch.save()
                txn.status = "Closed"
                txn.save()
            except Exception:
                mt5_disabled = True
                disable_reason = "Loss exceeded (disable failed)"
    txn.updatedAt = timezone.now()
    txn.save()

    return txn, mt5_disabled, disable_reason


#  4️⃣ MASTER WRAPPER
@transaction.atomic
def phase_helper(user, managerIndex, API_KEY):
    data, _, status = fetch_mt5_and_calculate(user, managerIndex, API_KEY)
    if "error" in data:
        return data, status

    (
        newPhase,
        demoOrLive,
        new_mt5,
        new_dep,
        phaseMessage,
        tradingDays,
        leftTradingDays,
        requiredTradingDays,
    ) = update_phase_logic(user, data, managerIndex, API_KEY)

    txn, mt5_disabled, disable_reason = update_trading_and_txn(
        user, data, managerIndex, API_KEY, newPhase, demoOrLive, new_mt5_account=new_mt5
    )
    if mt5_disabled:
        phaseMessage += f" | {disable_reason}"
        
    # =====================================================
    # 🔹 Withdraw Profit Auto Update (Same as previous version)
    # =====================================================
    try:
        totalProfit = data["profitNLoss"] if data["profitNLoss"] > 0 else Decimal("0.00")

        withdraw_obj = Withdraw.objects.filter(user=user).order_by("-createdAt").first()
        if withdraw_obj:
            withdraw_obj.totalProfit = totalProfit
            withdraw_obj.leftProfit = totalProfit - withdraw_obj.amount
            withdraw_obj.updatedAt = timezone.now()
            withdraw_obj.save(update_fields=["totalProfit", "leftProfit", "updatedAt"])  
        else:
            Withdraw.objects.create(
                user=user,
                amount=Decimal("0.00"),
                totalProfit=totalProfit,
                leftProfit=totalProfit,
                status="pending",
            )
    except Exception as e:
        print(f"[Withdraw Update Error] {e}")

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
        "tradingDays": tradingDays,
        "requiredTradingDays": requiredTradingDays,
        "leftTradingDays": leftTradingDays,
    }
    if new_mt5:
        response["newMT5Account"] = new_mt5
    if new_dep:
        response["newDepositId"] = new_dep
    return response, 200


#  5️⃣ MAIN ENDPOINT
class PhaseUpdateDaily(APIView):
    def post(self, request):
        # API_KEY
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error":"missing x-api-key"},status=400)
        if not XAPI_KEY==API_KEY:
            return Response({"error":"invalid x-api-key"},status=400)
        
        userId = request.data.get("userId")
        managerIndex = request.data.get("managerIndex")
        if not userId or managerIndex is None:
            return Response({"error": "userId, managerIndex required"}, status=400)
        try:
            user = User.objects.get(id=userId)
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=404)
        with transaction.atomic():
            resp, status = phase_helper(user, managerIndex, API_KEY)
        return Response(resp, status=status)
