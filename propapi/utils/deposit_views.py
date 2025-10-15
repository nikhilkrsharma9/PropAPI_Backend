from rest_framework.views import APIView
from rest_framework.response import Response
import requests
from django.conf import settings
from datetime import datetime
from ..serializers import * 
from ..models import *
BASE_URL = settings.BASE_URL

class AddDeposit(APIView):
    def post(self, request):
        data = request.data
        Manager_Index = data.get("managerIndex")
        Deposit = data.get("deposit", 0)
        Balance = data.get("balance", 0)
        MT5Account = data.get("mt5Account", 0)
        Status = data.get("status", "")
        UserId = data.get("userId", "")
        Leverage = data.get("leverage", 100)
        GroupName = data.get("groupName", "SK GROUP\\M8\\GROUP5")
        AccountType = data.get("accountType", "")
        CouponCode = data.get("couponCode", "")
        TransactionId = data.get("transactionId", "")
        Method = data.get("method", "")
        DepositSS = data.get("depositSS", "")
        ChallengeId = data.get("challengeId", "")
        # API url and key
        # add user
        adduser_url = BASE_URL + "/api/mt5/Adduser"
        # --- Use API key from request header ---
        API_KEY = request.headers.get("x-api-key")  # <-- from Postman
        if not API_KEY:
            return Response({"error": "x_api_key header is required"}, status=400)
        headers = {
            "Content-Type": "application/json",
            "x-api-key": API_KEY
        }
        try:
            adduser = requests.post(
                adduser_url,
                json={
                    "Manager_Index": Manager_Index,
                    "MT5Account": MT5Account,
                    "Balance": Balance,
                    "Leverage": Leverage,
                    "Group_Name": GroupName
                },headers=headers
            )
            adduser_response = adduser.json()
        except Exception as e:
            adduser_response = {"error": str(e), "raw": adduser.text if adduser else None}
        # depositbalance
        try:
            depositbalance_url = BASE_URL + "/api/mt5/MakeDepositBalance"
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
         # depositcredit
        # try:
        #     depositcredit_url = BASE_URL + "/api/mt5/MakeDepositCredit"
        #     depositcredit = requests.get(
        #         depositcredit_url,
        #         params={
        #             "Manager_Index": Manager_Index,
        #             "MT5Account": MT5Account,
        #             "Amount": Deposit,
        #         },
        #         headers=headers
        #     )
        #     depositcredit_response = depositcredit.json()
        # except Exception as e:
        #     depositcredit_response = {"error": str(e), "raw": depositcredit.text if depositcredit else None}   
        
        response_data = {
            "deposit": str(Deposit),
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
            "userId": UserId,
            "createdAt": timezone.now(),
            "updatedAt": timezone.now(),
            "version": 0
        }
        serializer = DepositSerializer(data=response_data)
        if serializer.is_valid():
            serializer.save()
        
        return Response({
            "message": "Deposit added successfully",
            "data": response_data
            #"Deposit":depositcredit_response
        })