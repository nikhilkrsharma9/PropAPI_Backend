from django.db import models
from django.utils import timezone
from decimal import Decimal


# --- Manager Model ---
class Manager(models.Model):
    server = models.CharField(max_length=100, blank=True, null=True, db_index=True)
    login = models.BigIntegerField(blank=True, null=True, db_index=True)
    password = models.CharField(max_length=100, blank=True, null=True)
    is_working = models.BooleanField(default=False, db_index=True)
    api_key = models.CharField(max_length=100, blank=True, null=True, db_index=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    synced_at = models.DateTimeField(auto_now=True, db_index=True)

    def __str__(self):
        return f"{self.id} -> {self.login} ({'Active' if self.is_working else 'Inactive'})"

    class Meta:
        ordering = ['id']


#   ---- Admin Settings to be added or changed ----
class AdminSettings(models.Model):
    manualLiveUpgradeTF = models.BooleanField(default=False)

# --- User Model ---
class User(models.Model):
    firstName = models.CharField(max_length=100, blank=True, null=True, db_index=True)
    lastName = models.CharField(max_length=100, blank=True, null=True, db_index=True)
    email = models.EmailField(max_length=100, unique=True, blank=True, null=True, db_index=True)
    phone = models.CharField(max_length=100, blank=True, null=True, db_index=True)
    phoneCountryCode = models.CharField(max_length=100, blank=True, null=True, db_index=True)
    address = models.CharField(max_length=100, blank=True, null=True, db_index=True)
    city = models.CharField(max_length=100, blank=True, null=True, db_index=True)
    state = models.CharField(max_length=100, blank=True, null=True, db_index=True)
    zipCode = models.CharField(max_length=100, blank=True, null=True, db_index=True)
    country = models.CharField(max_length=100, blank=True, null=True, db_index=True)
    countryCode = models.CharField(max_length=100, blank=True, null=True, db_index=True)
    password = models.CharField(max_length=100, blank=True, null=True)
    confirmPassword = models.CharField(max_length=100, blank=True, null=True)
    emailVerified = models.BooleanField(default=False, db_index=True)
    kycVerified = models.BooleanField(default=False, db_index=True)
    referalFromId = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    referralFromUserId = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    calculatedLoss = models.FloatField(default=0, db_index=True)
    lastEquity = models.FloatField(default=0, db_index=True)
    firstTrade = models.DateTimeField(blank=True, null=True, db_index=True)
    tradingDays = models.IntegerField(default=0, db_index=True)
    profitableDays = models.IntegerField(default=0)
    createdAt = models.DateTimeField(default=timezone.now, db_index=True)
    updatedAt = models.DateTimeField(default=timezone.now, db_index=True)
    version = models.IntegerField(default=0, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=['firstName', 'lastName']),
            models.Index(fields=['email', 'phone']),
        ]

    def __str__(self):
        return f"{self.firstName} {self.lastName} ({self.email})"


