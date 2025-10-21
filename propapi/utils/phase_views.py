from rest_framework.views import APIView
from rest_framework.response import Response
from django.conf import settings
from django.utils import timezone
from ..models import User, Deposit, Challenge, Transactions
import requests


BASE_URL = settings.BASE_URL


class PhaseUpdate(APIView):
    def post(self, request):
        # --- INPUT ---
        userId = request.data.get("userId")
        managerIndex = request.data.get("managerIndex")
        API_KEY = request.headers.get("x-api-key")

        if not userId:
            return Response({"error": "userId is required"}, status=400)
        if not managerIndex:
            return Response({"error": "managerIndex is required"}, status=400)
        if not API_KEY:
            return Response({"error": "x-api-key header is required"}, status=400)

        # --- VALIDATE USER ---
        try:
            user = User.objects.get(id=userId)
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=404)

        # --- FETCH MT5 ACCOUNT FROM USER MODEL ---
        if not user.mt5Account:
            return Response({"error": "User does not have any MT5 account yet"}, status=404)

        mt5Account = user.mt5Account

        # --- PREPARE API REQUEST ---
        url = BASE_URL + "/api/mt5/GetUserInfoByAccounts"
        payload = {
            "Manager_Index": int(managerIndex),
            "MT5Accounts": [int(mt5Account)]
        }
        headers = {
            "Content-Type": "application/json",
            "x-api-key": API_KEY
        }

        # --- CALL EXTERNAL API ---
        try:
            response = requests.post(url, json=payload, headers=headers, timeout=15)
            response.raise_for_status()
            external_data = response.json()
        except requests.exceptions.RequestException as e:
            return Response({"error": f"External API failed: {str(e)}"}, status=500)

        if not isinstance(external_data, list) or not external_data:
            return Response({"error": "Invalid or empty response from MT5 server"}, status=400)

        acc_info = external_data[0]  # single account
        profit = float(acc_info.get("Profit", 0))
        balance = float(acc_info.get("Balance", 0))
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

        # --- UPDATE ALL MODELS ---
        updated_models = []

        # 1️⃣ User
        old_phase = getattr(user, "phase", "phase0")
        if str(old_phase) != new_phase:
            user.phase = new_phase
            user.updatedAt = timezone.now()
            user.save()
            updated_models.append("User")

        # 2️⃣ Challenge(s)
        challenges = Challenge.objects.filter(userId=user, mt5Account=mt5Account)
        for ch in challenges:
            if ch.phase != new_phase:
                ch.phase = new_phase
                ch.updatedAt = timezone.now()
                ch.save()
        if challenges.exists():
            updated_models.append("Challenge")

        # 3️⃣ Deposit(s)
        deposits = Deposit.objects.filter(userId=user, mt5Account=mt5Account)
        for dep in deposits:
            if getattr(dep, "phase", "phase0") != new_phase:
                dep.phase = new_phase
                dep.updatedAt = timezone.now()
                dep.save()
        if deposits.exists():
            updated_models.append("Deposit")

        # 4️⃣ Transactions
        txn, created = Transactions.objects.get_or_create(
            userId=user,
            mt5Account=mt5Account,
            defaults={"phase": new_phase, "type": "demo"}
        )
        if txn.phase != new_phase:
            txn.phase = new_phase
            txn.updatedAt = timezone.now()
            txn.save()
        updated_models.append("Transactions")

        # --- RESPONSE ---
        return Response({
            "message": "Phase updated successfully",
            "userId": userId,
            "mt5Account": mt5Account,
            "profit %": round(percent, 2),
            "new_phase": new_phase,
            "updated_models": list(set(updated_models)),
            "external_data": acc_info
        }, status=200)
