from rest_framework.views import APIView
from rest_framework.response import Response
from django.utils import timezone
from django.conf import settings
from ...models import User, Challenge, Transactions
import requests

BASE_URL = settings.BASE_URL
EXTERNAL_KEY = settings.EXTERNAL_KEY
API_KEY = settings.API_KEY


class CloseTrades(APIView):
    """
    Fetch closed trades for all MT5 accounts of a specific challenge.
    Returns the response directly from the external MT5 gateway.
    """

    def post(self, request):
        # Validate internal API key
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error": "missing x-api-key"}, status=400)
        if XAPI_KEY != API_KEY:
            return Response({"error": "invalid x-api-key"}, status=400)

        # Request params
        userId = request.data.get("userId")
        challengeId = request.data.get("challengeId")
        managerIndex = request.data.get("managerIndex")

        if not userId or not challengeId or managerIndex is None:
            return Response(
                {"error": "userId, challengeId, and managerIndex required"},
                status=400
            )

        # Get User
        try:
            user = User.objects.get(id=userId)
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=404)

        # Get Challenge
        try:
            challenge = Challenge.objects.get(id=challengeId, userId=user)
        except Challenge.DoesNotExist:
            return Response({"error": "Challenge not found for this user"}, status=404)

        # Get MT5 accounts from Transactions
        transactions = Transactions.objects.filter(
            userId=user,
            challengeId=challenge,
            mt5Account__isnull=False
        ).exclude(mt5Account="").values_list("mt5Account", flat=True).distinct()

        # CLEAN + VALIDATE ACCOUNTS (IMPORTANT)
        mt5_accounts = []
        for acc in transactions:
            try:
                acc_str = str(acc).strip()
                acc_int = int(acc_str)

                # Accept MT5 accounts only 5–10 digits
                if 10000 <= acc_int <= 9999999999:
                    mt5_accounts.append(acc_int)
                else:
                    print("❌ Ignored invalid MT5 account (range):", acc)
            except:
                print("❌ Ignored invalid MT5 account (format):", acc)

        if not mt5_accounts:
            return Response({"message": "No valid MT5 accounts found."}, status=200)

        # Use same time structure as your working script
        start_time = "2024-01-01 00:00:00"
        end_time = (timezone.now() + timezone.timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")

        # Correct payload based on external API requirement
        payload = {
            "Manager_Index": str(managerIndex),
            "MT5Accounts": mt5_accounts,
            "StartTime": start_time,
            "EndTime": end_time
        }

        print("\n===== DEBUG PAYLOAD SENT TO EXTERNAL API =====")
        print(payload)
        print("===============================================\n")

        headers = {
            "Content-Type": "application/json",
            "x-api-key": EXTERNAL_KEY
        }

        url = f"{BASE_URL}/api/mt5/GetCloseTradeByAccounts"

        # Call External API
        try:
            resp = requests.post(url, json=payload, headers=headers, timeout=25)
            print("External Response:", resp.text)

            resp.raise_for_status()
            return Response(resp.json(), status=200)
        except Exception as e:
            return Response({"error": f"External API call failed: {str(e)}"}, status=500)
