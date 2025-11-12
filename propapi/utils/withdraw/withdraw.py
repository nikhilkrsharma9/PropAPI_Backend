from rest_framework.views import APIView
from rest_framework.response import Response
from django.utils import timezone
from django.conf import settings
from decimal import Decimal
from ...models import User, Withdraw, Challenge
from django.db import transaction

BASE_URL = settings.BASE_URL
EXTERNAL_KEY = settings.EXTERNAL_KEY
API_KEY = settings.API_KEY


class WithdrawProfit(APIView):
    """
    Allows a user to withdraw from their available profit for a specific challenge.
    """
    def post(self, request):
        try:
            userId = request.data.get("userId")
            challengeId = request.data.get("challengeId")
            amount = request.data.get("amount")
            method = request.data.get("method", "bank")

            if not userId or not challengeId or not amount:
                return Response({"error": "userId, challengeId, and amount are required"}, status=400)

            user = User.objects.filter(id=userId).first()
            if not user:
                return Response({"error": "User not found"}, status=404)

            challenge = Challenge.objects.filter(id=challengeId, userId=user).first()
            if not challenge:
                return Response({"error": "Challenge not found for this user"}, status=404)

            amount = Decimal(str(amount))
            if amount <= 0:
                return Response({"error": "Amount must be greater than 0"}, status=400)

            # --- Withdraw object (per challenge)
            withdraw_obj = Withdraw.objects.filter(user=user, challengeId=challenge).order_by('-createdAt').first()
            if not withdraw_obj:
                return Response({"error": "No profit record found for this challenge"}, status=400)

            if withdraw_obj.leftProfit < amount:
                return Response({"error": "Insufficient profit to withdraw"}, status=400)

            new_left = withdraw_obj.leftProfit - amount

            withdraw_record = Withdraw.objects.create(
                user=user,
                challengeId=challenge,
                amount=amount,
                totalProfit=withdraw_obj.totalProfit,
                leftProfit=new_left,
                status='pending',
                method=method,
                createdAt=timezone.now()
            )

            withdraw_obj.leftProfit = new_left
            withdraw_obj.updatedAt = timezone.now()
            withdraw_obj.save(update_fields=["leftProfit", "updatedAt"])

            return Response({
                "message": "Withdrawal requested successfully",
                "userId": user.id,
                "challengeId": challenge.id,
                "amount": str(amount),
                "method": method,
                "totalProfit": str(withdraw_record.totalProfit),
                "leftProfit": str(new_left),
                "status": withdraw_record.status,
                "withdrawId": withdraw_record.id
            }, status=201)

        except Exception as e:
            return Response({"error": str(e)}, status=500)

