from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.db.models import Prefetch
from django.conf import settings
from ...models import User, Challenge, Deposit
from django.conf import settings
API_KEY=settings.API_KEY

# ---- Serialize User ----
def getUser(user):
    # Get one (latest) deposit for this user
    deposit = user.deposits.order_by("-createdAt").first()

    return {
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
        "phase": user.phase,
        "mt5Account": user.mt5Account,
        "masterPassword": user.masterPassword,
        "investorPassword": user.investorPassword,
        "accountType": user.accountType,
        "accountSize": user.accountSize,
        "deposit": user.deposit,
        "referralFromUserId": user.referralFromUserId, 
        "calculatedLoss": user.calculatedLoss,
        "lastEquity": user.lastEquity,
        "firstTrade": user.firstTrade,
        "passedTradingDays": user.passedTradingDays,
        "profitableTradingDaysRequired": user.profitableTradingDaysRequired,
        "createdAt": user.createdAt,

        # ✅ Merge deposit info directly
        "groupName": deposit.groupName if deposit else None,
        "managerIndex": deposit.managerIndex if deposit else None,
        "leverage": deposit.leverage if deposit else None,
    }
    
# ---- Serialize Challenge ----
def getChallenge(challenge):
    return {
        "challengeId": challenge.id,
        "mt5Account": challenge.mt5Account,
        "demoOrLive": challenge.demoOrLive,
        "deposit": challenge.deposit,
        "phase": challenge.phase,
        "status": challenge.status,
        "accountType": challenge.accountType,
        "accountSize": challenge.accountSize,
        "reason": challenge.reason,
        "leverage": challenge.leverage,
        "createdAt": challenge.createdAt,
        "updatedAt": challenge.updatedAt,
        "user": getUser(challenge.userId) if challenge.userId else None,
    }

# ---- Main API ----
class getAllChallenges(APIView):
    def get(self, request): # ✅ changed to POST so we can accept payload
        
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error":"missing x-api-key"},status=400)
        if not XAPI_KEY==API_KEY:
            return Response({"error":"invalid x-api-key"},status=400)
        try:
            filter_by = request.query_params.get("filterBy", None)

            # Base queryset
            deposits_prefetch = Prefetch(
                "deposits",
                queryset=Deposit.objects.only("groupName", "managerIndex", "leverage", "createdAt")
            )

            challenges = (
                Challenge.objects
                .select_related("userId")
                .prefetch_related(deposits_prefetch)
                .order_by("createdAt")  # ascending
            )

            # ✅ Apply filter if provided
            if filter_by:
                challenges = challenges.filter(status__iexact=filter_by)

            data = [getChallenge(ch) for ch in challenges]

            return Response(
                {"status": True, "count": len(data), "data": data},
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            return Response(
                {"status": False, "message": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
