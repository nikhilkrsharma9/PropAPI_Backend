from rest_framework.views import APIView
from rest_framework.response import Response
from django.utils import timezone
from django.conf import settings
from django.db import transaction
from decimal import Decimal
from ...models import User, Challenge, Transactions
import requests
import datetime

BASE_URL = settings.BASE_URL
EXTERNAL_KEY = settings.EXTERNAL_KEY
API_KEY = settings.API_KEY


class CloseTrades(APIView):
    """
    Fetch closed trades for all MT5 accounts of a specific challenge.
    Uses challenge.createdAt as StartTime and current time as EndTime.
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
            return Response({"error": "userId, challengeId, and managerIndex required"}, status=400)

        # ✅ Get User
        try:
            user = User.objects.get(id=userId)
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=404)

        # ✅ Get Challenge
        try:
            challenge = Challenge.objects.get(id=challengeId, userId=user)
        except Challenge.DoesNotExist:
            return Response({"error": "Challenge not found for this user"}, status=404)

        # ✅ Get MT5 accounts from Transactions linked to this challenge
        transactions = Transactions.objects.filter(
            userId=user,
            challengeId=challenge,
            mt5Account__isnull=False
        ).exclude(mt5Account="").values_list("mt5Account", flat=True).distinct()

        mt5_accounts = [int(acc) for acc in transactions if acc.isdigit()]
        if not mt5_accounts:
            return Response({"message": "No MT5 accounts found for this challenge."}, status=200)

        # ✅ Set Time Range
        start_time = challenge.createdAt.strftime("%Y-%m-%d %H:%M:%S")
        end_time = timezone.now().strftime("%Y-%m-%d %H:%M:%S")

        # ✅ Build Payload for MT5 Gateway
        payload = {
            "Manager_Index": str(managerIndex),
            "MT5Accounts": mt5_accounts,
            "StartTime": start_time,
            "EndTime": end_time
        }
        headers = {"Content-Type": "application/json", "x-api-key": EXTERNAL_KEY}

        url = f"{BASE_URL}/api/mt5/GetCloseTradeByAccounts"

        # ✅ Call External API
        try:
            resp = requests.post(url, json=payload, headers=headers, timeout=25)
            resp.raise_for_status()
            trades_data = resp.json()
        except requests.exceptions.RequestException as e:
            return Response({"error": f"External API call failed: {str(e)}"}, status=500)

        # ✅ Validate response
        if not isinstance(trades_data, list):
            return Response({"error": "Invalid or empty response from MT5 gateway."}, status=400)

        # ✅ Group by MT5 account
        grouped_trades = {}
        total_profit = Decimal("0.00")
        total_trades = 0

        for trade in trades_data:
            acc = str(trade.get("Login") or trade.get("MT5Account"))
            if not acc:
                continue

            grouped_trades.setdefault(acc, []).append({
                "Ticket": trade.get("Ticket"),
                "Symbol": trade.get("Symbol"),
                "Volume": trade.get("Volume"),
                "OpenPrice": trade.get("OpenPrice"),
                "ClosePrice": trade.get("ClosePrice"),
                "Profit": str(Decimal(str(trade.get("Profit", 0)))),
                "OpenTime": trade.get("OpenTime"),
                "CloseTime": trade.get("CloseTime"),
                "Comment": trade.get("Comment"),
            })

            total_trades += 1
            total_profit += Decimal(str(trade.get("Profit", 0)))

        # ✅ Build final response
        response = {
            "userId": user.id,
            "challengeId": challenge.id,
            "mt5Accounts": mt5_accounts,
            "StartTime": start_time,
            "EndTime": end_time,
            "totalAccounts": len(mt5_accounts),
            "totalTrades": total_trades,
            "totalProfit": str(total_profit.quantize(Decimal("0.01"))),
            "trades": grouped_trades,
        }

        return Response(response, status=200)
