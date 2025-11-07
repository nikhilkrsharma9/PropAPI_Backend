from rest_framework.views import APIView
from rest_framework.response import Response
from django.utils import timezone
from ...models import AccountTypeLimits
from django.conf import settings
API_KEY = settings.API_KEY

class UpdateAccountTypeLimits(APIView):
    """
    Update or create maxProfit, overAllLossLimit, and dailyLossLimit for any account type and phase.
    Payload:
    - accountType (Basic / Silver / Gold)
    - phase (any positive integer)
    - demoOrLive (demo / live)
    - maxProfit (optional)
    - overAllLossLimit (optional)
    - dailyLossLimit (optional)
    Header: x-api-key
    """

    def post(self, request):
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error":"x-api-key missing"}, status=400)
        if not XAPI_KEY==API_KEY:
            return Response({"error": "invalid x-api-key"}, status=400)

        accountType = request.data.get("accountType")
        phase = request.data.get("phase")  
        demoOrLive = request.data.get("demoOrLive")

        maxProfit = request.data.get("maxProfit")
        overAllLossLimit = request.data.get("overAllLossLimit")
        dailyLossLimit = request.data.get("dailyLossLimit")

        # --- Validate required fields ---
        if not accountType or not phase:
            return Response({"error": "accountType and phase are required"}, status=400)

        if accountType not in ["Basic", "Silver", "Gold"]:
            return Response({"error": "Invalid accountType. Must be Basic, Silver, or Gold"}, status=400)

        try:
            phase = int(phase)
            if phase <= 0:
                raise ValueError
        except ValueError:
            return Response({"error": "phase must be a positive integer"}, status=400)

        # --- Fetch or create record ---
        obj, created = AccountTypeLimits.objects.get_or_create(
            accountType=accountType,
            phase=phase,
            demoOrLive=demoOrLive,
        )

        # --- Update fields if provided ---
        obj.maxProfit = None if maxProfit in ["", "None", None, "inf", "unlimited"] else float(maxProfit)
        if overAllLossLimit is not None:
            obj.overAllLossLimit = float(overAllLossLimit)
        if dailyLossLimit is not None:
            obj.dailyLossLimit = float(dailyLossLimit)

        obj.updatedAt = timezone.now()
        obj.save()

        return Response({
            "message": "Account type limits updated successfully",
            "accountType": obj.accountType,
            "phase": obj.phase,
            "demoOrLive": obj.demoOrLive,
            "maxProfit": obj.maxProfit,
            "overAllLossLimit": obj.overAllLossLimit,
            "dailyLossLimit": obj.dailyLossLimit,
            "created": created
        }, status=200)
