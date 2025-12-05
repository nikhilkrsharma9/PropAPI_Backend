from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.db.models import Prefetch
from django.conf import settings
from ...models import User, Challenge, Deposit

API_KEY = settings.API_KEY


# -------------------------------------
# Serialize User (ONLY real user fields)
# -------------------------------------
def getUser(user):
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
        "emailVerified": user.emailVerified,
        "kycVerified": user.kycVerified,
        "referralFromUserId": user.referralFromUserId,
        "createdAt": user.createdAt,
        "updatedAt": user.updatedAt,
    }


# -------------------------------------
# Serialize a Challenge (NEW MODEL FORMAT)
# -------------------------------------
def getChallenge(challenge):
    # latest deposit for this challenge
    deposit = challenge.deposits.order_by("-createdAt").first()

    return {
        "challengeId": challenge.id,
        "userId": challenge.userId.id,
        "user": getUser(challenge.userId),

        # MT5 & account information (moved from user → challenge)
        "mt5Account": challenge.mt5Account,
        "demoOrLive": challenge.demoOrLive,
        "accountType": challenge.accountType,
        "accountSize": challenge.accountSize,
        "deposit": challenge.deposit,
        "leverage": challenge.leverage,

        # Challenge lifecycle
        "phase": challenge.phase,
        "status": challenge.status,
        "reason": challenge.reason,

        # Requirements
        "requiredTradingDays": challenge.tradingDays,
        "requiredProfitableDays": challenge.profitableDays,

        # ------------------------------------
        # CONSISTENCY RULES (NEW MODEL FIELDS)
        # ------------------------------------
        "consistencyRequiredTF": challenge.consistencyRequiredTF,
        "consistencyDaysRequired": challenge.consistencyDays,
        "consistencyMinRange": str(challenge.consistencyMinRange),
        "consistencyMaxRange": str(challenge.consistencyMaxRange),
        "consistencyBroken": challenge.consistencyBroken,

        # Deposit info (challenge-wise)
        "groupName": deposit.groupName if deposit else None,
        "managerIndex": deposit.managerIndex if deposit else None,
        "depositLeverage": deposit.leverage if deposit else None,

        "createdAt": challenge.createdAt,
        "updatedAt": challenge.updatedAt,
    }


# -------------------------------------
# MAIN API — Get All Challenges
# -------------------------------------
class getAllChallenges(APIView):
    def get(self, request):

        # API key validation
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error": "missing x-api-key"}, status=400)
        if XAPI_KEY != API_KEY:
            return Response({"error": "invalid x-api-key"}, status=400)

        try:
            filter_by = request.query_params.get("filterBy", None)

            # Prefetch deposits LINKED TO CHALLENGE, not user
            deposits_prefetch = Prefetch(
                "deposits",
                queryset=Deposit.objects.only("groupName", "managerIndex", "leverage", "createdAt")
            )

            challenges = (
                Challenge.objects
                .select_related("userId")
                .prefetch_related(deposits_prefetch)
                .order_by("-createdAt")
            )

            # Filter by status if provided
            if filter_by:
                challenges = challenges.filter(status__iexact=filter_by)

            # Serialize all
            data = [getChallenge(c) for c in challenges]

            return Response(
                {"status": True, "count": len(data), "data": data},
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            return Response(
                {"status": False, "message": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
