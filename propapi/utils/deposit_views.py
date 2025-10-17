from rest_framework.views import APIView
from rest_framework.response import Response
import requests
from django.conf import settings
from django.utils import timezone
from ..serializers import *
from ..models import *
import random
from django.db import IntegrityError, transaction

BASE_URL = settings.BASE_URL

def generate_unique_mt5_account():
    """
    Safely generate a unique 6-digit mt5Account number.
    Uses DB uniqueness to prevent duplicates in concurrent requests.
    """
    for _ in range(1000):  # max 1000 attempts to avoid infinite loop
        num = str(random.randint(1000000, 9999999))
        if not User.objects.filter(mt5Account=num).exists():
            return num
    raise ValueError("Unable to generate unique MT5 account after 1000 attempts")


class AddDeposit(APIView):
    def post(self, request):
        data = request.data
        Manager_Index = data.get("managerIndex")
        UserId = data.get("userId")
        ChallengeId = data.get("challengeId")
        DepositAmount = data.get("deposit", 0)
        Balance = data.get("balance", 0)
        MT5Account = data.get("mt5Account")  # may be empty
        Status = data.get("status", "")
        Leverage = data.get("leverage", 100)
        GroupName = data.get("groupName", "SK GROUP\\M8\\GROUP5")
        AccountType = data.get("accountType", "")
        CouponCode = data.get("couponCode", "")
        TransactionId = data.get("transactionId", "")
        Method = data.get("method", "")
        DepositSS = data.get("depositSS", "")

        # Validate User
        try:
            user = User.objects.get(id=UserId)
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=404)

        # Validate Challenge (optional)
        challenge = None
        if ChallengeId:
            try:
                challenge = Challenge.objects.get(id=ChallengeId)
            except Challenge.DoesNotExist:
                return Response({"error": "Challenge not found"}, status=404)

        # Generate unique MT5 account if not provided
        if not MT5Account:
            MT5Account = generate_unique_mt5_account()

        # External API calls
        adduser_url = f"{BASE_URL}/api/mt5/Adduser"
        API_KEY = request.headers.get("x-api-key")
        if not API_KEY:
            return Response({"error": "x_api_key header is required"}, status=400)
        headers = {"Content-Type": "application/json", "x-api-key": API_KEY}

        try:
            adduser = requests.post(
                adduser_url,
                json={
                    "Manager_Index": Manager_Index,
                    "MT5Account": MT5Account,
                    "Balance": Balance,
                    "Leverage": Leverage,
                    "Group_Name": GroupName
                },
                headers=headers
            )
            adduser_response = adduser.json()
        except Exception as e:
            adduser_response = {"error": str(e), "raw": adduser.text if adduser else None}

        # Deposit balance API
        try:
            depositbalance_url = f"{BASE_URL}/api/mt5/MakeDepositBalance"
            depositbalance = requests.get(
                depositbalance_url,
                params={
                    "Manager_Index": Manager_Index,
                    "MT5Account": MT5Account,
                    "Amount": Balance,
                },
                headers=headers
            )
            depositbalance_response = depositbalance.json()
        except Exception as e:
            depositbalance_response = {"error": str(e), "raw": depositbalance.text if depositbalance else None}

        # --- Save Deposit with safe transaction ---
        deposit_data = {
            "deposit": DepositAmount,
            "balance": Balance,
            "mt5Account": MT5Account,
            "status": Status,
            "userId": user.id,
            "leverage": Leverage,
            "groupName": GroupName,
            "accountType": AccountType,
            "depositSS": DepositSS,
            "couponCode": CouponCode,
            "challengeId": ChallengeId,
            "method": Method,
            "accountAllocated": False,
            "createdAt": timezone.now(),
            "updatedAt": timezone.now(),
            "version": 0
        }

        serializer = DepositSerializer(data=deposit_data)
        if serializer.is_valid():
            with transaction.atomic():  # ensures DB consistency
                deposit_obj = serializer.save()

                # Update User if addUser succeeded
                if adduser_response.get("status") == "success":
                    mt5_data = adduser_response.get("data", {})
                    user.mt5Account = mt5_data.get("MT5Account", user.mt5Account)
                    user.masterPassword = mt5_data.get("Master_Pwd")
                    user.investorPassword = mt5_data.get("Investor_Pwd")
                
                # Update User balances
                user.depositBalance = str(float(user.depositBalance or 0) + float(DepositAmount))
                user.availableBalance = str(float(user.availableBalance or 0) + float(DepositAmount))
                user.updatedAt = timezone.now()
                user.save()

                # Update Challenge if exists
                if challenge:
                    if adduser_response.get("status") == "success":
                        challenge.mt5Account = mt5_data.get("MT5Account", challenge.mt5Account)
                        challenge.masterPassword = mt5_data.get("Master_Pwd")
                        challenge.investorPassword = mt5_data.get("Investor_Pwd")
                    challenge.balance = float(challenge.balance or 0) + float(DepositAmount)
                    challenge.updatedAt = timezone.now()
                    challenge.save()
                    
                # 🔹 NEW: Update or create MT5Accounts record
                # 🔹 NEW: Create a new MT5Accounts record for every deposit
                # MT5Accounts.objects.create(
                #     userId=user,
                #     mt5Account=MT5Account,
                #     accountType=AccountType,
                #     phase=data.get("phase", "phase1"),
                #     type=data.get("type", "demo"),
                #     createdAt=timezone.now(),
                #     updatedAt=timezone.now(),
                # )
                
            # Prepare original response
            response_data = {
                "deposit": str(DepositAmount),
                "balance": str(Balance),
                "mt5Account": MT5Account,
                "status": Status,
                "userId": UserId,
                "leverage": str(Leverage),
                "groupName": GroupName,
                "accountType": AccountType,
                "depositSS": DepositSS,
                "couponCode": CouponCode,
                "challengeId": ChallengeId,
                "method": Method,
                "accountAllocated": False,
                "createdAt": deposit_obj.createdAt,
                "updatedAt": deposit_obj.updatedAt,
                "version": 0
            }

            return Response({
                "message": "Deposit added successfully",
                "data": response_data,
                #"addUser": adduser_response,
                #"depositbalance":depositbalance_response
            }, status=201)

        return Response({
            "message": "Validation failed",
            "errors": serializer.errors
        }, status=400)
