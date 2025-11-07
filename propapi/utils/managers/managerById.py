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
API_KEY = settings.API_KEY
EXTERNAL_KEY = settings.EXTERNAL_KEY

class ManagerById(APIView):
    def post(self, request):
        # API_KEY
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error":"missing x-api-key"},status=400)
        if not XAPI_KEY==API_KEY:
            return Response({"error":"invalid x-api-key"},status=400)
        managerIndex = request.data.get("managerIndex")
        # 1️⃣ Validate input
        if not managerIndex:
            return Response(
                {"error": "managerIndex is required."},
                status=status.HTTP_400_BAD_REQUEST
            )
        try:
            # 2️⃣ Fetch manager by ID
            manager = Manager.objects.get(id=managerIndex)
        except Manager.DoesNotExist:
            return Response(
                {"error": "Manager not found."},
                status=status.HTTP_404_NOT_FOUND
            )
        # 4️⃣ Return serialized data (either keyless or valid key)
        serializer = ManagerSerializer(manager)
        return Response(serializer.data, status=status.HTTP_200_OK)