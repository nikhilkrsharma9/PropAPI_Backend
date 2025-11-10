from rest_framework.views import APIView
from rest_framework.response import Response
import requests
from django.conf import settings
from django.utils import timezone
from ...serializers import *
from ...models import *
from ...models import Withdraw
import random
from django.db import IntegrityError, transaction

BASE_URL = settings.BASE_URL
EXTERNAL_KEY = settings.EXTERNAL_KEY
API_KEY = settings.API_KEY

class WithdrawProfit(APIView):
    """
    Allows a user to withdraw from their available profit.
    """
    def post(self, request):
        try:
            userId = request.data.get("userId")
            amount = request.data.get("amount")
            method = request.data.get("method", "bank")

            if not userId or not amount:
                return Response({"error": "userId and amount are required"}, status=400)

            user = User.objects.filter(id=userId).first()
            if not user:
                return Response({"error": "User not found"}, status=404)

            amount = Decimal(str(amount))
            if amount <= 0:
                return Response({"error": "Amount must be greater than 0"}, status=400)

            # Get latest withdraw record to find profits
            withdraw_obj = Withdraw.objects.filter(user=user).order_by('-createdAt').first()
            if not withdraw_obj:
                return Response({"error": "No profit record found for this user"}, status=400)

            # Check if enough profit left
            if withdraw_obj.leftProfit < amount:
                return Response({"error": "Insufficient profit to withdraw"}, status=400)

            # Deduct the amount and create a new withdrawal entry
            new_left = withdraw_obj.leftProfit - amount
            withdraw_record = Withdraw.objects.create(
                user=user,
                amount=amount,
                totalProfit=withdraw_obj.totalProfit,
                leftProfit=new_left,
                status='pending',
                method=method,
                createdAt=timezone.now()
            )

            # Optionally update the latest profit record to reflect deduction
            withdraw_obj.leftProfit = new_left
            withdraw_obj.updatedAt = timezone.now()
            withdraw_obj.save()

            return Response({
                "message": "Withdrawal requested successfully",
                "userId": user.id,
                "amount": str(amount),
                "method": method,
                "totalProfit": str(withdraw_record.totalProfit),
                "leftProfit": str(new_left),
                "status": withdraw_record.status,
                "withdrawId": withdraw_record.id
            }, status=201)

        except Exception as e:
            return Response({"error": str(e)}, status=500)
