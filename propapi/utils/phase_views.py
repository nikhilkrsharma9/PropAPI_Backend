from rest_framework.views import APIView
from rest_framework.response import Response
from django.conf import settings
from django.utils import timezone
from ..models import User, Deposit, Transactions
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

        # --- FETCH ALL MT5 ACCOUNTS FROM DEPOSIT ---
        mt5Accounts = list(
            Deposit.objects.filter(userId=user)
            .values_list("mt5Account", flat=True)
            .exclude(mt5Account__isnull=True)
            .exclude(mt5Account__exact="")
            .distinct()
        )
        if not mt5Accounts:
            return Response({"error": "No MT5 accounts found for this user"}, status=404)

        # --- CALL EXTERNAL API ---
        url = BASE_URL + "/api/mt5/GetUserInfoByAccounts"
        payload = {
            "Manager_Index": int(managerIndex),
            "MT5Accounts": [int(a) for a in mt5Accounts]
        }
        headers = {
            "Content-Type": "application/json",
            "x-api-key": API_KEY
        }

        try:
            response = requests.post(url, json=payload, headers=headers, timeout=15)
            response.raise_for_status()
            external_data = response.json()
        except requests.exceptions.RequestException as e:
            return Response({"error": f"API Request Failed: {str(e)}"}, status=500)

        # --- PHASE LOGIC ---
        updated_accounts = []
        for acc in external_data:
            mt5Account = str(acc.get("MT5Account"))
            profit = acc.get("Profit", 0)
            balance = acc.get("Balance", 0)

            if not mt5Account:
                continue

            # Find all deposits for this MT5 account
            deposits = Deposit.objects.filter(userId=user, mt5Account=mt5Account)
            if not deposits.exists():
                continue

            # Calculate profit percentage
            percent = (float(profit) / float(balance)) * 100 if float(balance) > 0 else 0

            # Determine new phase based on your thresholds
            if percent >= 10:
                new_phase = "phase4"
            elif percent >= 8:
                new_phase = "phase3"
            elif percent >= 5:
                new_phase = "phase2"
            elif percent >= 3:
                new_phase = "phase1"
            else:
                new_phase = "phase0"

            # Update deposits and Transactions table
            for dep in deposits:
                old_phase = getattr(dep, "phase", "phase0")
                if old_phase != new_phase:
                    dep.phase = new_phase
                    dep.updatedAt = timezone.now()
                    dep.save()

            # Update Transactions table
            tansactions_obj, _ = Transactions.objects.get_or_create(
                userId=user,
                mt5Account=mt5Account,
                defaults={"phase": new_phase, "type": "demo"}
            )
            if tansactions_obj.phase != new_phase:
                tansactions_obj.phase = new_phase
                tansactions_obj.updatedAt = timezone.now()
                tansactions_obj.save()

            updated_accounts.append({
                "mt5Account": mt5Account,
                "profit %": round(percent, 2),
                "Phase": new_phase
            })

        # --- RESPONSE ---
        return Response({
            "message": f"Total {len(updated_accounts)}  MT5 accounts fetched and phases updated",
            "userId": userId,
            "managerIndex": managerIndex,
            #"mt5Accounts": mt5Accounts,
            "updated": updated_accounts,
            #"externalResponse": external_data
        }, status=200)
