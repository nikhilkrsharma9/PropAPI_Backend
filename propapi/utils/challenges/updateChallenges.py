from rest_framework.views import APIView
from rest_framework.response import Response
from django.db import transaction
from django.conf import settings
from ...models import Challenge

API_KEY = settings.API_KEY

BOOLEAN_FIELDS = {
    "tradingDaysTF",
    "profitableDaysTF",
    "autoMT5SwitchTF",
    "consistencyRequiredTF",
    "consistencyBroken",
}


def to_bool(val):
    """Convert form-data/string to boolean"""
    if isinstance(val, bool):
        return val

    if val is None:
        return False

    v = str(val).strip().lower()
    return v in ["true", "1", "yes"]


class updateChallengeBooleans(APIView):
    def post(self, request):
        # 1. Validate API Key
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error": "missing x-api-key"}, status=400)
        if XAPI_KEY != API_KEY:
            return Response({"error": "invalid x-api-key"}, status=400)

        # 2. Required fields
        challenge_id = request.data.get("challengeId")
        user_id = request.data.get("userId")

        if not challenge_id or not user_id:
            return Response(
                {"error": "challengeId and userId are required"},
                status=400
            )

        # 3. Fetch challenge
        try:
            challenge = Challenge.objects.get(id=challenge_id, userId=user_id)
        except Challenge.DoesNotExist:
            return Response({"error": "Challenge not found"}, status=404)

        # 4. Update only provided boolean fields
        updated = {}
        update_fields = []

        for field in BOOLEAN_FIELDS:
            if field in request.data:
                bool_val = to_bool(request.data[field])
                setattr(challenge, field, bool_val)
                updated[field] = bool_val
                update_fields.append(field)

        if not update_fields:
            return Response({"error": "No boolean fields provided"}, status=400)

        update_fields.append("updatedAt")

        # 5. Save
        with transaction.atomic():
            challenge.save(update_fields=update_fields)

        return Response(
            {
                "status": True,
                "message": "Booleans updated successfully",
                "updatedFields": updated,
            },
            status=200
        )
