from rest_framework.views import APIView
from rest_framework.response import Response
from django.db import transaction
from django.conf import settings
import logging
from ....models import User, Challenge
from .orchestrator import phase_helper

logger = logging.getLogger(__name__)
API_KEY = settings.API_KEY


class PhaseUpdateAPI(APIView):
    def post(self, request):
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error": "missing x-api-key"}, status=400)
        if XAPI_KEY != API_KEY:
            return Response({"error": "invalid x-api-key"}, status=400)

        user_id = request.data.get("userId")
        challenge_id = request.data.get("challengeId")
        manager_index = request.data.get("managerIndex")

        if not user_id or not challenge_id or manager_index is None:
            return Response({"error": "userId, challengeId, managerIndex required"}, status=400)

        try:
            user = User.objects.get(id=user_id)
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=404)

        try:
            challenge = Challenge.objects.get(id=challenge_id, userId=user)
        except Challenge.DoesNotExist:
            return Response({"error": "Challenge not found for this user"}, status=404)

        try:
            with transaction.atomic():
                payload, status = phase_helper(user, challenge, manager_index, API_KEY)
            return Response(payload, status=status)
        except Exception:
            logger.exception("Unhandled error in PhaseUpdateAPI")
            return Response({"error": "Internal server error"}, status=500)
