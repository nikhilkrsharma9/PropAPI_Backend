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
        return f"{self.id}  -> {self.login} ({'Active' if self.is_working else 'Inactive'})"
    class Meta:
        ordering = ['id']  # ascending order by ID (oldest first)
  
  
# This model is for Storing User Details
# Its get updated after making a deposit by Deposit_views      
class User(models.Model):
    # Fields from your first snippet
    firstName = models.CharField(max_length=100, blank=True, null=True)
    lastName = models.CharField(max_length=100, blank=True, null=True)
    email = models.EmailField(max_length=100,unique=True ,blank=True, null=True)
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
    mt5Account = models.CharField(max_length=50,unique=True, blank=True, null=True)
    masterPassword = models.CharField(max_length=50, blank=True, null=True)
    investorPassword = models.CharField(max_length=50, blank=True, null=True)
    accountSize = models.CharField(max_length=50, blank=True, null=True)
    accountType = models.CharField(max_length=50, blank=True, null=True)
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
   
# before Deposit in a user account a Challenge needs to be created, then using userId and challengeId from Database a deposit can be created 
class Challenge(models.Model):
    userId = models.ForeignKey(User, on_delete=models.CASCADE, related_name='challenges')
    mt5Account = models.CharField(max_length=50, blank=True, null=True)
    demoOrLive = models.CharField(max_length=50, blank=True, null=True)
    deposit = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    
    phase = models.CharField(max_length=50, blank=True, null=True)
    reason = models.CharField(max_length=255, blank=True, null=True)
    status = models.CharField(max_length=50, blank=True, null=True)
    accountSize = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    accountType = models.CharField(max_length=50, blank=True, null=True)
    leverage = models.IntegerField(blank=True, null=True)
    masterPassword = models.CharField(max_length=50, blank=True, null=True)
    investorPassword = models.CharField(max_length=50, blank=True, null=True)
    createdAt = models.DateTimeField(default=timezone.now)
    updatedAt = models.DateTimeField(default=timezone.now)
    version = models.CharField(max_length=50, blank=True, null=True)
    def __str__(self):
        return f"Challenge {self.mt5Account } - { self.id} - {self.type}"
    
    
# after userId and challengeId , the deposit can be created for that. 
# It also create a mt5Account in local then server, and makes update the creadetials in Deposit, Challenge, User, Transactions database
class Deposit(models.Model):    
    userId = models.ForeignKey(User, on_delete=models.CASCADE, related_name='deposits')
    challengeId = models.ForeignKey(Challenge, on_delete=models.CASCADE, related_name='deposits')
    deposit = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    accountSize = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    mt5Account = models.CharField(max_length=50, blank=True, null=True)
    status = models.CharField(max_length=50, blank=True, null=True)
    leverage = models.CharField(max_length=50, blank=True, null=True)
    groupName = models.CharField(max_length=255, blank=True, null=True)
    accountType = models.CharField(max_length=50, blank=True, null=True)
    depositSS = models.CharField(max_length=255, blank=True, null=True)  # can be null
    couponCode = models.CharField(max_length=50, blank=True, null=True)
    transactionId = models.CharField(max_length=50, blank=True, null=True)
    method = models.CharField(max_length=50, blank=True, null=True)
    accountAllocated = models.BooleanField(default=False)
    createdAt = models.DateTimeField(default=timezone.now)
    updatedAt = models.DateTimeField(default=timezone.now)
    version = models.CharField(max_length=50, blank=True, null=True)  # maps to "__v" in JSON
    def __str__(self):
        return f"Deposit {self.id} - {self.userId.firstName} - {self.mt5Account}"
  
  
# It keeps current and previews all created mt5Accounts and deposit data for a user .
# It gets updated after every new deposit.
class Transactions(models.Model):
    userId = models.ForeignKey(User, on_delete=models.CASCADE, related_name='mt5accounts')
    mt5Account = models.CharField(max_length=50, blank=True, null=True)
    accountType = models.CharField(max_length=50,blank=True, null=True)
    phase = models.CharField(max_length=50,blank=True, null=True)
    deposit=models.CharField(max_length=50,blank=True, null=True)
    accountSize=models.CharField(max_length=50,blank=True, null=True)
    status=models.CharField(max_length=50,blank=True, null=True)
    dailyLoss = models.CharField(max_length=50,blank=True, null=True)
    overAllLoss = models.CharField(max_length=50,blank=True, null=True)
    dailyLossDate = models.DateField(default=timezone.now)
    createdAt = models.DateTimeField(default=timezone.now)
    updatedAt = models.DateTimeField(default=timezone.now)
    #live or demo
    demoOrLive = models.CharField(max_length=50,blank=True, null=True)
    def __str__(self):
        return f"Transaction -{self.id} ||  User-{self.userId.firstName} || mt5Account {self.mt5Account} "

    
class AccountTypeLimits(models.Model):
    ACCOUNT_CHOICES = [
        ("Basic", "Basic"),
        ("Silver", "Silver"),
        ("Gold", "Gold"),
    ]
    PHASE_CHOICES = [
        (1, "Phase 1"),
        (2, "Phase 2"),
        (3, "Phase 3"),
    ]
    accountType = models.CharField(max_length=20, choices=ACCOUNT_CHOICES)
    phase = models.IntegerField(default =None,choices=PHASE_CHOICES)
    maxProfit = models.FloatField(null=True, blank=True)       # e.g., 3, 4, 5%
    overAllLossLimit = models.FloatField(null=True, blank=True)  # e.g., 8, 10%
    dailyLossLimit = models.FloatField(null=True, blank=True)    # e.g., 5%
    updatedAt = models.DateTimeField(default=timezone.now)
    class Meta:
        unique_together = ("accountType", "phase")  # ensures one record per accountType-phase combo
    def __str__(self):
        return f"{self.accountType} | Phase {self.phase} | MaxProfit: {self.maxProfit}%, OverallLoss: {self.overAllLossLimit}%, DailyLoss: {self.dailyLossLimit}%"

    
class TradingDays(models.Model):
    userId = models.ForeignKey(User, on_delete=models.CASCADE, related_name='tradingdays')
    challengeId = models.ForeignKey(Challenge, on_delete=models.CASCADE, related_name='tradingdays')
    mt5Account = models.CharField(max_length=50,blank=True, null=True)
    accountType=models.CharField(max_length=50,blank=True, null=True) 
    accountSize=models.CharField(max_length=50,blank=True, null=True)
    deposit=models.CharField(max_length=50,blank=True, null=True)
    profitNLoss=models.CharField(max_length=50,blank=True, null=True)
    date = models.DateTimeField(default=timezone.now)
    createdAt = models.DateTimeField(default=timezone.now)
    updatedAt = models.DateTimeField(default=timezone.now)