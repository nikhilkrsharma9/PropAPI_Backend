from rest_framework import serializers
from .models import *

# serializer for User Model
class UserSerializer(serializers.ModelSerializer):
    # id = serializers.IntegerField(read_only=True)  # DB primary key
    class Meta:
        model = User
        fields = [
            # Fields from create payload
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
            
            # Fields from API response
            "emailVerified",
            "kycVerified",
            "mt5Account",
            "masterPassword",
            "investorPassword",
            "accountSize",
            "phase",
            "deposit",
            "referalFromId",
            "referralFromUserId",
            "calculatedLoss",
            "lastEquity",
            "firstTrade",
            "passedTradingDays",
            "profitableTradingDaysRequired",
            "createdAt",
            "updatedAt",
            "version",
        ]
        
class ManagerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Manager
        fields = '__all__'
        
class ChallengeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Challenge
        fields = '__all__'
        
class DepositSerializer(serializers.ModelSerializer):
    class Meta:
        model = Deposit
        fields = '__all__'
        
class TransactionsSerializer(serializers.ModelSerializer):
    class Meta:
        model = Transactions
        fields = '__all__'