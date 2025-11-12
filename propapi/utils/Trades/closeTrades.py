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
    Fetch open trades for all MT5 accounts of a specific challenge.
    Returns the response directly from the external MT5 gateway.
    """

    def post(self, request):
        # ✅ Validate internal API key
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error": "missing x-api-key"}, status=400)
        if XAPI_KEY != API_KEY:
            return Response({"error": "invalid x-api-key"}, status=400)

        userId = request.data.get("userId")
        challengeId = request.data.get("challengeId")
        managerIndex = request.data.get("managerIndex")

        if not userId or not challengeId or managerIndex is None:
            return Response(
                {"error": "userId, challengeId, and managerIndex required"}, status=400
            )

        # ✅ Get User
        try:
            user = User.objects.get(id=userId)
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=404)

        # ✅ Get Challenge
        try:
            challenge = Challenge.objects.get(id=challengeId, userId=user)
        except Challenge.DoesNotExist:
            return Response(
                {"error": "Challenge not found for this user"}, status=404
            )

        # ✅ Get MT5 accounts from Transactions
        transactions = Transactions.objects.filter(
            userId=user,
            challengeId=challenge,
            mt5Account__isnull=False
        ).exclude(mt5Account="").values_list("mt5Account", flat=True).distinct()

        mt5_accounts = [int(acc) for acc in transactions if acc.isdigit()]
        if not mt5_accounts:
            return Response({"message": "No MT5 accounts found for this challenge."}, status=200)

        # ✅ Time Range (optional — in case MT5 API uses it)
        start_time = challenge.createdAt.strftime("%Y-%m-%d %H:%M:%S")
        end_time = timezone.now().strftime("%Y-%m-%d %H:%M:%S")

        # ✅ Payload — match external API exactly
        payload = {
            "Manager_Index": str(managerIndex),
            "accounts": mt5_accounts,
            "StartTime": start_time,
            "EndTime": end_time
        }

        headers = {
            "Content-Type": "application/json",
            "x-api-key": EXTERNAL_KEY
        }

        url = f"{BASE_URL}/api/mt5/GetCloseTradeByAccounts"

        # ✅ Call External API
        try:
            resp = requests.post(url, json=payload, headers=headers, timeout=25)
            resp.raise_for_status()
            trades_data = resp.json()
        except requests.exceptions.RequestException as e:
            return Response({"error": f"External API call failed: {str(e)}"}, status=500)

        # ✅ Return the raw external response
        return Response(trades_data, status=200)
