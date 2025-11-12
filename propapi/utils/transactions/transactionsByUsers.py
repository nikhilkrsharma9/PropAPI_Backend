from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.conf import settings
from django.utils import timezone
from ...models import Transactions, Challenge, User

API_KEY = settings.API_KEY


class TransactionsListView(APIView):
    """
    Fetch transactions for a user.
    - If challengeId is provided → returns only that challenge’s transactions.
    - If not provided → returns transactions grouped by all challenges.
    """

    def get(self, request):
        try:
            # --- API Key validation ---
            XAPI_KEY = request.headers.get("x-api-key")
            if not XAPI_KEY:
                return Response({"error": "missing x-api-key"}, status=400)
            if XAPI_KEY != API_KEY:
                return Response({"error": "invalid x-api-key"}, status=400)

            # --- Extract query params ---
            manager_index = request.query_params.get("managerIndex")
            user_id = request.query_params.get("userId")
            challenge_id = request.query_params.get("challengeId")

            # --- Validation ---
            if not user_id:
                return Response({
                    "error": True,
                    "message": "Missing userId parameter"
                }, status=status.HTTP_400_BAD_REQUEST)

            # --- Validate user existence ---
            try:
                user = User.objects.get(id=user_id)
            except User.DoesNotExist:
                return Response({
                    "error": True,
                    "message": "User not found"
                }, status=status.HTTP_404_NOT_FOUND)

            # --- Filter transactions ---
            transactions = Transactions.objects.filter(userId=user).select_related("challengeId").order_by("-createdAt")

            # Optional challenge filter
            if challenge_id:
                transactions = transactions.filter(challengeId__id=challenge_id)

            if not transactions.exists():
                return Response({
                    "error": False,
                    "message": "No transactions found for this user",
                    "managerIndex": manager_index,
                    "userId": user.id,
                    "transactions_by_challenge": {},
                    "totalGroups": 0
                }, status=status.HTTP_200_OK)

            # --- Group transactions by challenge ---
            grouped_data = {}
            for txn in transactions:
                ch = txn.challengeId
                ch_id = ch.id if ch else "NoChallenge"

                if ch_id not in grouped_data:
                    grouped_data[ch_id] = {
                        "challengeId": ch_id,
                        "challengePhase": ch.phase if ch else None,
                        "challengeStatus": ch.status if ch else None,
                        "accountType": ch.accountType if ch else txn.accountType,
                        "mt5Account": ch.mt5Account if ch else txn.mt5Account,
                        "transactions": []
                    }

                grouped_data[ch_id]["transactions"].append({
                    "transactionId": txn.id,
                    "mt5Account": txn.mt5Account,
                    "accountType": txn.accountType,
                    "phase": txn.phase,
                    "deposit": txn.deposit,
                    "accountSize": txn.accountSize,
                    "status": txn.status,
                    "dailyLoss": txn.dailyLoss,
                    "overAllLoss": txn.overAllLoss,
                    "dailyLossDate": txn.dailyLossDate.isoformat() if txn.dailyLossDate else None,
                    "demoOrLive": txn.demoOrLive,
                    "createdAt": txn.createdAt.isoformat() if txn.createdAt else None,
                    "updatedAt": txn.updatedAt.isoformat() if txn.updatedAt else None,
                })

            # --- Sort transactions by date descending ---
            for _, grp in grouped_data.items():
                grp["transactions"].sort(key=lambda x: x["createdAt"], reverse=True)

            return Response({
                "error": False,
                "message": (
                    "Transactions for challenge fetched successfully"
                    if challenge_id else
                    "Transactions grouped by challenge fetched successfully"
                ),
                "managerIndex": manager_index,
                "userId": user.id,
                "challengeId": challenge_id,
                "totalGroups": len(grouped_data),
                "transactions_by_challenge": grouped_data
            }, status=status.HTTP_200_OK)

        except Exception as e:
            return Response({
                "error": True,
                "message": str(e)
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
