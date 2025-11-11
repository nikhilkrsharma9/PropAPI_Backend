from rest_framework.views import APIView
from rest_framework.response import Response
from django.db import transaction
from django.utils import timezone
from decimal import Decimal, getcontext
from ...models import (
    User, Deposit, Challenge, Transactions, AccountTypeLimits, TradingDays, Withdraw
)
from django.conf import settings
from ..deposits.deposit_views import AddDeposit
import requests

getcontext().prec = 10
BASE_URL = settings.BASE_URL
EXTERNAL_KEY = settings.EXTERNAL_KEY
API_KEY = settings.API_KEY

# profitablePhaseBy_Challenge.py

from .tradingDaysPhasesUpdate_views import (
    update_phase_logic,
    update_trading_and_txn,
    fetch_mt5_and_calculate
)
# =========================================================
#  1️⃣ FETCHING & LIMIT LOGIC
# =========================================================
def fetch_mt5_data(user, managerIndex):
    """
    Fetches MT5 account info from the external API and computes profit/loss
    based on live equity vs. initial deposit.
    """

    if not user.mt5Account:
        return {"error": "User does not have any MT5 account."}, 404

    mt5Account = user.mt5Account
    url = f"{BASE_URL}/api/mt5/GetUserInfoByAccounts"
    payload = {"Manager_Index": int(managerIndex), "MT5Accounts": [int(mt5Account)]}
    headers = {"Content-Type": "application/json", "x-api-key": EXTERNAL_KEY}

    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=15)
        resp.raise_for_status()
        external_data = resp.json()
    except requests.exceptions.RequestException as e:
        return {"error": f"External API failed: {str(e)}"}, 500

    # ✅ Validate response shape
    if not isinstance(external_data, list) or not external_data:
        return {"error": "Invalid or empty response from MT5 server"}, 400

    acc_info = external_data[0]

    # ✅ Get live MT5 account info
    equity = Decimal(str(acc_info.get("Equity", "0") or "0"))
    balance = Decimal(str(acc_info.get("Balance", "0") or "0"))
    unrealized = Decimal(str(acc_info.get("UnRealizedPL", "0") or "0"))
    account_size = Decimal(str(user.accountSize or "0"))

    # ✅ Calculate profit/loss
    profitNLoss = equity - account_size
    percent = (profitNLoss / account_size * 100).quantize(Decimal("0.01")) if account_size > 0 else Decimal("0.00")

    # ✅ Determine accountType, currentPhase
    accountType = (user.accountType or "Basic").capitalize()
    currentPhase = getattr(user, "phase", 1) or 1

    # ✅ Fetch dynamic limits
    limits = AccountTypeLimits.objects.filter(
        accountType__iexact=accountType, phase=currentPhase
    ).first()

    def _safe(val): return Decimal("Infinity") if val is None else Decimal(str(val))

    return {
        "user": user,
        "mt5Account": mt5Account,
        "accountType": accountType,
        "account_size": account_size,
        "equity": equity,
        "balance": balance,
        "unrealized": unrealized,
        "profitNLoss": profitNLoss,
        "percent": percent,
        "currentPhase": currentPhase,
        "maxProfit": _safe(limits.maxProfit) if limits else Decimal("Infinity"),
        "overAllLossLimit": _safe(limits.overAllLossLimit) if limits else Decimal("Infinity"),
        "dailyLossLimit": _safe(limits.dailyLossLimit) if limits else Decimal("Infinity"),
        "demoOrLive": (limits.demoOrLive or "demo").lower() if limits else "demo",
    }, 200


