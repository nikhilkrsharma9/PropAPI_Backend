from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.response import Response
from ...models import *
from ...serializers import ChallengeSerializer
from django.shortcuts import get_object_or_404
from django.conf import settings

API_KEY = settings.API_KEY


class AddChallenge(APIView):
    def post(self, request):
        # --- API Key Validation ---
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error": "missing x-api-key"}, status=400)
        if XAPI_KEY != API_KEY:
            return Response({"error": "invalid x-api-key"}, status=400)

        # --- Serializer Validation ---
        serializer = ChallengeSerializer(data=request.data)
        if serializer.is_valid():
            user_id = request.data.get('userId')
            user = get_object_or_404(User, id=user_id)
            coupon_applied = True if request.data.get("couponCode") else False

            # --- Read Admin Settings ---
            admin_settings = AdminSettings.objects.first()
            manual_live_enabled = admin_settings.manualLiveUpgradeTF if admin_settings else False

            # --- Save the Challenge ---
            challenge = serializer.save(
                userId=user,
                status="Pending",
                reason="Pending",
                demoOrLive="demo",
                phase=request.data.get("phase", 1),
                createdAt=timezone.now(),
                updatedAt=timezone.now(),
                masterPassword=request.data.get('masterPassword', "000"),
                investorPassword=request.data.get('investorPassword', "000"),
                manualLiveChallengeTF=manual_live_enabled,  # <-- ADDED
                couponAppliedTF=coupon_applied
                
            )

            # --- Response Data ---
            response_data = {
                "userId": challenge.userId.id,
                "challengeId": challenge.id,
                "mt5Account": challenge.mt5Account,
                "groupName": challenge.groupName,
                "demoOrLive": challenge.demoOrLive,
                "deposit": challenge.deposit,
                "phase": challenge.phase,
                "reason": challenge.reason,
                "status": challenge.status,
                "accountSize": challenge.accountSize,
                "accountType":challenge.accountType,
                "leverage": challenge.leverage,
                "masterPassword": challenge.masterPassword,
                "investorPassword": challenge.investorPassword,
                "createdAt": challenge.createdAt.isoformat(),
                "updatedAt": challenge.updatedAt.isoformat(),
                "version": challenge.version,
                "manualLiveChallengeTF":challenge.manualLiveChallengeTF
            }

            return Response({
                "msg": "New challenge added",
                "status": True,
                "data": response_data
            }, status=201)

        # --- Validation Failed ---
        return Response({
            "msg": "Validation failed",
            "status": False,
            "errors": serializer.errors
        }, status=400)
