from rest_framework.views import APIView
from rest_framework.response import Response
from django.conf import settings
from django.utils import timezone
from ..models import User, Deposit, Challenge, Transactions
import requests

BASE_URL = settings.BASE_URL


class PhaseUpdate(APIView):
    """
    Updates phase, losses, and account type for a user's MT5 account.
    - Phase only moves forward
    - Updates overall and daily loss only if profit is negative
    - Resets losses to 0 if profit turns positive
    - Updates Transactions type: demo (phase 0) or live (phase > 0)
    """

    def post(self, request):
        # --- INPUT ---
        userId = request.data.get("userId")
        managerIndex = request.data.get("managerIndex")
        API_KEY = request.headers.get("x-api-key")

        # --- VALIDATE INPUT ---
        if not userId:
            return Response({"error": "userId is required"}, status=400)
        if not managerIndex:
            return Response({"error": "managerIndex is required"}, status=400)
        if not API_KEY:
            return Response({"error": "x-api-key header is required"}, status=400)

        # --- FETCH USER ---
        try:
            user = User.objects.get(id=userId)
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=404)

        # --- FETCH MT5 ACCOUNT ---
        if not user.mt5Account:
            return Response({"error": "User does not have any MT5 account yet"}, status=404)
        mt5Account = user.mt5Account

        # --- EXTERNAL API REQUEST ---
        url = f"{BASE_URL}/api/mt5/GetUserInfoByAccounts"
        payload = {
            "Manager_Index": int(managerIndex),
            "MT5Accounts": [int(mt5Account)]
        }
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
        profit = float(acc_info.get("Profit", 0))
        balance = float(acc_info.get("Balance", 0))
        unrealized = float(acc_info.get("UnRealizedPL", 0))
        percent = (profit / balance) * 100 if balance > 0 else 0

        # --- DETERMINE NEW PHASE ---
        if percent >= 10:
            new_phase = 4
        elif percent >= 8:
            new_phase = 3
        elif percent >= 5:
            new_phase = 2
        elif percent >= 3:
            new_phase = 1
        else:
            new_phase = 0

        updated_models = []

        # --- 1️⃣ Update User (phase forward only) ---
        if new_phase > getattr(user, "phase", 0):
            user.phase = new_phase
            user.updatedAt = timezone.now()
            user.save()
            updated_models.append("User")

        # --- 2️⃣ Update Challenge(s) ---
        challenges = Challenge.objects.filter(userId=user, mt5Account=mt5Account)
        for ch in challenges:
            if new_phase > int(ch.phase or 0):
                ch.phase = new_phase
                ch.updatedAt = timezone.now()
                ch.save()
        if challenges.exists():
            updated_models.append("Challenge")

        # --- 3️⃣ Update Deposit(s) ---
        deposits = Deposit.objects.filter(userId=user, mt5Account=mt5Account)
        for dep in deposits:
            if new_phase > int(getattr(dep, "phase", 0)):
                dep.phase = new_phase
                dep.updatedAt = timezone.now()
                dep.save()
        if deposits.exists():
            updated_models.append("Deposit")

        # --- 4️⃣ Update Transactions ---
        txn, created = Transactions.objects.get_or_create(
            userId=user,
            mt5Account=mt5Account,
            defaults={
                "phase": new_phase,
                "type": "demo" if new_phase == 0 else "live",
                "overAllLoss": "0.0",
                "dailyLoss": "0.0"
            }
        )

        # Phase forward only
        if new_phase > int(txn.phase or 0):
            txn.phase = new_phase
            txn.type = "demo" if new_phase == 0 else "live"
            txn.updatedAt = timezone.now()
            txn.save()
            updated_models.append("Transactions")

        # --- LOSS LOGIC ---
        if profit < 0:
            txn.overAllLoss = str(abs(profit))
            txn.dailyLoss = str(abs(unrealized)) if unrealized < 0 else "0.0"
        else:
            txn.overAllLoss = "0.0"
            txn.dailyLoss = "0.0"

        txn.updatedAt = timezone.now()
        txn.save()
        if "Transactions" not in updated_models:
            updated_models.append("Transactions")

        # --- RESPONSE ---
        return Response({
            "message": "Phase, type, and losses updated successfully",
            "userId": userId,
            "mt5Account": mt5Account,
            "profit %": f"{round(percent, 2)} %" ,
            "phase": new_phase,
            #"updated_models": list(set(updated_models)),
            "profit": profit,
            "unrealizedLoss": unrealized,
            "type": txn.type,
            "overAllLoss": txn.overAllLoss,
            "dailyLoss": txn.dailyLoss,
            "external_data": acc_info
        }, status=200)
 