# =========================================================
#  2️⃣ UPDATE TRADING DAYS
# =========================================================
def update_trading_days(data):
    """
    Updates TradingDays with:
    - Carries forward only profitNLoss from last MT5 if upgraded
    - Resets tradingDaysCount & profitableDaysCount for new MT5
    - Only increases counts when an actual trade (profit/loss != 0) occurs
    """
    user, mt5Account = data["user"], data["mt5Account"]
    today = timezone.localdate()

    # --- Find related challenge ---
    challenge = Challenge.objects.filter(userId=user, mt5Account=mt5Account).first()
    if not challenge:
        challenge = Challenge.objects.filter(userId=user).order_by("-createdAt").first()

    equity = Decimal(str(data["equity"] or 0))
    account_size = Decimal(str(data["account_size"] or 0))
    if account_size <= 0:
        return 0, 0

    # --- Current profit/loss ---
    current_profit = equity - account_size
    current_profit_percent = (current_profit / account_size * 100).quantize(Decimal("0.01"))

    # --- Previous record for this MT5 ---
    prev_td = TradingDays.objects.filter(userId=user, mt5Account=mt5Account).order_by("-date").first()

    # 🧠 If this is a *new* MT5 account (no prior records)
    if not prev_td:
        prev_any = TradingDays.objects.filter(userId=user).exclude(mt5Account=mt5Account).order_by("-date").first()
        carry_forward_profit = Decimal(str(prev_any.profitNLoss)) if prev_any else Decimal("0")

        prev_cumulative = carry_forward_profit
        prev_max_profit = Decimal("0")
        prev_daily_loss = Decimal("0")
        prev_overall_loss = Decimal("0")

        tradingDaysCount = 0
        profitableDaysCount = 0
    else:
        prev_cumulative = Decimal(str(prev_td.profitNLoss))
        prev_max_profit = Decimal(str(prev_td.maxProfit))
        prev_daily_loss = Decimal(str(prev_td.dailyLoss))
        prev_overall_loss = Decimal(str(prev_td.overAllLoss))
        tradingDaysCount = int(prev_td.tradingDaysCount or 0)
        profitableDaysCount = int(prev_td.profitableDaysCount or 0)

    # --- Compute cumulative profit ---
    cumulative_profit = prev_cumulative + current_profit
    current_loss_percent = abs(current_profit_percent) if current_profit_percent < 0 else Decimal("0")

    # --- maxProfit, dailyLoss, overallLoss logic ---
    if current_profit_percent > 0 and current_profit_percent > prev_max_profit:
        new_max_profit = current_profit_percent
    else:
        new_max_profit = prev_max_profit

    new_daily_loss = max(prev_daily_loss, current_loss_percent)
    new_overall_loss = max(prev_overall_loss, current_loss_percent)

    # 🚫 If no trade yet (profit/loss == 0), do not create or count trading day
    if current_profit == 0:
        return tradingDaysCount, profitableDaysCount

    # ✅ Proceed only if actual profit/loss happened
    td = TradingDays.objects.filter(
        userId=user, mt5Account=mt5Account, date__date=today
    ).first()

    if not td:
        tradingDaysCount += 1
        if current_profit > 0:
            profitableDaysCount += 1

        td = TradingDays.objects.create(
            userId=user,
            challengeId=challenge,
            mt5Account=mt5Account,
            accountType=data["accountType"],
            accountSize=str(account_size),
            deposit=str(user.deposit or 0),
            profitNLoss=str(cumulative_profit),
            maxProfit=str(new_max_profit),
            dailyLoss=str(new_daily_loss),
            overAllLoss=str(new_overall_loss),
            tradingDaysCount=str(tradingDaysCount),
            profitableDaysCount=str(profitableDaysCount),
        )
    else:
        td.profitNLoss = str(cumulative_profit)
        td.maxProfit = str(new_max_profit)
        td.dailyLoss = str(new_daily_loss)
        td.overAllLoss = str(new_overall_loss)
        td.updatedAt = timezone.now()

        # --- Update day counts ---
        tradingDaysCount = TradingDays.objects.filter(userId=user, mt5Account=mt5Account).count()
        profitableDaysCount = TradingDays.objects.filter(
            userId=user, mt5Account=mt5Account, profitNLoss__gt="0"
        ).count()

        td.tradingDaysCount = str(tradingDaysCount)
        td.profitableDaysCount = str(profitableDaysCount)
        td.save(update_fields=["profitNLoss", "maxProfit", "dailyLoss", "overAllLoss", "tradingDaysCount", "profitableDaysCount", "updatedAt"])

    return tradingDaysCount, profitableDaysCount


# =========================================================
#  3️⃣ DISABLEMENT LOGIC
# =========================================================
def check_disable_condition(user, mt5Account, managerIndex, tradingDaysCount, profitableDaysCount):
    """
    Disables user & challenge if mathematically impossible to reach profitable target.
    """
    reqTrading = int(user.tradingDays or 0)
    reqProfitable = int(user.profitableDays or 0)

    remainingDays = max(reqTrading - tradingDaysCount, 0)
    remainingProfitable = max(reqProfitable - profitableDaysCount, 0)

    # --- If impossible to reach profitable targets ---
    if remainingDays < remainingProfitable:
        disable_url = f"{BASE_URL}/api/mt5/EnableProfileAccount"
        params = {"Manager_Index": managerIndex, "MT5Account": mt5Account, "Status": 0}
        headers = {"x-api-key": API_KEY}
        try:
            requests.get(disable_url, headers=headers, params=params, timeout=10)
        except Exception:
            pass

        user.mt5Account = None
        user.phase = 0
        user.accountType = None
        user.save(update_fields=["mt5Account", "phase", "accountType"])

        for ch in Challenge.objects.filter(userId=user, mt5Account=mt5Account):
            ch.status = "Closed"
            ch.reason = "Profitable target unreachable"
            ch.save()

        Transactions.objects.filter(userId=user, mt5Account=mt5Account).update(status="Closed")

        return True, {
            "message": "MT5 disabled: profitable day target mathematically unreachable",
            "tradingDaysCount": tradingDaysCount,
            "profitableDaysCount": profitableDaysCount,
        }

    return False, {}


