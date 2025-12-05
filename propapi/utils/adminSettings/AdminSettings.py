from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status, permissions
from ...models import AdminSettings
from django.conf import settings
API_KEY=settings.API_KEY

class SetManualLiveUpgradeTF(APIView):

    def post(self, request):
        # --- Validate API Key ---
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error": "x-api-key missing"}, status=400)
        if XAPI_KEY != API_KEY:
            return Response({"error": "invalid x-api-key"}, status=400)
        value = request.data.get("manualLiveUpgradeTF")

        # Accept string "True"/"False" also
        if isinstance(value, str):
            value = value.lower()
            if value == "true":
                value = True
            elif value == "false":
                value = False

        if not isinstance(value, bool):
            return Response(
                {"error": "manualLiveUpgradeTF must be True or False"},
                status=status.HTTP_400_BAD_REQUEST
            )

        settings_obj, _ = AdminSettings.objects.get_or_create(id=1)
        settings_obj.manualLiveUpgradeTF = value
        settings_obj.save(update_fields=["manualLiveUpgradeTF"])

        return Response({"success": True, "manualLiveUpgradeTF": value})

class GetManualLiveUpgradeTF(APIView):
    def get(self, request):
        # --- Validate API Key ---
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error": "x-api-key missing"}, status=400)
        if XAPI_KEY != API_KEY:
            return Response({"error": "invalid x-api-key"}, status=400)  
        settings_obj, _ = AdminSettings.objects.get_or_create(id=1)
        return Response(
            {
                "manualLiveUpgradeTF": settings_obj.manualLiveUpgradeTF
            },
            status=status.HTTP_200_OK
        )
