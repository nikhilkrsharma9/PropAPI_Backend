from django.db import models
from django.utils import timezone

# Create your models here.
class Manager(models.Model):
    server = models.CharField(max_length=100, blank=True, null=True)
    login = models.BigIntegerField(blank=True, null=True)
    password = models.CharField(max_length=100, blank=True, null=True)
    is_working = models.BooleanField(default=False)
    api_key = models.CharField(max_length=100, blank=True, null=True)
    created_at = models.DateTimeField(default=timezone.now)

    # Optional: add fields to track local storage
    synced_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Manager {self.login} ({'Active' if self.is_working else 'Inactive'})"

class User(models.Model):
    # Fields from your first snippet
    firstName = models.CharField(max_length=100, blank=True, null=True)
    lastName = models.CharField(max_length=100, blank=True, null=True)
    email = models.EmailField(max_length=100, blank=True, null=True)
    phone = models.CharField(max_length=100, blank=True, null=True)
    phoneCountryCode = models.CharField(max_length=100, blank=True, null=True)
    address = models.CharField(max_length=100, blank=True, null=True)
    city = models.CharField(max_length=100, blank=True, null=True)
    state = models.CharField(max_length=100, blank=True, null=True)
    zipCode = models.CharField(max_length=100, blank=True, null=True)
    country = models.CharField(max_length=100, blank=True, null=True)
    countryCode = models.CharField(max_length=100, blank=True, null=True)
    password = models.CharField(max_length=100, blank=True, null=True)
    confirmPassword = models.CharField(max_length=100, blank=True, null=True)
    
    # Additional fields from JSON API response
    emailVerified = models.BooleanField(default=False)
    kycVerified = models.BooleanField(default=False)
    mt5Account = models.CharField(max_length=50, blank=True, null=True)
    masterPassword = models.CharField(max_length=50, blank=True, null=True)
    investorPassword = models.CharField(max_length=50, blank=True, null=True)
    accountSize = models.CharField(max_length=50, blank=True, null=True)
    availableBalance = models.CharField(max_length=50, blank=True, null=True)
    phase = models.IntegerField(default=0)
    depositBalance = models.CharField(max_length=50, blank=True, null=True)
    referalFromId = models.CharField(max_length=50, blank=True, null=True)
    referralFromUserId = models.CharField(max_length=50, blank=True, null=True)
    calculatedLoss = models.FloatField(default=0)
    lastEquity = models.FloatField(default=0)
    firstTrade = models.DateTimeField(blank=True, null=True)
    passedTradingDays = models.IntegerField(default=0)
    createdAt = models.DateTimeField(default=timezone.now)
    updatedAt = models.DateTimeField(default=timezone.now)
    version = models.IntegerField(default=0)

    def __str__(self):
        return f"{self.firstName} {self.lastName} ({self.email})"
    
    
class Challenge(models.Model):
    mt5Account = models.CharField(max_length=50, blank=True, null=True)
    type = models.CharField(max_length=50, blank=True, null=True)
    deposit = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    balance = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    phase = models.CharField(max_length=50, blank=True, null=True)
    reason = models.CharField(max_length=255, blank=True, null=True)
    status = models.CharField(max_length=50, blank=True, null=True)
    accountSize = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    leverage = models.IntegerField(blank=True, null=True)
    masterPassword = models.CharField(max_length=50, blank=True, null=True)
    investorPassword = models.CharField(max_length=50, blank=True, null=True)
    userId = models.CharField(max_length=50, blank=True, null=True)
    createdAt = models.DateTimeField(default=timezone.now)
    updatedAt = models.DateTimeField(default=timezone.now)
    version = models.CharField(max_length=50, blank=True, null=True)

    def __str__(self):
        return f"Challenge {self.mt5Account } - { self.id}"
    
class Deposit(models.Model):
    Deposit = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    Balance = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    MT5Account = models.CharField(max_length=50, blank=True, null=True)
    Status = models.CharField(max_length=50, blank=True, null=True)
    UserId = models.CharField(max_length=50, blank=True, null=True)
    Leverage = models.CharField(max_length=50, blank=True, null=True)
    GroupName = models.CharField(max_length=255, blank=True, null=True)
    AccountType = models.CharField(max_length=50, blank=True, null=True)
    DepositSS = models.CharField(max_length=255, blank=True, null=True)  # can be null
    CouponCode = models.CharField(max_length=50, blank=True, null=True)
    TransactionId = models.CharField(max_length=50, blank=True, null=True)
    ChallengeId = models.CharField(max_length=50, blank=True, null=True)
    Method = models.CharField(max_length=50, blank=True, null=True)
    AccountAllocated = models.BooleanField(default=False)
    CreatedAt = models.DateTimeField(default=timezone.now)
    UpdatedAt = models.DateTimeField(default=timezone.now)
    Version = models.CharField(max_length=50, blank=True, null=True)  # maps to "__v" in JSON

    def __str__(self):
        return f"Deposit {self.MT5Account} - {self.id}"