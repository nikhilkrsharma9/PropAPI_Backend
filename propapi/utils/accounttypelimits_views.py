from rest_framework.views import APIView
from rest_framework.response import Response
from django.utils import timezone
from ..models import AccountTypeLimits

class UpdateAccountTypeLimits(APIView):
    """
    Update maxProfit, overAllLossLimit, and dailyLossLimit for a specific account type and phase.
    Payload: 
    - accountType (Basic / Silver / Gold)
    - phase (1 / 2 / 3)
    - maxProfit (optional)
    - overAllLossLimit (optional)
    - dailyLossLimit (optional)
    Header: x-api-key
    """

    def post(self, request):
        API_KEY = request.headers.get("x-api-key")
        if not API_KEY:
            return Response({"error": "x-api-key header is required"}, status=400)

        accountType = request.data.get("accountType")
        phase = request.data.get("phase")  # Required
        maxProfit = request.data.get("maxProfit")
        overAllLossLimit = request.data.get("overAllLossLimit")
        dailyLossLimit = request.data.get("dailyLossLimit")
        demoOrLive = request.data.get("demoOrLive")

        # Validate required fields
        if not accountType or phase is None:
            return Response({"error": "accountType and phase are required"}, status=400)

        # Validate accountType and phase
        if accountType not in ["Basic", "Silver", "Gold"]:
            return Response({"error": "Invalid accountType. Must be Basic, Silver, or Gold"}, status=400)
        try:
            phase = int(phase)
            if phase not in [1, 2, 3]:
                raise ValueError
        except ValueError:
            return Response({"error": "phase must be 1, 2, or 3"}, status=400)

        # Fetch or create record
        obj, created = AccountTypeLimits.objects.get_or_create(
            accountType=accountType, 
            phase=phase
        )

        # Update fields if provided
        if not maxProfit or maxProfit in ["", "None", None, "inf", "unlimited"]:
            obj.maxProfit = None  # means no limit
        else:
            obj.maxProfit = float(maxProfit)
        if overAllLossLimit is not None:
            obj.overAllLossLimit = float(overAllLossLimit)
        if dailyLossLimit is not None:
            obj.dailyLossLimit = float(dailyLossLimit)
        obj.demoOrLive=demoOrLive
        obj.updatedAt = timezone.now()
        obj.save()

        return Response({
            "message": "Account type limits updated successfully",
            "accountType": obj.accountType,
            "phase": obj.phase,
            "maxProfit": obj.maxProfit,
            "overAllLossLimit": obj.overAllLossLimit,
            "dailyLossLimit": obj.dailyLossLimit,
            "created": created
        }, status=200)
