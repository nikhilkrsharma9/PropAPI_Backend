from rest_framework.views import APIView
from rest_framework.response import Response
import requests
from django.conf import settings
BASE_URL = settings.BASE_URL

class AddDeposit(APIView):
    def post(self, request):
        data = request.data
        Manager_Index = data.get("Manager_Index")
        Deposit = data.get("Deposit", 0)
        Balance = data.get("Balance", 0)
        MT5Account = data.get("MT5Account", 0)
        Status = data.get("Status", "")
        UserId = data.get("UserId", "")
        Leverage = data.get("Leverage", 100)
        GroupName = data.get("GroupName", "SK GROUP\\M8\\GROUP5")
        AccountType = data.get("AccountType", "")
        CouponCode = data.get("CouponCode", "")
        TransactionId = data.get("TransactionId", "")
        Method = data.get("Method", "")
        DepositSS = data.get("DepositSS", "")
        ChallengeId = data.get("ChallengeId", "")
# API url and key
        # add user
        adduser_url = BASE_URL + "/api/mt5/Adduser"
        API_KEY = settings.API_KEY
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
        return Response({
            "msg": "AddUser + DepositBalance completed",
            "AddUser": adduser_response,
            "DepositBalance": depositbalance_response,
            #"Deposit":depositcredit_response
        })