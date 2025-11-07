from django.utils import timezone
import uuid
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from ...models import User
from ...serializers import UserSerializer
from django.conf import settings
API_KEY = settings.API_KEY

class CreateUserAccount(APIView):
    def post(self, request):
        # API_KEY
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error":"missing x-api-key"},status=400)
        if not XAPI_KEY==API_KEY:
            return Response({"error":"invalid x-api-key"},status=400)
        
        serializer = UserSerializer(data=request.data)
        if serializer.is_valid():
            # Save the user normally
            user = serializer.save(
                createdAt=timezone.now(),
                updatedAt=timezone.now()
            )

            # Prepare filtered response
            response_data = {
                "userId": user.id,
                "firstName": user.firstName,
                "lastName": user.lastName,
                "email": user.email,
                "phone": user.phone,
                "country": user.country,
                "state": user.state,
                "city": user.city,
                "zipCode": user.zipCode,
                "address": user.address,
                "password": user.password,
                "emailVerified": user.emailVerified,
                "kycVerified": user.kycVerified,
                "mt5Account": user.mt5Account or "000",
                "masterPassword": user.masterPassword or "000",
                "investorPassword": user.investorPassword or "000",
                "accountSize": user.accountSize or "000",
                "phase": user.phase,
                "deposit": user.deposit or "000",
                "referalFromId": user.referalFromId or "undefined",
                "referralFromUserId": user.referralFromUserId,
                "calculatedLoss": user.calculatedLoss,
                "lastEquity": user.lastEquity,
                "firstTrade": user.firstTrade,
                "passedTradingDays": user.passedTradingDays,
                "profitableTradingDaysRequired":user.profitableTradingDaysRequired,
                "createdAt": user.createdAt.isoformat(),
                "updatedAt": user.updatedAt.isoformat(),
                "version": user.version
            }

            return Response({
                "msg": "User created successfully",
                "user": response_data,
                "status": True
            }, status=status.HTTP_201_CREATED)

        return Response({
            "msg": "Validation failed",
            "errors": serializer.errors,
            "status": False
        }, status=status.HTTP_400_BAD_REQUEST)
