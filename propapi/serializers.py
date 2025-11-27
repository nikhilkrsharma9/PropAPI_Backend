from rest_framework import serializers
from .models import *


# --- User Serializer ---
class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id",
            "firstName",
            "lastName",
            "email",
            "phone",
            "phoneCountryCode",
            "address",
            "city",
            "state",
            "zipCode",
            "country",
            "countryCode",
            "password",
            "confirmPassword",
            "emailVerified",
            "kycVerified",
            # Removed mt5Account, passwords, accountSize, phase, deposit (now in Challenge)
            "referalFromId",
            "referralFromUserId",
            "calculatedLoss",
            "lastEquity",
            "firstTrade",
            "tradingDays",
            "profitableDays",
            "createdAt",
            "updatedAt",
            "version",
        ]


# --- Manager Serializer ---
class ManagerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Manager
        fields = '__all__'


# --- Challenge Serializer ---
class ChallengeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Challenge
        fields = [
            "id",
            "userId",
            "mt5Account",
            "groupName",
            "demoOrLive",
            "deposit",
            "couponAppliedTF",
            "couponCode",
            "depositSS",
            "method",
            "transactionId",
            "phase",
            "reason",
            "status",
            "accountSize",
            "accountType",
            "leverage",
            "masterPassword",
            "investorPassword",
            "tradingDays",
            "profitableDays",
            "createdAt",
            "updatedAt",
            "version",
        ]


# --- Deposit Serializer ---
class DepositSerializer(serializers.ModelSerializer):
    class Meta:
        model = Deposit
        fields = '__all__'


# --- Transactions Serializer ---
class TransactionsSerializer(serializers.ModelSerializer):
    class Meta:
        model = Transactions
        fields = '__all__'

# --= Coupons ---
class CouponSerializer(serializers.ModelSerializer):
    class Meta:
        model = Coupon
        fields = "__all__"