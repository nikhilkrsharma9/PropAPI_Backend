from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory
from django.conf import settings
from django.utils import timezone
from django.db import transaction
from decimal import Decimal, getcontext
from ...models import User, Deposit, Challenge, Transactions, AccountTypeLimits, Withdraw
from ..deposits.deposit_views import AddDeposit
import requests
import time

getcontext().prec = 10
BASE_URL = settings.BASE_URL
EXTERNAL_KEY = settings.EXTERNAL_KEY
API_KEY = settings.API_KEY


# =====================================================
# 1️⃣ MT5 DATA FETCH (Supports Batch + Retries)
# =====================================================
def _fetch_mt5_data_batch(managerIndex, API_KEY, accounts):
    url = f"{BASE_URL}/api/mt5/GetUserInfoByAccounts"
    headers = {"Content-Type": "application/json", "x-api-key": EXTERNAL_KEY}
    payload = {"Manager_Index": int(managerIndex), "MT5Accounts": [int(a) for a in accounts]}

    for attempt in range(3):
        try:
            resp = requests.post(url, json=payload, headers=headers, timeout=15)
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, list) and data:
                    result_map = {}
                    for acc in data:
                        acc_id = (
                            acc.get("Login")
                            or acc.get("login")
                            or acc.get("MT5Account")
                            or acc.get("Account")
                            or acc.get("LoginId")
                            or acc.get("LoginNumber")
                        )
                        if acc_id:
                            result_map[int(acc_id)] = acc
                    return result_map
                else:
                    return {}
            elif resp.status_code in (429, 500, 502, 503, 504):
                time.sleep(1 * (2 ** attempt))
                continue
            else:
                break
        except requests.exceptions.RequestException:
            time.sleep(1 * (2 ** attempt))
    return {}


# =====================================================
# 2️⃣ PHASE UPGRADE HELPER
# =====================================================
def _handle_phase_upgrade(user, managerIndex, API_KEY, percent, currentPhase):
    accountType = user.accountType or "Basic"
    accountType_normalized = accountType.strip().capitalize()
    limits_obj = AccountTypeLimits.objects.filter(
        accountType__iexact=accountType_normalized, phase=currentPhase
    ).first()
    next_limits_obj = AccountTypeLimits.objects.filter(
        accountType__iexact=accountType_normalized, phase=currentPhase + 1
    ).first()

    def _safe_limit(val):
        return Decimal("Infinity") if val is None else Decimal(str(val))

    if limits_obj:
        maxProfit = _safe_limit(limits_obj.maxProfit)
        demoOrLive = (limits_obj.demoOrLive or "demo").lower()
    else:
        maxProfit = Decimal("Infinity")
        demoOrLive = "demo"

    newPhase = currentPhase
    phaseMessage = "No phase upgrade"
    new_mt5_account, new_deposit_id = None, None

    if maxProfit != Decimal("Infinity") and percent >= maxProfit and next_limits_obj:
        newPhase = currentPhase + 1
        phaseMessage = f"Phase upgraded to {newPhase} for reaching {maxProfit}% profit target."
        demoOrLive = (next_limits_obj.demoOrLive or demoOrLive).lower()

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
                phaseMessage += " | New MT5 account created successfully."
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
            else:
                err = getattr(add_deposit_response, "data", str(add_deposit_response))
                phaseMessage += f" | AddDeposit failed: {err}"

    return newPhase, demoOrLive, phaseMessage, new_mt5_account, new_deposit_id


# =====================================================
# 3️⃣ LOSS MONITOR + DISABLE
# =====================================================
def _monitor_and_disable_losses(user, managerIndex, API_KEY, txn, profitNLoss, unrealized, account_size,
                               overAllLossLimit, dailyLossLimit):
    mt5_disabled = False
    disable_reason = ""

    if profitNLoss < 0:
        overAllLossPercent = (abs(profitNLoss / account_size) * 100).quantize(Decimal("0.01")) if account_size > 0 else Decimal("0.00")
        dailyLossPercent = (abs(unrealized / account_size) * 100).quantize(Decimal("0.01")) if account_size > 0 else Decimal("0.00")

        if dailyLossPercent > Decimal(txn.dailyLoss or "0"):
            txn.dailyLoss = str(dailyLossPercent)
        if overAllLossPercent > Decimal(txn.overAllLoss or "0"):
            txn.overAllLoss = str(overAllLossPercent)

        over_limit_hit = overAllLossLimit != Decimal("Infinity") and overAllLossPercent >= overAllLossLimit
        daily_limit_hit = dailyLossLimit != Decimal("Infinity") and dailyLossPercent >= dailyLossLimit

        if over_limit_hit or daily_limit_hit:
            disable_url = f"{BASE_URL}/api/mt5/EnableProfileAccount"
            params = {"Manager_Index": managerIndex, "MT5Account": user.mt5Account, "Status": 0}
            headers = {"x-api-key": API_KEY}

            try:
                resp = requests.get(disable_url, headers=headers, params=params, timeout=10)
                if resp.status_code == 200:
                    mt5_disabled = True
                    disable_reason = "MT5 account disabled due to "
                    if over_limit_hit:
                        disable_reason += f"overall loss {overAllLossPercent}% "
                    if daily_limit_hit:
                        disable_reason += f"daily loss {dailyLossPercent}%"

                    user.mt5Account = None
                    user.investorPassword = None
                    user.masterPassword = None
                    user.accountType = None
                    user.phase = 0
                    user.save()

                    Challenge.objects.filter(userId=user).update(
                        reason="Daily Loss Reached",
                        status="Closed",
                        updatedAt=timezone.now(),
                    )

                    txn.status = "Closed"
                    txn.updatedAt = timezone.now()
                    txn.save()
                else:
                    disable_reason = f"MT5 disable API responded with {resp.status_code}"
            except Exception as e:
                disable_reason = f"MT5 disable attempt failed: {str(e)}"
                mt5_disabled = True

    return mt5_disabled, disable_reason


