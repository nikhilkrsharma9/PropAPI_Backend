from rest_framework.views import APIView
from rest_framework.response import Response
import requests
from django.conf import settings
from django.utils import timezone
from ...serializers import *
from ...models import *
import random
from django.db import IntegrityError, transaction

BASE_URL = settings.BASE_URL
EXTERNAL_KEY = settings.EXTERNAL_KEY
API_KEY = settings.API_KEY


def generate_unique_mt5_account():
    """Safely generate a unique 7-digit mt5Account number."""
    for _ in range(1000):
        num = str(random.randint(1000000, 9999999))
        if not User.objects.filter(mt5Account=num).exists():
            return num
    raise ValueError("Unable to generate unique MT5 account after 1000 attempts")


class AddDeposit(APIView):
    def post(self, request):
        data = request.data
        # API_KEY
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error":"missing x-api-key"},status=400)
        if not XAPI_KEY==API_KEY:
            return Response({"error":"invalid x-api-key"},status=400)

        Manager_Index = data.get("managerIndex")
        UserId = data.get("userId")
        ChallengeId = data.get("challengeId")
        DepositAmount = data.get("deposit", 0)
        Balance = data.get("balance", 0)
        MT5Account = data.get("mt5Account")
        Status = data.get("status", "")
        Leverage = data.get("leverage", 100)
        GroupName = data.get("groupName", "SK GROUP\\M8\\GROUP5")
        AccountType = data.get("accountType", "")
        CouponCode = data.get("couponCode", "")
        TransactionId = data.get("transactionId", "")
        Method = data.get("method", "")
        DepositSS = data.get("depositSS", "")

        # --- Validate User ---
        try:
            user = User.objects.get(id=UserId)
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=404)

        # --- Validate Challenge (optional) ---
        challenge = None
        if ChallengeId:
            try:
                challenge = Challenge.objects.get(id=ChallengeId, userId=user)
            except Challenge.DoesNotExist:
                return Response({"error": "Challenge not found for this user"}, status=404)

            # ✅ FIXED: Use value comparison, not object identity
            if challenge.status.lower() == "closed":
                return Response({
                    "error": "This challenge has been closed. Please create a new challenge before making a deposit."
                }, status=400)

        # --- Generate unique MT5 account if not provided ---
        if not MT5Account:
            MT5Account = generate_unique_mt5_account()

        # --- Get API Key ---
        # API_KEY = request.headers.get("x-api-key")
        # if not API_KEY:
        #     return Response({"error": "x-api-key header is required"}, status=400)

        headers = {"Content-Type": "application/json", "x-api-key": EXTERNAL_KEY}

        # --- External API 1: AddUser ---
        adduser_url = f"{BASE_URL}/api/mt5/Adduser"
        try:
            adduser = requests.post(
                adduser_url,
                json={
                    "Manager_Index": Manager_Index,
                    "MT5Account": MT5Account,
                    "Balance": Balance,
                    "Leverage": Leverage,
                    "Group_Name": GroupName,
                    "Name": user.firstName,
                },
                headers=headers,
                timeout=10
            )
            adduser_response = adduser.json()
        except Exception as e:
            return Response({"error": f"MT5 Adduser failed: {str(e)}"}, status=500)

        # --- Check Adduser success ---
        if adduser_response.get("status") != "success":
            return Response({
                "error": "Failed to create MT5 account on server",
                "adduser_response": adduser_response
            }, status=400)

        # --- Extract MT5 data from server ---
        mt5_data = adduser_response.get("data", {})
        MT5Account = mt5_data.get("MT5Account")
        if not MT5Account:
            return Response({"error": "MT5 account not returned from server"}, status=400)

        # --- External API 2: Deposit Balance ---
        depositbalance_url = f"{BASE_URL}/api/mt5/MakeDepositBalance"
        try:
            depositbalance = requests.get(
                depositbalance_url,
                params={
                    "Manager_Index": Manager_Index,
                    "MT5Account": MT5Account,
                    "Amount": Balance,
                },
                headers=headers,
                timeout=10
            )
            depositbalance_response = depositbalance.json()
        except Exception as e:
            return Response({"error": f"DepositBalance failed: {str(e)}"}, status=500)

        # --- Check DepositBalance success ---
        if depositbalance_response.get("status") != "success":
            return Response({
                "error": "Failed to deposit on MT5 server",
                "depositbalance_response": depositbalance_response
            }, status=400)

        # --- Save Deposit locally ---
        deposit_data = {
            "deposit": DepositAmount,
            "accountSize": Balance,
            "mt5Account": MT5Account,
            "managerIndex": Manager_Index,
            "status": Status,
            "userId": user.id,
            "leverage": Leverage,
            "groupName": GroupName,
            "accountType": AccountType,
            "depositSS": DepositSS,
            "couponCode": CouponCode,
            "challengeId": ChallengeId,
            "transactionId": TransactionId,
            "method": Method,
            "accountAllocated": False,
            "createdAt": timezone.now(),
            "updatedAt": timezone.now(),
            "version": 0
        }

        serializer = DepositSerializer(data=deposit_data)
        if not serializer.is_valid():
            return Response({"errors": serializer.errors}, status=400)

        with transaction.atomic():
            deposit_obj = serializer.save()

            # --- Update User ---
            user.mt5Account = MT5Account
            user.masterPassword = mt5_data.get("Master_Pwd")
            user.investorPassword = mt5_data.get("Investor_Pwd")
            user.deposit = float(DepositAmount)
            user.accountSize = depositbalance_response.get("Amount")
            user.accountType = AccountType
            user.updatedAt = timezone.now()
            user.save()

            # --- Update Challenge if applicable ---
            if challenge:
                challenge.mt5Account = MT5Account
                challenge.masterPassword = mt5_data.get("Master_Pwd")
                challenge.investorPassword = mt5_data.get("Investor_Pwd")
                challenge.deposit = float(DepositAmount)
                challenge.accountSize = depositbalance_response.get("Amount")
                challenge.accountType = AccountType
                challenge.status = "Active"
                challenge.reason = "Approved"
                challenge.updatedAt = timezone.now()
                challenge.save()

        # --- Final Response ---
        response_data = {
            "depositId": deposit_obj.id,
            "userId": UserId,
            "challengeId": ChallengeId,
            "deposit": str(DepositAmount),
            "accountSize": str(Balance),
            "mt5Account": MT5Account,
            "status": Status,
            "leverage": str(Leverage),
            "groupName": GroupName,
            "accountType": AccountType,
            "depositSS": DepositSS,
            "couponCode": CouponCode,
            "method": Method,
            "accountAllocated": False,
            "createdAt": deposit_obj.createdAt,
            "updatedAt": deposit_obj.updatedAt,
            "version": 0
        }

        return Response({
            "message": "Deposit added successfully",
            "data": response_data,
            "adduser_response": adduser_response,
            "depositbalance_response": depositbalance_response
        }, status=201)