class Challenge(models.Model):
    userId = models.ForeignKey(User, on_delete=models.CASCADE, related_name='challenges', db_index=True)
    manualLiveChallengeTF = models.BooleanField(default=False)
    # MT5 info
    mt5Account = models.CharField(max_length=50, unique=True, blank=True, null=True, db_index=True)
    masterPassword = models.CharField(max_length=50, blank=True, null=True)
    investorPassword = models.CharField(max_length=50, blank=True, null=True)
    groupName = models.CharField(max_length=100)

    # Challenge state
    demoOrLive = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    phase = models.IntegerField(default=1, db_index=True)
    status = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    reason = models.CharField(max_length=255, blank=True, null=True, db_index=True)

    # Account info
    accountSize = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True, db_index=True)
    accountType = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    leverage = models.IntegerField(blank=True, null=True, db_index=True)
    
    # DEPOSITS
    deposit = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True, db_index=True)
    depositSS = models.CharField(default=None, blank=True, null=True)
    method = models.CharField(default = None, blank= True, null=True)
    transactionId = models.CharField(default = None, blank= True, null=True)
    
    #COUPONS
    couponAppliedTF = models.BooleanField(default=False)
    couponCode = models.CharField(default=None,blank=True, null=True)
    
    # Upgrade conditions
    tradingDays = models.IntegerField(default=0, db_index=True)
    profitableDays = models.IntegerField(default=0, db_index=True)

    # FEATURE FLAGS (Required)
    tradingDaysTF = models.BooleanField(default=False, db_index=True)      # <---- ADD
    profitableDaysTF = models.BooleanField(default=False, db_index=True)   # <---- ADD
    autoMT5SwitchTF = models.BooleanField(default=True, db_index=True)     # <---- ADD (Q1: A)

    # Consistency Rules
    consistencyRequiredTF = models.BooleanField(default=False, db_index=True)
    consistencyBroken = models.BooleanField(default=False)
    consistencyDays = models.IntegerField(default=0, db_index=True)
    consistencyMinRange = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    consistencyMaxRange = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    # Optional next-phase params
    nextPhaseGroup = models.CharField(max_length=50, blank=True, null=True)
    nextPhaseLeverage = models.IntegerField(blank=True, null=True)
    nextPhaseType = models.CharField(max_length=50, blank=True, null=True)

    # Timestamps
    createdAt = models.DateTimeField(default=timezone.now, db_index=True)
    updatedAt = models.DateTimeField(default=timezone.now, db_index=True)
    version = models.CharField(max_length=50, blank=True, null=True, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=['userId', 'status', 'createdAt']),
            models.Index(fields=['mt5Account', 'accountType']),
            models.Index(fields=['phase', 'accountType']),
        ]

    def __str__(self):
        return f"Challenge {self.mt5Account} - {self.id}"



# --- Deposit Model ---
class Deposit(models.Model):
    userId = models.ForeignKey(User, on_delete=models.CASCADE, related_name='deposits', db_index=True)
    challengeId = models.ForeignKey(Challenge, on_delete=models.CASCADE, related_name='deposits', db_index=True)
    deposit = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True, db_index=True)
    accountSize = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True, db_index=True)
    managerIndex = models.IntegerField(blank=True, null=True, db_index=True)
    mt5Account = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    status = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    leverage = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    groupName = models.CharField(max_length=255, blank=True, null=True, db_index=True)
    accountType = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    depositSS = models.CharField(max_length=255, blank=True, null=True, db_index=True)
    couponCode = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    transactionId = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    method = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    accountAllocated = models.BooleanField(default=False, db_index=True)
    createdAt = models.DateTimeField(default=timezone.now, db_index=True)
    updatedAt = models.DateTimeField(default=timezone.now, db_index=True)
    version = models.CharField(max_length=50, blank=True, null=True, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=['userId', 'challengeId', 'createdAt']),
            models.Index(fields=['mt5Account', 'accountType']),
        ]

    def __str__(self):
        return f"Deposit {self.id} - {self.userId.firstName} - {self.mt5Account}"


# --- Transactions Model ---
class Transactions(models.Model):
    userId = models.ForeignKey(User, on_delete=models.CASCADE, related_name='mt5accounts', db_index=True)
    challengeId = models.ForeignKey('Challenge', on_delete=models.CASCADE, related_name='transactions', db_index=True, null=True, blank=True)
    mt5Account = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    accountType = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    phase = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    deposit = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    accountSize = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    status = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    dailyLoss = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    overAllLoss = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    dailyLossDate = models.DateField(default=timezone.now, db_index=True)
    createdAt = models.DateTimeField(default=timezone.now, db_index=True)
    updatedAt = models.DateTimeField(default=timezone.now, db_index=True)
    demoOrLive = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    

    def __str__(self):
        return f"{self.userId} - {self.mt5Account}"


