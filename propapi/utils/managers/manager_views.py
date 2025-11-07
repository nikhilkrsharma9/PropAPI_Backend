# views.py
import requests
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.utils import timezone
from ...models import Manager
from ...serializers import ManagerSerializer
from django.conf import settings
BASE_URL = settings.BASE_URL
EXTERNAL_KEY = settings.EXTERNAL_KEY
API_KEY = settings.API_KEY

class AllManagers(APIView):
    def get(self, request):
        # API_KEY
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error":"missing x-api-key"},status=400)
        if not XAPI_KEY==API_KEY:
            return Response({"error":"invalid x-api-key"},status=400)
        # 🔗 External API details
        API_URL = BASE_URL+"/api/managers/all"
        headers = {
            "Content-Type": "application/json",
            "x-api-key": EXTERNAL_KEY
        }
        try:
            response = requests.get(API_URL, headers=headers, timeout=15)
            if response.status_code == 200:
                data = response.json()
                saved_count = 0
                updated_count = 0
                for item in data:
                    manager_obj, created = Manager.objects.update_or_create(
                        login=item.get("login"),
                        defaults={
                            "server": item.get("server"),
                            "password": item.get("password"),
                            "is_working": bool(item.get("isWorking")),
                            "api_key": item.get("api_key"),
                            "created_at": item.get("created_at") or timezone.now(),
                        },
                    )
                    if created:
                        saved_count += 1
                    else:
                        updated_count += 1
                all_managers = Manager.objects.all()
                serializer = ManagerSerializer(all_managers, many=True)
                return Response({
                    "success": True,
                    "message": "Managers synced successfully",
                    "saved": saved_count,
                    "updated": updated_count,
                    "total": len(data),
                    "data": serializer.data
                }, status=status.HTTP_200_OK)
            else:
                return Response({
                    "success": False,
                    "message": "Failed to fetch managers from external API",
                    "status_code": response.status_code,
                    "response": response.text
                }, status=status.HTTP_400_BAD_REQUEST)
        except requests.exceptions.RequestException as e:
            return Response({
                "success": False,
                "message": f"Error while connecting to API: {str(e)}"
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


