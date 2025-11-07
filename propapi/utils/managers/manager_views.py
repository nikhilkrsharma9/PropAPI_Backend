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

class AllManagers(APIView):
    def get(self, request):
        # 🔗 External API details
        endpoint = "/api/managers/all"
        # API_URL = f"{settings.BASE_URL}{endpoint}"
        API_URL = BASE_URL+"/api/managers/all"
        # API_KEY = request.headers.get("x-api-key")  # <-- from Postman
        # if not API_KEY:
        #     return Response({"error": "x-api-key header is required"}, status=400)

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