# =====================================================
# 4️⃣ MAIN PHASE HELPER
# =====================================================
def phase_helper(user, managerIndex, API_KEY, incoming_request=None):
    if not user:
        return {"error": "User is required"}, 400
    if managerIndex is None or API_KEY is None:
        return {"error": "managerIndex and x-api-key are required"}, 400
    if not user.mt5Account:
        return {"error": "User does not have any MT5 account yet"}, 404

    mt5_data_map = _fetch_mt5_data_batch(managerIndex, API_KEY, [user.mt5Account])
    if not mt5_data_map or int(user.mt5Account) not in mt5_data_map:
        return {"error": "Invalid or empty response from MT5 server"}, 400

    acc_info = mt5_data_map[int(user.mt5Account)]
    account_size = Decimal(str(user.accountSize or 0))
    equity = Decimal(str(acc_info.get("Equity", 0)))
    unrealized = Decimal(str(acc_info.get("UnRealizedPL", 0)))
    profitNLoss = equity - account_size
    percent = (profitNLoss / account_size * 100).quantize(Decimal("0.01")) if account_size > 0 else Decimal("0.00")

    accountType = user.accountType or "Basic"
    accountType_normalized = accountType.strip().capitalize()
    currentPhase = getattr(user, "phase", 1) or 1

    limits_obj = AccountTypeLimits.objects.filter(
        accountType__iexact=accountType_normalized, phase=currentPhase
    ).first()
    overAllLossLimit = Decimal(str(limits_obj.overAllLossLimit or 5)) if limits_obj else Decimal("5")
    dailyLossLimit = Decimal(str(limits_obj.dailyLossLimit or 8)) if limits_obj else Decimal("8")

    newPhase, demoOrLive, phaseMessage, new_mt5_account, new_deposit_id = _handle_phase_upgrade(
        user, managerIndex, API_KEY, percent, currentPhase
    )

    for ch in Challenge.objects.filter(userId=user, mt5Account=user.mt5Account):
        ch.demoOrLive = demoOrLive
        if newPhase > int(ch.phase or 0):
            ch.phase = newPhase
        ch.updatedAt = timezone.now()
        ch.save()

    txn, _ = Transactions.objects.get_or_create(
        userId=user,
        mt5Account=user.mt5Account,
        defaults={"phase": newPhase, "demoOrLive": demoOrLive, "overAllLoss": "0.0", "dailyLoss": "0.0", "dailyLossDate": timezone.localdate()},
    )
    txn.phase = newPhase
    txn.demoOrLive = demoOrLive
    txn.accountType = user.accountType
    txn.deposit = user.deposit
    txn.accountSize = user.accountSize
    txn.save()

    mt5_disabled, disable_reason = _monitor_and_disable_losses(
        user, managerIndex, API_KEY, txn, profitNLoss, unrealized, account_size, overAllLossLimit, dailyLossLimit
    )
    if mt5_disabled:
        phaseMessage += f" | {disable_reason}"

    # =====================================================
    # 🔹 Withdraw Profit Auto Update
    # =====================================================
    try:
        totalProfit = profitNLoss if profitNLoss > 0 else Decimal('0.00')
        withdraw_obj = Withdraw.objects.filter(user=user).order_by('-createdAt').first()
        if withdraw_obj:
            withdraw_obj.totalProfit = totalProfit
            withdraw_obj.leftProfit = totalProfit - withdraw_obj.amount
            withdraw_obj.updatedAt = timezone.now()
            withdraw_obj.save()
        else:
            Withdraw.objects.create(
                user=user,
                amount=Decimal('0.00'),
                totalProfit=totalProfit,
                leftProfit=totalProfit,
                status='pending',
            )
    except Exception as e:
        print(f"[Withdraw Update Error] {e}")

    # =====================================================
    # Response
    # =====================================================
    response_payload = {
        "message": phaseMessage if newPhase > currentPhase else "Phase, type, and losses updated successfully",
        "userId": user.id,
        "mt5Account": user.mt5Account,
        "profitNLoss %": f"{percent} %",
        "phase": newPhase,
        "profitNLoss": str(profitNLoss),
        "unrealizedLoss": str(unrealized),
        "demoOrLive": demoOrLive,
        "overAllLoss": txn.overAllLoss,
        "dailyLoss": txn.dailyLoss,
        "accountType": user.accountType,
    }
    if new_mt5_account:
        response_payload["newMT5Account"] = new_mt5_account
    if new_deposit_id:
        response_payload["newDepositId"] = new_deposit_id

    return response_payload, 200


# =====================================================
# 5️⃣ CLASS VIEW
# =====================================================
class PhaseUpdate(APIView):
    def post(self, request):
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error":"missing x-api-key"},status=400)
        if not XAPI_KEY==API_KEY:
            return Response({"error":"invalid x-api-key"},status=400)
        
        userId = request.data.get("userId")
        managerIndex = request.data.get("managerIndex")
        if not userId or managerIndex is None or API_KEY is None:
            return Response({"error": "userId, managerIndex, and x-api-key required"}, status=400)
        try:
            user = User.objects.get(id=userId)
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=404)

        payload, status = phase_helper(user, managerIndex, API_KEY, incoming_request=request)
        return Response(payload, status=status)
