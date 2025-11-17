from rest_framework.views import APIView
from rest_framework.response import Response
from django.utils import timezone
from django.conf import settings
from ...models import Challenge, User

API_KEY = settings.API_KEY


class UpdateConsistencySettings(APIView):
    """
    Enable or update consistency settings for a given challengeId and userId.

    Payload:
    {
        "challengeId": 12,
        "userId": 55,
        "consistencyRequired": true,
        "consistencyDays": 10,
        "consistencyMinRange": 50,
        "consistencyMaxRange": 300
    }

    Header:
    x-api-key: <key>
    """

    def post(self, request):

        # --- Validate API Key ---
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error": "x-api-key missing"}, status=400)
        if XAPI_KEY != API_KEY:
            return Response({"error": "invalid x-api-key"}, status=400)

        # --- Extract fields ---
        managerIndex = request.data.get("managerIndex")
        challengeId = request.data.get("challengeId")
        userId = request.data.get("userId")

        consistencyRequired = request.data.get("consistencyRequired")
        consistencyDays = request.data.get("consistencyDays")
        consistencyMinRange = request.data.get("consistencyMinRange")
        consistencyMaxRange = request.data.get("consistencyMaxRange")

        # --- Validate required ID fields ---
        if not challengeId or not userId:
            return Response({"error": "challengeId and userId are required"}, status=400)

        try:
            challengeId = int(challengeId)
            userId = int(userId)
        except ValueError:
            return Response({"error": "challengeId and userId must be integers"}, status=400)

        # --- Fetch challenge ---
        try:
            challenge = Challenge.objects.get(id=challengeId, userId_id=userId)
        except Challenge.DoesNotExist:
            return Response({"error": "Invalid challengeId or userId"}, status=404)

        # --- Validate consistencyRequired ---
        if str(consistencyRequired).lower() in ["true", "1", "yes"]:
            consistencyRequired = True
        elif str(consistencyRequired).lower() in ["false", "0", "no"]:
            consistencyRequired = False
        else:
            return Response({"error": "consistencyRequired must be true or false"}, status=400)

        # --- Validate integer fields ---
        try:
            consistencyDays = int(consistencyDays)
            if consistencyDays < 0:
                raise ValueError
        except:
            return Response({"error": "consistencyDays must be a non-negative integer"}, status=400)

        # --- Convert ranges safely ---
        def safe_decimal(val):
            try:
                if val in [None, "", "None", "null"]:
                    return 0
                return float(val)
            except:
                return 0

        consistencyMinRange = safe_decimal(consistencyMinRange)
        consistencyMaxRange = safe_decimal(consistencyMaxRange)

        # --- Apply updates ---
        challenge.consistencyRequired = consistencyRequired
        challenge.consistencyDays = consistencyDays
        challenge.consistencyMinRange = consistencyMinRange
        challenge.consistencyMaxRange = consistencyMaxRange
        challenge.updatedAt = timezone.now()
        challenge.save()

        # --- API response ---
        return Response({
            "message": "Consistency settings updated successfully",
            "challengeId": challenge.id,
            "userId": userId,
            "consistencyRequired": challenge.consistencyRequired,
            "consistencyDays": challenge.consistencyDays,
            "consistencyMinRange": challenge.consistencyMinRange,
            "consistencyMaxRange": challenge.consistencyMaxRange
        }, status=200)
