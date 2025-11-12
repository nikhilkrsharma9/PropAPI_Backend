from rest_framework.views import APIView
from rest_framework.response import Response
from django.utils import timezone
from ...models import AccountTypeLimits
from django.conf import settings

API_KEY = settings.API_KEY


class UpdateAccountTypeLimits(APIView):
    """
    Update or create maxProfit, overAllLossLimit, and dailyLossLimit 
    for any account type, phase, and mode (demo/live).

    Payload:
    {
        "accountType": "Silver",
        "phase": 1,
        "demoOrLive": "demo",
        "maxProfit": 8,
        "overAllLossLimit": 10,
        "dailyLossLimit": 5
    }

    Header: x-api-key
    """

    def post(self, request):
        # --- Validate API Key ---
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error": "x-api-key missing"}, status=400)
        if XAPI_KEY != API_KEY:
            return Response({"error": "invalid x-api-key"}, status=400)

        # --- Extract fields ---
        accountType = request.data.get("accountType")
        phase = request.data.get("phase")
        demoOrLive = (request.data.get("demoOrLive") or "demo").lower().strip()

        maxProfit = request.data.get("maxProfit")
        overAllLossLimit = request.data.get("overAllLossLimit")
        dailyLossLimit = request.data.get("dailyLossLimit")

        # --- Validation ---
        if not accountType or not phase:
            return Response({"error": "accountType and phase are required"}, status=400)

        accountType = accountType.strip().capitalize()
        if accountType not in ["Basic", "Silver", "Gold"]:
            return Response({"error": "Invalid accountType. Must be Basic, Silver, or Gold"}, status=400)

        try:
            phase = int(phase)
            if phase <= 0:
                raise ValueError
        except ValueError:
            return Response({"error": "phase must be a positive integer"}, status=400)

        if demoOrLive not in ["demo", "live"]:
            demoOrLive = "demo"  # default fallback

        # --- Fetch or create ---
        obj, created = AccountTypeLimits.objects.get_or_create(
            accountType=accountType,
            phase=phase,
            demoOrLive=demoOrLive,
        )

        # --- Safe float conversion helper ---
        def safe_float(val):
            try:
                if val in [None, "", "None", "null", "NaN"]:
                    return None
                return float(val)
            except Exception:
                return None

        # --- Apply updates ---
        obj.maxProfit = safe_float(maxProfit)
        obj.overAllLossLimit = safe_float(overAllLossLimit)
        obj.dailyLossLimit = safe_float(dailyLossLimit)
        obj.updatedAt = timezone.now()
        obj.save()

        # --- Response ---
        return Response({
            "message": "Account type limits updated successfully",
            "accountType": obj.accountType,
            "phase": obj.phase,
            "demoOrLive": obj.demoOrLive,
            "maxProfit": obj.maxProfit,
            "overAllLossLimit": obj.overAllLossLimit,
            "dailyLossLimit": obj.dailyLossLimit,
            "created": created,
        }, status=200)
