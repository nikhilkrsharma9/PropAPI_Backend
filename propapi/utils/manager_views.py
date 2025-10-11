from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from ..serializers import ManagerSerializer
from ..models import Manager
import MT5Manager  # MT5Manager Python wrapper

Pump_All = MT5Manager.ManagerAPI.EnPumpModes.PUMP_MODE_FULL  # Pump mode constant

class AddManager(APIView):
    def post(self, request):
        host = request.data.get("Host")
        login = request.data.get("Login")
        password = request.data.get("Password")

        # 1️⃣ Validate input
        if not host or not login or not password:
            return Response({
                "success": False,
                "message": "Host, Login, and Password are required."
            }, status=status.HTTP_400_BAD_REQUEST)

        # 2️⃣ Check if manager already exists
        if Manager.objects.filter(Host=host, Login=login).exists():
            return Response({
                "success": False,
                "message": "Manager with this Host and Login already exists."
            }, status=status.HTTP_400_BAD_REQUEST)

        # 3️⃣ Try connecting to MT5Manager
        try:
            manager_api = MT5Manager.ManagerAPI()
            connected = manager_api.Connect(host, int(login), password, Pump_All, 30000)
            manager_api.Disconnect()
            if not connected:
                return Response({
                    "success": False,
                    "message": f"Failed to connect to MT5 Manager. Check credentials or network."
                }, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response({
                "success": False,
                "message": f"Connection error: {str(e)}"
            }, status=status.HTTP_400_BAD_REQUEST)

        # 4️⃣ Save to database
        serializer = ManagerSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response({
                "success": True,
                "message": "Manager added successfully",
                "data": serializer.data
            }, status=status.HTTP_201_CREATED)

        return Response({
            "success": False,
            "message": "Invalid data",
            "errors": serializer.errors
        }, status=status.HTTP_400_BAD_REQUEST)
