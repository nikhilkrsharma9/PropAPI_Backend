from rest_framework.views import APIView
from rest_framework.response import Response
import requests
from django.conf import settings
from django.utils import timezone
from ...serializers import *
from ...models import *
import random
from django.db import IntegrityError, transaction
import logging

logger = logging.getLogger(__name__)

BASE_URL = settings.BASE_URL
EXTERNAL_KEY = settings.EXTERNAL_KEY
API_KEY = settings.API_KEY


def generate_unique_mt5_account():
    """Safely generate a unique 7-digit mt5Account number."""
    for _ in range(1000):
        num = str(random.randint(1000000, 9999999))
        if not Challenge.objects.filter(mt5Account=num).exists():
            return num
    raise ValueError("Unable to generate unique MT5 account after 1000 attempts")


class AddDeposit(APIView):
    def post(self, request):
        logger.info("AddDeposit called with data: %s", request.data)

        data = request.data

        # --- API Key Validation ---
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            logger.warning("AddDeposit failed: Missing x-api-key")
            return Response({"error": "missing x-api-key"}, status=400)
        if XAPI_KEY != API_KEY:
            logger.warning("AddDeposit failed: Invalid x-api-key")
            return Response({"error": "invalid x-api-key"}, status=400)

        # --- Extract Payload Fields ---
        Manager_Index = data.get("managerIndex")
        UserId = data.get("userId")
        ChallengeId = data.get("challengeId")
        MT5Account = data.get("mt5Account")
        Status = data.get("status", "")
        # --- Validate User ---
        try:
            user = User.objects.get(id=UserId)
            logger.debug("User %s found", UserId)
        except User.DoesNotExist:
            logger.error("AddDeposit failed: User %s not found", UserId)
            return Response({"error": "User not found"}, status=404)
        # --- Validate Challenge ---
        if not ChallengeId:
            return Response({"error": "challengeId is required"}, status=400)
        try:
            challenge = Challenge.objects.get(id=ChallengeId, userId=user)
            logger.debug("Challenge %s found for user %s", ChallengeId, UserId)
        except Challenge.DoesNotExist:
            logger.error("AddDeposit failed: Challenge %s not found for user %s", ChallengeId, UserId)
            return Response({"error": "Challenge not found for this user"}, status=404)

        # --- Check Challenge Status ---
        if challenge.status and challenge.status.lower() == "closed":
            logger.warning("AddDeposit blocked: Challenge %s is CLOSED", ChallengeId)
            return Response({
                "error": "This challenge has been closed. Please create a new challenge before making a deposit."
            }, status=400)
        # payload from Challenge model    
        DepositAmount = challenge.deposit
        accountSize = challenge.accountSize
        AccountType = challenge.accountType
        Leverage = challenge.leverage
        GroupName = challenge.groupName
        CouponCode = challenge.couponCode
        TransactionId = challenge.transactionId
        Method = challenge.method
        DepositSS = challenge.depositSS

        logger.debug("AddDeposit payload parsed for userId=%s, challengeId=%s", UserId, ChallengeId)

        # --- Validate User ---
        try:
            user = User.objects.get(id=UserId)
            logger.debug("User %s found", UserId)
        except User.DoesNotExist:
            logger.error("AddDeposit failed: User %s not found", UserId)
            return Response({"error": "User not found"}, status=404)

        

        # --- Generate unique MT5 account if not provided ---
        if not MT5Account:
            logger.debug("Generating new MT5 account")
            MT5Account = generate_unique_mt5_account()

        headers = {"Content-Type": "application/json", "x-api-key": EXTERNAL_KEY}

        # --- External API 1: AddUser ---
        adduser_url = f"{BASE_URL}/api/mt5/Adduser"
        try:
            logger.info("Calling MT5 Adduser for account=%s", MT5Account)
            adduser = requests.post(
                adduser_url,
                json={
                    "Manager_Index": Manager_Index,
                    "MT5Account": MT5Account,
                    "Balance": float(accountSize),
                    "Leverage": Leverage,
                    "Group_Name": GroupName,
                    "Name": user.firstName or "User",
                },
                headers=headers,
                timeout=10
            )
            adduser_response = adduser.json()
            logger.info("MT5 Adduser response: %s", adduser_response)
        except Exception as e:
            logger.exception("MT5 AddUser failed: %s", e)
            return Response({"error": f"MT5 Adduser failed: {str(e)}"}, status=500)

        if adduser_response.get("status") != "success":
            logger.error("MT5 Adduser returned failure: %s", adduser_response)
            return Response({
                "error": "Failed to create MT5 account on server",
                "adduser_response": adduser_response
            }, status=400)

        mt5_data = adduser_response.get("data", {}) or {}
        MT5Account = mt5_data.get("MT5Account") or MT5Account

        # --- External API 2: Deposit accountSize ---
        depositbalance_url = f"{BASE_URL}/api/mt5/MakeDepositBalance"
        try:
            logger.info("Calling MT5 MakeDepositBalance for account=%s amount=%s", MT5Account, accountSize)
            depositbalance = requests.get(
                depositbalance_url,
                params={
                    "Manager_Index": Manager_Index,
                    "MT5Account": MT5Account,
                    "Amount": accountSize,
                },
                headers=headers,
                timeout=10
            )
            depositbalance_response = depositbalance.json()
            logger.info("MT5 MakeDepositBalance response: %s", depositbalance_response)
        except Exception as e:
            logger.exception("DepositBalance failed: %s", e)
            return Response({"error": f"DepositBalance failed: {str(e)}"}, status=500)

        if depositbalance_response.get("status") != "success":
            logger.error("DepositBalance failed: %s", depositbalance_response)
            return Response({
                "error": "Failed to deposit on MT5 server",
                "depositbalance_response": depositbalance_response
            }, status=400)

        # --- Save Deposit Locally ---
        logger.debug("Saving deposit locally for challenge %s", ChallengeId)

        deposit_data = {
            "deposit": DepositAmount,
            "accountSize": accountSize,
            "mt5Account": MT5Account,
            "managerIndex": Manager_Index,
            "status": Status or "Active",
            "userId": user.id,
            "leverage": Leverage,
            "groupName": GroupName,
            "accountType": AccountType,
            "depositSS": DepositSS,
            "couponCode": CouponCode,
            "challengeId": ChallengeId,
            "transactionId": TransactionId,
            "method": Method,
            "accountAllocated": True,
            "createdAt": timezone.now(),
            "updatedAt": timezone.now(),
            "version": 0
        }

        serializer = DepositSerializer(data=deposit_data)
        if not serializer.is_valid():
            logger.error("Deposit serializer error: %s", serializer.errors)
            return Response({"errors": serializer.errors}, status=400)

        with transaction.atomic():
            deposit_obj = serializer.save()
            logger.info("Deposit saved with id %s", deposit_obj.id)

            # Update Challenge
            challenge.mt5Account = MT5Account
            challenge.masterPassword = mt5_data.get("Master_Pwd") or "000"
            challenge.investorPassword = mt5_data.get("Investor_Pwd") or "000"
            challenge.deposit = float(DepositAmount)
            challenge.leverage = int(Leverage)
            challenge.accountSize = depositbalance_response.get("Amount")
            challenge.accountType = AccountType
            challenge.status = "Active"
            challenge.reason = "Approved"
            challenge.updatedAt = timezone.now()
            challenge.save()

            logger.info("Challenge %s updated with new MT5 account %s", ChallengeId, MT5Account)

        # --- Final Response ---
        logger.info("AddDeposit completed successfully for challenge %s", ChallengeId)

        response_data = {
            "depositId": deposit_obj.id,
            "userId": UserId,
            "challengeId": ChallengeId,
            "deposit": str(DepositAmount),
            "accountSize": str(accountSize),
            "mt5Account": MT5Account,
            "status": Status or "Active",
            "leverage": str(Leverage),
            "groupName": GroupName,
            "accountType": AccountType,
            "depositSS": DepositSS,
            "couponCode": CouponCode,
            "method": Method,
            "accountAllocated": True,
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
