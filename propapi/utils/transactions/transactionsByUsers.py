from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.conf import settings
from ...models import Transactions
API_KEY = settings.API_KEY

class TransactionsListView(APIView):
    def get(self, request):
        try:
            # API_KEY
            XAPI_KEY = request.headers.get("x-api-key")
            if not XAPI_KEY:
                return Response({"error":"missing x-api-key"},status=400)
            if not XAPI_KEY==API_KEY:
                return Response({"error":"invalid x-api-key"},status=400)
            # --- Extract headers ---
            manager_index = request.query_params.get('managerIndex')
            user_id = request.query_params.get('userId')
            api_key = request.headers.get('x-api-key')

            # # --- API Key validation ---
            # if not api_key or api_key != getattr(settings, 'X_API_KEY', None):
            #     return Response({"error": True, "message": "Invalid or missing API Key"}, status=status.HTTP_401_UNAUTHORIZED)

            # --- User ID check ---
            if not user_id:
                return Response({"error": True, "message": "Missing userId header"}, status=status.HTTP_400_BAD_REQUEST)

            # --- Fetch all transactions for this user ---
            transactions = Transactions.objects.filter(userId=user_id).order_by('-createdAt')

            if not transactions.exists():
                return Response({
                    "error": False,
                    "message": "No transactions found for this user",
                    "managerIndex": manager_index,
                    "transactions_by_challenge": {}
                }, status=status.HTTP_200_OK)

            # --- Group transactions by challengeId ---
            grouped_data = {}
            for txn in transactions:
                challenge_id = txn.challengeId_id or "NoChallenge"
                if challenge_id not in grouped_data:
                    grouped_data[challenge_id] = []

                grouped_data[challenge_id].append({
                    "transactionId": txn.id, 
                    "mt5Account": txn.mt5Account,
                    "accountType": txn.accountType,
                    "phase": txn.phase,
                    "deposit": txn.deposit,
                    "accountSize": txn.accountSize,
                    "status": txn.status,
                    "dailyLoss": txn.dailyLoss,
                    "overAllLoss": txn.overAllLoss,
                    "dailyLossDate": txn.dailyLossDate,
                    "demoOrLive": txn.demoOrLive,
                    "createdAt": txn.createdAt,
                    "updatedAt": txn.updatedAt,
                })

            return Response({
                "error": False,
                "message": "Transactions grouped by challenge fetched successfully",
                "managerIndex": manager_index,
                "userId": user_id,
                "totalGroups": len(grouped_data),
                "transactions_by_challenge": grouped_data
            }, status=status.HTTP_200_OK)

        except Exception as e:
            return Response({"error": True, "message": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
