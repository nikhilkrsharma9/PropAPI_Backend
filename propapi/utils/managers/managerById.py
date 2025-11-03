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

class ManagerById(APIView):
    def post(self, request):
        managerIndex = request.data.get("managerIndex")
        API_KEY = request.headers.get("x-api-key")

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

        # 3️⃣ Check API key only if it exists in DB
        if manager.api_key:
            # means this manager has a key → must match header
            if not API_KEY:
                return Response(
                    {"error": "x-api-key header is required for this manager."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            if manager.api_key != API_KEY:
                return Response(
                    {"error": "Invalid API key."},
                    status=status.HTTP_401_UNAUTHORIZED
                )

        # 4️⃣ Return serialized data (either keyless or valid key)
        serializer = ManagerSerializer(manager)
        return Response(serializer.data, status=status.HTTP_200_OK)