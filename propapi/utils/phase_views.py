from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory
from django.conf import settings
from django.utils import timezone
from ..models import User, Deposit, Challenge, Transactions
from ..utils.deposit_views import AddDeposit
from ..models import AccountTypeLimits
import requests

BASE_URL = settings.BASE_URL

class PhaseUpdate(APIView):
    """
    Updates user MT5 account phase, losses, and account type.
    - Tracks highest daily loss of the day (resets automatically via cron)
    - Tracks peak overall loss (never resets)
    - Disables MT5 account if dailyLoss or overAllLoss limit is reached
    - Calls AddDeposit APIView internally when phase upgrades
    """

    def post(self, request):
        userId = request.data.get("userId")
        managerIndex = request.data.get("managerIndex")
        API_KEY = request.headers.get("x-api-key")

        if not userId or not managerIndex or not API_KEY:
            return Response({"error": "userId, managerIndex and x-api-key header are required"}, status=400)

        # --- FETCH USER ---
        try:
            user = User.objects.get(id=userId)
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=404)

        if not user.mt5Account:
            return Response({"error": "User does not have any MT5 account yet"}, status=404)
        mt5Account = user.mt5Account

        # --- FETCH MT5 ACCOUNT INFO ---
        url = f"{BASE_URL}/api/mt5/GetUserInfoByAccounts"
        payload = {"Manager_Index": int(managerIndex), "MT5Accounts": [int(mt5Account)]}
        headers = {"Content-Type": "application/json", "x-api-key": API_KEY}

        try:
            response = requests.post(url, json=payload, headers=headers, timeout=15)
            response.raise_for_status()
            external_data = response.json()
        except requests.exceptions.RequestException as e:
            return Response({"error": f"External API failed: {str(e)}"}, status=500)

        if not isinstance(external_data, list) or not external_data:
            return Response({"error": "Invalid or empty response from MT5 server"}, status=400)

        acc_info = external_data[0]

        # --- CALCULATIONS ---
        accountType = user.accountType
        profitNLoss = float(acc_info.get("Equity", 0)) - float(user.accountSize)
        balance = float(acc_info.get("Balance", 0))
        unrealized = float(acc_info.get("UnRealizedPL", 0))
        percent = (profitNLoss / float(user.accountSize)) * 100 if float(user.accountSize) > 0 else 0

        # --- ACCOUNT TYPE CONFIG ---
        if accountType == "Basic":
            maxProfit, overAllLossLimit, dailyLossLimit = 3, 8, 5
        elif accountType == "Silver":
            maxProfit, overAllLossLimit, dailyLossLimit = 4, 10, 5
        elif accountType == "Gold":
            maxProfit, overAllLossLimit, dailyLossLimit = None, 10, 5
        else:
            maxProfit, overAllLossLimit, dailyLossLimit = 3, 8, 5

        # --- PHASE DETERMINATION ---
        currentPhase = getattr(user, "phase", 0)
        newPhase = currentPhase
        phaseMessage = "No phase upgrade"

        if maxProfit is not None and percent >= maxProfit:
            if currentPhase == 0:
                newPhase = 1
                phaseMessage = f"Phase upgraded to 1 for reaching {maxProfit}% profit target."
            elif currentPhase == 1:
                newPhase = 2
                phaseMessage = f"Phase upgraded to 2 (live) for reaching {maxProfit}% profit target."

        new_mt5_account = None
        new_deposit_id = None

        # --- UPDATE USER PHASE ---
        if newPhase > currentPhase:
            user.phase = newPhase
            if newPhase == 2:
                user.accountType = "live"
            user.updatedAt = timezone.now()
            user.save()

            # --- CALL AddDeposit ---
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

                if add_deposit_response.status_code == 201:
                    phaseMessage += " | New MT5 account created successfully."
                    response_json = add_deposit_response.data.get("data", {})
                    new_mt5_account = response_json.get("mt5Account")
                    new_deposit_id = response_json.get("depositId")
                else:
                    phaseMessage += f" | AddDeposit failed: {add_deposit_response.data.get('error')}"

        # --- UPDATE CHALLENGES ---
        for ch in Challenge.objects.filter(userId=user, mt5Account=mt5Account):
            ch.demoOrLive= "demo" if newPhase < 2 else "live"
            ch.save()
            if newPhase > int(ch.phase or 0):
                ch.phase = newPhase
                ch.updatedAt = timezone.now()
                ch.save()

        # --- FETCH OR CREATE TRANSACTION ---
        txn, _ = Transactions.objects.get_or_create(
            userId=user, mt5Account=mt5Account,
            defaults={
                "phase": newPhase,
                "demoOrLive": "demo" if newPhase < 2 else "live",
                "overAllLoss": "0.0",
                "dailyLoss": "0.0",
                "dailyLossDate": timezone.localdate(),
            }
        )

        txn.accountType = accountType
        txn.deposit = user.depositBalance
        txn.accountSize=user.accountSize
        # --- AUTO RESET DAILY LOSS VIA CRON ---
        today = timezone.localdate()
        if txn.dailyLossDate != today:
            txn.dailyLoss = "0.0"
            txn.dailyLossDate = today
            txn.save(update_fields=["dailyLoss", "dailyLossDate"])

        # --- PEAK LOSS TRACKING & DISABLE LOGIC ---
        mt5_disabled = False
        disable_reason = ""

        if profitNLoss < 0:
            overAllLossPercent = abs((profitNLoss / float(user.accountSize)) * 100) if float(user.accountSize) > 0 else 0
            dailyLossPercent = abs((unrealized / float(user.accountSize)) * 100) if float(user.accountSize) > 0 else 0

            # Track peak daily loss
            if dailyLossPercent > float(txn.dailyLoss or 0.0):
                txn.dailyLoss = str(round(dailyLossPercent, 2))

            # Track peak overall loss (never resets)
            if overAllLossPercent > float(txn.overAllLoss or 0.0):
                txn.overAllLoss = str(round(overAllLossPercent, 2))

            # Disable MT5 if either limit exceeded
            if overAllLossPercent >= overAllLossLimit or dailyLossPercent >= dailyLossLimit:
                disable_url = f"{BASE_URL}/api/mt5/EnableProfileAccount"
                params = {"Manager_Index": managerIndex, "MT5Account": mt5Account, "Status": 0}
                headers = {"x-api-key": API_KEY}
                try:
                    requests.get(disable_url, headers=headers, params=params, timeout=10)
                    mt5_disabled = True
                    disable_reason = "MT5 account disabled due to "
                    if overAllLossPercent >= overAllLossLimit:
                        disable_reason += f"overall loss {overAllLossPercent}% "
                    if dailyLossPercent >= dailyLossLimit:
                        disable_reason += f"daily loss {dailyLossPercent}%"

                    # Nullify user & challenge credentials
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
                    disable_reason = "MT5 disable attempt failed but loss exceeded"
        else:
            txn.overAllLoss = txn.overAllLoss or "0.0"

        txn.updatedAt = timezone.now()
        txn.save()

        # --- RESPONSE ---
        if mt5_disabled:
            phaseMessage += f" | {disable_reason}"

        response_payload = {
            "message": phaseMessage if newPhase > currentPhase else "Phase, type, and losses updated successfully",
            "userId": userId,
            "mt5Account": mt5Account,
            "profitNLoss %": f"{round(percent, 2)} %",
            "phase": newPhase,
            "profitNLoss": profitNLoss,
            "unrealizedLoss": unrealized,
            "demoOrLive": txn.demoOrLive,
            "overAllLoss": txn.overAllLoss,
            "dailyLoss": txn.dailyLoss,
            "accountType": user.accountType,
        }

        if new_mt5_account and new_deposit_id:
            response_payload["newMT5Account"] = new_mt5_account
            response_payload["newDepositId"] = new_deposit_id

        return Response(response_payload, status=200)
