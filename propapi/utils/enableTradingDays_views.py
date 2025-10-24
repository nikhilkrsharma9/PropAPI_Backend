from rest_framework.views import APIView
from rest_framework.response import Response
from django.utils import timezone
from ..models import User, Challenge, TradingDays
from datetime import datetime, timedelta

class EnableTradingDays(APIView):
    """
    Set trading days for a specific user and challenge.
    Overwrites previous trading days for the given range.
    """

    def post(self, request):
        API_KEY = request.headers.get("x-api-key")
        if not API_KEY:
            return Response({"error": "x-api-key header is required"}, status=400)

        managerIndex = request.data.get("managerIndex")
        userId = request.data.get("userId")
        challengeId = request.data.get("challengeId")
        startDate = request.data.get("startDate")
        endDate = request.data.get("endDate")

        if not all([managerIndex, userId, challengeId, startDate, endDate]):
            return Response({"error": "managerIndex, userId, challengeId, startDate, endDate are required"}, status=400)

        try:
            user = User.objects.get(id=userId)
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=404)

        try:
            challenge = Challenge.objects.get(id=challengeId, userId=user)
        except Challenge.DoesNotExist:
            return Response({"error": "Challenge not found for this user"}, status=404)

        # Parse dates
        try:
            start_date = datetime.strptime(startDate, "%Y-%m-%d").date()
            end_date = datetime.strptime(endDate, "%Y-%m-%d").date()
        except ValueError:
            return Response({"error": "Invalid date format. Use YYYY-MM-DD"}, status=400)

        if end_date < start_date:
            return Response({"error": "endDate cannot be before startDate"}, status=400)

        # --- Remove any existing TradingDays for this challenge outside the new range ---
        TradingDays.objects.filter(
            userId=user,
            challengeId=challenge
        ).exclude(
            date__range=(start_date, end_date)
        ).delete()

        # --- Create TradingDays rows for the new range ---
        current_date = start_date
        while current_date <= end_date:
            TradingDays.objects.get_or_create(
                userId=user,
                challengeId=challenge,
                date=current_date,
                defaults={
                    "mt5Account": user.mt5Account,
                    "accountType": user.accountType,
                    "accountSize": user.accountSize,
                    "deposit": user.depositBalance,
                    "profitNLoss": "0.0",
                    "createdAt": timezone.now(),
                    "updatedAt": timezone.now()
                }
            )
            current_date += timedelta(days=1)

        # --- Update passedTradingDays exactly ---
        user.passedTradingDays = (end_date - start_date).days + 1
        user.save(update_fields=["passedTradingDays"])

        return Response({
            "message": "Trading days updated successfully",
            "userId": user.id,
            "challengeId": challenge.id,
            "passedTradingDays": user.passedTradingDays,
            "daysAdded": user.passedTradingDays
        }, status=200)