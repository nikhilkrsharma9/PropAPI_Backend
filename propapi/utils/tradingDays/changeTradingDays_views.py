from rest_framework.views import APIView
from rest_framework.response import Response
from ...models import User, Challenge
from django.conf import settings

API_KEY = settings.API_KEY


class ChangeTradingDays(APIView):
    """
    Update tradingDays and profitableDays for challenge(s).
    - If 'challengeId' provided: updates only that challenge.
    - If omitted: updates all active challenges for that user.
    Returns before/after values for clarity.
    """

    def post(self, request):
        # --- API Key check ---
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error": "missing x-api-key"}, status=400)
        if XAPI_KEY != API_KEY:
            return Response({"error": "invalid x-api-key"}, status=400)

        managerIndex = request.data.get("managerIndex")
        userId = request.data.get("userId")
        challengeId = request.data.get("challengeId")  # optional
        tradingDays = request.data.get("tradingDays")
        profitableDays = request.data.get("profitableDays")

        if not all([managerIndex, userId]):
            return Response({
                "error": "managerIndex and userId are required"
            }, status=400)

        # --- Validate user ---
        try:
            user = User.objects.get(id=userId)
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=404)

        # --- Select challenges ---
        if challengeId:
            challenges = Challenge.objects.filter(id=challengeId, userId=user)
        else:
            challenges = Challenge.objects.filter(userId=user, status__iexact="Active")

        if not challenges.exists():
            return Response({
                "error": "No active or matching challenges found for user"
            }, status=404)

        updated = []
        for ch in challenges:
            before = {
                "challengeId": ch.id,
                "tradingDays": ch.tradingDays,
                "profitableDays": ch.profitableDays
            }

            # --- Validate and prepare updates ---
            updates = {}
            if tradingDays is not None:
                try:
                    ch.tradingDays = int(tradingDays)
                    updates["tradingDays"] = ch.tradingDays
                except ValueError:
                    return Response({"error": "tradingDays must be an integer"}, status=400)

            if profitableDays is not None:
                try:
                    ch.profitableDays = int(profitableDays)
                    updates["profitableDays"] = ch.profitableDays
                except ValueError:
                    return Response({"error": "profitableDays must be an integer"}, status=400)

            if not updates:
                continue

            # --- Save changes ---
            ch.save(update_fields=list(updates.keys()))

            after = {
                "challengeId": ch.id,
                "tradingDays": ch.tradingDays,
                "profitableDays": ch.profitableDays
            }

            updated.append({
                "before": before,
                "after": after,
                "status": "updated"
            })

        if not updated:
            return Response({
                "error": "No valid fields provided to update"
            }, status=400)

        return Response({
            "message": "Challenge trading day settings updated successfully",
            "userId": user.id,
            "managerIndex": managerIndex,
            "updatedChallenges": updated
        }, status=200)