# =========================================================
#  4️⃣ PHASE + PROFIT LOGIC WRAPPER
# =========================================================
def handle_phase_and_profit(user, data, managerIndex):
    """
    Handles phase upgrade, transaction update, and withdraw sync.
    """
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

    # --- Withdraw sync ---
    try:
        totalProfit = data["profitNLoss"] if data["profitNLoss"] > 0 else Decimal("0.00")
        withdraw = Withdraw.objects.filter(user=user).order_by("-createdAt").first()
        if withdraw:
            withdraw.totalProfit = totalProfit
            withdraw.leftProfit = totalProfit - withdraw.amount
            withdraw.updatedAt = timezone.now()
            withdraw.save(update_fields=["totalProfit", "leftProfit", "updatedAt"])
        else:
            Withdraw.objects.create(
                user=user,
                amount=Decimal("0.00"),
                totalProfit=totalProfit,
                leftProfit=totalProfit,
                status="pending",
            )
    except Exception as e:
        print(f"[Withdraw Sync Error] {e}")

    return {
        "newPhase": newPhase,
        "demoOrLive": demoOrLive,
        "new_mt5": new_mt5,
        "new_dep": new_dep,
        "phaseMessage": phaseMessage,
        "txn": txn,
        "mt5_disabled": mt5_disabled,
        "disable_reason": disable_reason,
    }


# =========================================================
#  5️⃣ MAIN CONTROLLER
# =========================================================
@transaction.atomic
def profitable_trading_days_core(user, managerIndex):
    data, status = fetch_mt5_data(user, managerIndex)
    if "error" in data:
        return data, status

    # --- Update Trading Days Counts ---
    tradingDaysCount, profitableDaysCount = update_trading_days(data)

    # --- Disablement Check ---
    disabled, disable_data = check_disable_condition(
        user, data["mt5Account"], managerIndex, tradingDaysCount, profitableDaysCount
    )
    if disabled:
        disable_data.update({"userId": user.id, "mt5Account": data["mt5Account"]})
        return disable_data, 200

    # --- Normal Update Flow ---
    phase_result = handle_phase_and_profit(user, data, managerIndex)

    response = {
        "message": phase_result["phaseMessage"],
        "userId": user.id,
        "mt5Account": data["mt5Account"],
        "profitNLoss %": f"{data['percent']} %",
        "phase": phase_result["newPhase"],
        "profitNLoss": str(data["profitNLoss"]),
        "unrealizedLoss": str(data["unrealized"]),
        "accountType": data["accountType"],
        "demoOrLive": phase_result["demoOrLive"],
        "tradingDaysCount": tradingDaysCount,
        "profitableDaysCount": profitableDaysCount,
    }

    if phase_result["new_mt5"]:
        response["newMT5Account"] = phase_result["new_mt5"]
    if phase_result["new_dep"]:
        response["newDepositId"] = phase_result["new_dep"]
    if phase_result["mt5_disabled"]:
        response["mt5_disabled_reason"] = phase_result["disable_reason"]

    return response, 200


# =========================================================
#  6️⃣ API ENDPOINT
# =========================================================
class ProfitablePhaseUpdate(APIView):
    def post(self, request):
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error": "missing x-api-key"}, status=400)
        if XAPI_KEY != API_KEY:
            return Response({"error": "invalid x-api-key"}, status=400)

        userId = request.data.get("userId")
        managerIndex = request.data.get("managerIndex")
        if not userId or managerIndex is None:
            return Response({"error": "userId, managerIndex required"}, status=400)

        try:
            user = User.objects.get(id=userId)
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=404)

        with transaction.atomic():
            resp, status = profitable_trading_days_core(user, managerIndex) 

        return Response(resp, status=status)
