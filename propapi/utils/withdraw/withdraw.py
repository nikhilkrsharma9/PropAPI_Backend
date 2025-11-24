from rest_framework.views import APIView
from rest_framework.response import Response
from django.utils import timezone
from django.conf import settings
from decimal import Decimal
from ...models import User, Withdraw, Challenge
from django.db import transaction
import requests

BASE_URL = settings.BASE_URL
EXTERNAL_KEY = settings.EXTERNAL_KEY
API_KEY = settings.API_KEY


# --------------------------------------------------------------------
# Helper: Withdraw money from MT5 server (with correct success check)
# --------------------------------------------------------------------
def mt5_withdraw(managerIndex, mt5Account, amount, comment="Withdraw"):
    url = f"{BASE_URL}/api/mt5/MakeWithdrawBalance"
    headers = {"x-api-key": EXTERNAL_KEY}

    params = {
        "Manager_Index": int(managerIndex),
        "MT5Account": int(mt5Account),
        "Amount": float(amount),
        "Comment": comment
    }

    try:
        resp = requests.get(url, params=params, headers=headers, timeout=15)

        # Ensure JSON parse
        try:
            data = resp.json()
        except:
            return False, "Invalid JSON response from MT5 Gateway"

        # ------------------------------------------------------------------
        # ✅ REAL SUCCESS MATCHING MT5 RESPONSE FORMAT
        # ------------------------------------------------------------------
        is_success = (
            str(data.get("status")).lower() == "success" or
            data.get("error") is False or
            data.get("Result") is True or
            data.get("success") is True  # fallback if exists
        )

        if resp.status_code == 200 and is_success:
            return True, data

        return False, data

    except Exception as e:
        return False, str(e)



# --------------------------------------------------------------------
# Main Withdraw API
# --------------------------------------------------------------------
class WithdrawProfit(APIView):
    """
    Allows a user to withdraw from their available profit for a specific challenge.
    """

    def post(self, request):
        try:
            # --- API Key Validation ---
            XAPI_KEY = request.headers.get("x-api-key")
            if not XAPI_KEY:
                return Response({"error": "missing x-api-key"}, status=400)
            if XAPI_KEY != API_KEY:
                return Response({"error": "invalid x-api-key"}, status=400)

            # Required fields
            userId = request.data.get("userId")
            challengeId = request.data.get("challengeId")
            amount = request.data.get("amount")
            method = request.data.get("method", "bank")
            managerIndex = request.data.get("managerIndex")

            if not userId or not challengeId or not amount:
                return Response({"error": "userId, challengeId, and amount are required"}, status=400)

            if not managerIndex:
                return Response({"error": "managerIndex is required"}, status=400)

            # Fetch user
            user = User.objects.filter(id=userId).first()
            if not user:
                return Response({"error": "User not found"}, status=404)

            # Fetch challenge
            challenge = Challenge.objects.filter(id=challengeId, userId=user).first()
            if not challenge:
                return Response({"error": "Challenge not found for this user"}, status=404)
            
            # ----------------------------------------------------------
            # 🚫 BLOCK WITHDRAW IF CONSISTENCY BROKEN
            # ----------------------------------------------------------
            if getattr(challenge, "consistencyRequiredTF", False):
                if getattr(challenge, "consistencyBroken", False):
                    return Response({
                        "error": "Consistency rule violated. Withdrawals are permanently disabled for this challenge."
                    }, status=400)

            # Only LIVE accounts can withdraw
            if (challenge.demoOrLive or "").lower() != "live":
                return Response({"error": "Withdrawals allowed only for live accounts"}, status=400)

            # Validate amount
            amount = Decimal(str(amount))
            if amount <= 0:
                return Response({"error": "Amount must be greater than 0"}, status=400)

            # Get latest withdraw record
            withdraw_obj = Withdraw.objects.filter(user=user, challengeId=challenge).order_by('-createdAt').first()
            if not withdraw_obj:
                return Response({"error": "No profit record found for this challenge"}, status=400)

            if withdraw_obj.leftProfit < amount:
                return Response({"error": "Insufficient profit to withdraw"}, status=400)

            # ----------------------------------------------------------------------
            # 🔥 STEP 1 — FIRST withdraw from MT5 server
            # ----------------------------------------------------------------------
            success, mt5_response = mt5_withdraw(
                managerIndex=managerIndex,
                mt5Account=challenge.mt5Account,
                amount=amount,
                comment="Profit Withdrawal"
            )

            if not success:
                return Response({
                    "error": "MT5 withdrawal failed",
                    "details": mt5_response
                }, status=400)

            # ----------------------------------------------------------------------
            # 🔥 STEP 2 — Only after MT5 success update the DB
            # ----------------------------------------------------------------------
            new_left = withdraw_obj.leftProfit - amount

            withdraw_record = Withdraw.objects.create(
                user=user,
                challengeId=challenge,
                amount=amount,
                totalProfit=withdraw_obj.totalProfit,
                leftProfit=new_left,
                status='completed',
                method=method,
                createdAt=timezone.now()
            )

            withdraw_obj.leftProfit = new_left
            withdraw_obj.updatedAt = timezone.now()
            withdraw_obj.save(update_fields=["leftProfit", "updatedAt"])

            # ----------------------------------------------------------------------
            # Response
            # ----------------------------------------------------------------------
            return Response({
                "message": "Withdrawal successful",
                "userId": user.id,
                "challengeId": challenge.id,
                "amount": str(amount),
                "method": method,
                "totalProfit": str(withdraw_record.totalProfit),
                "leftProfit": str(new_left),
                "status": withdraw_record.status,
                "withdrawId": withdraw_record.id,
                "mt5Response": mt5_response
            }, status=201)

        except Exception as e:
            return Response({"error": str(e)}, status=500)
