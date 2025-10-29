# views/phase_update.py

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory
from django.conf import settings
from django.utils import timezone
from django.db import transaction
from decimal import Decimal, getcontext
from ..models import User, Deposit, Challenge, Transactions, AccountTypeLimits, TradingDays
from ..utils.deposit_views import AddDeposit
import requests

getcontext().prec = 10
BASE_URL = settings.BASE_URL


def phase_helper(user, managerIndex, API_KEY, incoming_request=None):
    if not user:
        return {"error": "User is required"}, 400
    if managerIndex is None or API_KEY is None:
        return {"error": "managerIndex and x-api-key are required"}, 400
    if not user.mt5Account:
        return {"error": "User does not have any MT5 account yet"}, 404

    mt5Account = user.mt5Account
    url = f"{BASE_URL}/api/mt5/GetUserInfoByAccounts"
    payload = {"Manager_Index": int(managerIndex), "MT5Accounts": [int(mt5Account)]}
    headers = {"Content-Type": "application/json", "x-api-key": API_KEY}

    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=15)
        resp.raise_for_status()
        external_data = resp.json()
    except requests.exceptions.RequestException as e:
        return {"error": f"External API failed: {str(e)}"}, 500

    if not isinstance(external_data, list) or not external_data:
        return {"error": "Invalid or empty response from MT5 server"}, 400

    acc_info = external_data[0]
    account_size = Decimal(str(user.accountSize or 0))
    balance = Decimal(str(acc_info.get("Balance", 0)))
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

    def _safe_limit(val):
        return Decimal("Infinity") if val is None else Decimal(str(val))

    if limits_obj:
        maxProfit = _safe_limit(limits_obj.maxProfit)
        overAllLossLimit = _safe_limit(limits_obj.overAllLossLimit)
        dailyLossLimit = _safe_limit(limits_obj.dailyLossLimit)
    else:
        maxProfit, overAllLossLimit, dailyLossLimit = Decimal("Infinity"), Decimal("5"), Decimal("8")

    demoOrLive = "demo" if currentPhase < 3 else "live"
    newPhase, phaseMessage = currentPhase, "No phase upgrade"
    new_mt5_account, new_deposit_id = None, None

    if maxProfit != Decimal("Infinity") and percent >= maxProfit:
        if currentPhase == 1:
            newPhase, phaseMessage = 2, f"Phase upgraded to 2 for reaching {maxProfit}% target."
        elif currentPhase == 2:
            newPhase, phaseMessage = 3, f"Phase upgraded to 3 for reaching {maxProfit}% target."

    if (
        (accountType_normalized == "Gold" and newPhase >= 1)
        or (accountType_normalized == "Basic" and newPhase >= 2)
        or (accountType_normalized == "Silver" and newPhase >= 3)
    ):
        demoOrLive = "live"
    else:
        demoOrLive = "demo"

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
            new_request = factory.post("/prop/AddDeposit/", deposit_data, format='json')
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
            else:
                phaseMessage += " | AddDeposit failed."

    for ch in Challenge.objects.filter(userId=user, mt5Account=mt5Account):
        ch.demoOrLive = demoOrLive
        if newPhase > int(ch.phase or 0):
            ch.phase = newPhase
        ch.updatedAt = timezone.now()
        ch.save()

    txn, _ = Transactions.objects.get_or_create(
        userId=user, mt5Account=mt5Account,
        defaults={
            "phase": newPhase,
            "demoOrLive": demoOrLive,
            "overAllLoss": "0.0",
            "dailyLoss": "0.0",
            "dailyLossDate": timezone.localdate(),
        }
    )

    txn.phase = newPhase
    txn.demoOrLive = demoOrLive
    txn.accountType = accountType_normalized
    txn.deposit = user.deposit
    txn.accountSize = user.accountSize

    today = timezone.localdate()
    if txn.dailyLossDate != today:
        txn.dailyLoss = "0.0"
        txn.dailyLossDate = today
        txn.save(update_fields=["dailyLoss", "dailyLossDate"])

    mt5_disabled, disable_reason = False, ""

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
            params = {"Manager_Index": managerIndex, "MT5Account": mt5Account, "Status": 0}
            headers = {"x-api-key": API_KEY}
            try:
                requests.get(disable_url, headers=headers, params=params, timeout=10)
                mt5_disabled = True
                disable_reason = "MT5 disabled due to "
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

                for ch in Challenge.objects.filter(userId=user, mt5Account=mt5Account):
                    ch.mt5Account = None
                    ch.masterPassword = None
                    ch.investorPassword = None
                    ch.accountType = None
                    ch.phase = 0
                    ch.save()
            except Exception:
                mt5_disabled = True
                disable_reason = "MT5 disable failed but loss exceeded"

    txn.updatedAt = timezone.now()
    txn.save()

    # --- SAVE PEAK TRADING DAY DATA ---
    try:
        latest_challenge = Challenge.objects.filter(userId=user).order_by("-createdAt").first()
        today = timezone.localdate()

        existing_day = TradingDays.objects.filter(
            userId=user, challengeId=latest_challenge, date__date=today
        ).first()

        if existing_day:
            if Decimal(str(profitNLoss)) > Decimal(existing_day.profitNLoss or "0"):
                existing_day.profitNLoss = str(profitNLoss)
            if Decimal(str(percent)) > Decimal(existing_day.maxProfit or "0"):
                existing_day.maxProfit = str(percent)
            if Decimal(str(txn.dailyLoss)) > Decimal(existing_day.dailyLoss or "0"):
                existing_day.dailyLoss = txn.dailyLoss
            if Decimal(str(txn.overAllLoss)) > Decimal(existing_day.overAllLoss or "0"):
                existing_day.overAllLoss = txn.overAllLoss
            existing_day.updatedAt = timezone.now()
            existing_day.save()
        else:
            TradingDays.objects.create(
                userId=user,
                challengeId=latest_challenge,
                mt5Account=mt5Account,
                accountType=user.accountType or "",
                accountSize=str(user.accountSize or "0"),
                deposit=str(user.deposit or "0"),
                profitNLoss=str(profitNLoss),
                maxProfit=str(percent),
                dailyLoss=txn.dailyLoss,
                overAllLoss=txn.overAllLoss,
                date=timezone.now(),
            )
    except Exception as e:
        print(f"[TradingDays Save Error] {e}")

    if mt5_disabled:
        phaseMessage += f" | {disable_reason}"

    response_payload = {
        "message": phaseMessage if newPhase > currentPhase else "Phase, type, and losses updated successfully",
        "userId": user.id,
        "mt5Account": mt5Account,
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

        payload, status = phase_helper(user, managerIndex, API_KEY, incoming_request=request)
        return Response(payload, status=status)
