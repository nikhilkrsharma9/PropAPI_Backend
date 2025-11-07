from rest_framework.views import APIView
from rest_framework.response import Response
from ...models import AccountTypeLimits
from django.conf import settings
API_KEY = settings.API_KEY

class GetAccountTypeLimits(APIView):
    def get(self, request):
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error":"x-api-key missing"},status=400)
        if not XAPI_KEY==API_KEY:
            return Response({"error":"invalid x-api-key"},status=400)
        
        accountType = request.query_params.get("accountType")
        demoOrLive = request.query_params.get("demoOrLive")
        phase = request.query_params.get("phase")

        # --- Filter dynamically ---
        filters = {}
        if accountType:
            filters["accountType"] = accountType
        if demoOrLive:
            filters["demoOrLive"] = demoOrLive
        if phase:
            try:
                filters["phase"] = int(phase)
            except ValueError:
                return Response({"error": "phase must be a valid integer"}, status=400)

        # --- Query ---
        limits = AccountTypeLimits.objects.filter(**filters).order_by("accountType", "phase")

        if not limits.exists():
            return Response({"message": "No limits found for given filters"}, status=404)

        # --- Serialize response manually ---
        data = [
            {
                "accountType": obj.accountType,
                "phase": obj.phase,
                "demoOrLive": obj.demoOrLive,
                "maxProfit": obj.maxProfit,
                "overAllLossLimit": obj.overAllLossLimit,
                "dailyLossLimit": obj.dailyLossLimit,
                "updatedAt": obj.updatedAt.isoformat(),
            }
            for obj in limits
        ]

        return Response({
            "message": "Account type limits fetched successfully",
            "count": len(data),
            "results": data
        }, status=200)
