from rest_framework.views import APIView
from rest_framework.response import Response
from ...models import User
from django.conf import settings
API_KEY = settings.API_KEY

class ChangeTradingDays(APIView):
    """
    Update tradingDays and profitableDays for a user.
    Returns before/after values for clarity.
    """

    def post(self, request):
        # API_KEY
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error":"missing x-api-key"},status=400)
        if not XAPI_KEY==API_KEY:
            return Response({"error":"invalid x-api-key"},status=400)

        managerIndex = request.data.get("managerIndex")
        userId = request.data.get("userId")
        tradingDays = request.data.get("tradingDays")
        profitableDays = request.data.get("profitableDays")

        if not all([managerIndex, userId]):
            return Response({
                "error": "managerIndex and userId are required"
            }, status=400)

        try:
            user = User.objects.get(id=userId)
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=404)

        # --- Store old values before update ---
        before = {
            "tradingDays": user.tradingDays,
            "profitableDays": user.profitableDays
        }

        # --- Validate and prepare updates ---
        updates = {}
        if tradingDays is not None:
            try:
                user.tradingDays = int(tradingDays)
                updates["tradingDays"] = user.tradingDays
            except ValueError:
                return Response({"error": "tradingDays must be an integer"}, status=400)

        if profitableDays is not None:
            try:
                user.profitableDays = int(profitableDays)
                updates["profitableDays"] = user.profitableDays
            except ValueError:
                return Response({"error": "profitableDays must be an integer"}, status=400)

        if not updates:
            return Response({"error": "No valid fields provided to update"}, status=400)

        # --- Save changes ---
        user.save(update_fields=list(updates.keys()))

        # --- Prepare response ---
        after = {
            "tradingDays": user.tradingDays,
            "profitableDays": user.profitableDays
        }

        return Response({
            "message": "User trading day settings updated successfully",
            "userId": user.id,
            "before": before,
            "after": after
        }, status=200)