# --- AccountTypeLimits Model ---
class AccountTypeLimits(models.Model):
    ACCOUNT_CHOICES = [("Basic", "Basic"), ("Silver", "Silver"), ("Gold", "Gold")]
    PHASE_CHOICES = [(1, "Phase 1"), (2, "Phase 2"), (3, "Phase 3")]
    MODE_CHOICES = [("demo", "Demo"), ("live", "Live")]

    accountType = models.CharField(max_length=20, choices=ACCOUNT_CHOICES, db_index=True)
    phase = models.IntegerField(default=None, choices=PHASE_CHOICES, db_index=True)
    demoOrLive = models.CharField(max_length=10, choices=MODE_CHOICES, default="demo", db_index=True)
    maxProfit = models.FloatField(null=True, blank=True, db_index=True)
    overAllLossLimit = models.FloatField(null=True, blank=True, db_index=True)
    dailyLossLimit = models.FloatField(null=True, blank=True, db_index=True)
    updatedAt = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        unique_together = ("accountType", "phase", "demoOrLive")
        indexes = [models.Index(fields=["accountType", "phase", "demoOrLive"])]

    def __str__(self):
        return (
            f"{self.accountType} | Phase {self.phase} | {self.demoOrLive.title()} | "
            f"MaxProfit: {self.maxProfit}%, "
            f"OverallLoss: {self.overAllLossLimit}%, "
            f"DailyLoss: {self.dailyLossLimit}%"
        )


# --- TradingDays Model ---
class TradingDays(models.Model):
    userId = models.ForeignKey(User, on_delete=models.CASCADE, related_name='tradingdays', db_index=True)
    challengeId = models.ForeignKey(Challenge, on_delete=models.CASCADE, related_name='tradingdays', db_index=True)
    mt5Account = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    accountType = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    accountSize = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    deposit = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    profitNLoss = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    date = models.DateTimeField(default=timezone.now, db_index=True)
    maxProfit = models.CharField(max_length=50, blank=True, null=True, default="0")
    dailyLoss = models.CharField(max_length=50, blank=True, null=True, default="0")
    overAllLoss = models.CharField(max_length=50, blank=True, null=True, default="0")
    tradingDaysCount = models.CharField(max_length=50, blank=True, null=True, default="0")
    profitableDaysCount = models.CharField(max_length=50, blank=True, null=True, default="0")
    createdAt = models.DateTimeField(default=timezone.now, db_index=True)
    updatedAt = models.DateTimeField(default=timezone.now, db_index=True)
    #consistency
    consistencyDaysCount = models.CharField(max_length=50, blank=True, null=True, default="0")

    class Meta:
        indexes = [
            models.Index(fields=['userId', 'challengeId', 'date']),
            models.Index(fields=['mt5Account', 'accountType']),
        ]


class Withdraw(models.Model):
    user = models.ForeignKey('User', on_delete=models.CASCADE, related_name="withdraws", db_index=True)
    challengeId = models.ForeignKey('Challenge', on_delete=models.CASCADE, related_name="withdraws", db_index=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    totalProfit = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    leftProfit = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    status = models.CharField(max_length=20, default='pending')
    method = models.CharField(max_length=50, blank=True, null=True)
    createdAt = models.DateTimeField(default=timezone.now, db_index=True)
    updatedAt = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user} | Challenge={self.challengeId_id} | totalProfit={self.totalProfit} | leftProfit={self.leftProfit}"

    class Meta:
        indexes = [
            models.Index(fields=['user', 'challengeId']),
            models.Index(fields=['status']),
        ]


class Coupon(models.Model):
    DISCOUNT_TYPE_CHOICES = (
        ('flat', 'Flat'),
        ('percent', 'Percent'),
    )
    code = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True, null=True)
    discountType = models.CharField(max_length=20, choices=DISCOUNT_TYPE_CHOICES)
    discountValue = models.FloatField()
    expiryDate = models.DateTimeField()
    usageLimit = models.IntegerField(default=1)
    timesUsed = models.IntegerField(default=0)
    isActiveTF = models.BooleanField(default=True)
    isPublicTF = models.BooleanField(default=False)
    forAccountTF = models.BooleanField(default=True, blank=True)
    goldCouponTF = models.BooleanField(default=False)
    silverCouponTF = models.BooleanField(default=False)
    basicCouponTF = models.BooleanField(default=False)
    usageHistoryTF = models.BooleanField(default=False, blank=True)
    # Mongo-like fields for parity with your JSON
    version = models.IntegerField(default=0)
    def __str__(self):
        return self.code