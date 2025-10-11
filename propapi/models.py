from django.db import models

# Create your models here.
class Manager(models.Model):
    Host = models.CharField(max_length=100)
    Login = models.IntegerField()
    Password = models.CharField(max_length=100)
    def __str__(self):
        return f"{self.Login}  - {self.Host}"

class User(models.Model):
    Manager = models.ForeignKey(
        Manager,
        on_delete=models.SET_NULL,
        null=True,      # important for existing users
        blank=True,
        related_name="users",db_column="Manager_Index"
    )
    FirstName= models.CharField(default="Test", max_length = 50 )
    LastName = models.CharField(default="Testing", max_length= 50)
    EMail = models.EmailField(default=None)
    Phone = models.CharField(default = 000, max_length= 12)
    Country = models.CharField(default = None, max_length=20)
    Address = models.CharField(default = None, max_length=100)
    State = models.CharField(default = None, max_length=50)
    City = models.CharField(default = None, max_length= 30)
    ZipCode = models.IntegerField(default = 000)
    Password = models.CharField(max_length = 100)
    RePassword = models.CharField(max_length=100) 
    def __str__(self):
        return f"{self.FirstName} {self.LastName}"
    

class Challenge(models.Model):
    Name = models.CharField(max_length=100)  # add Name field
    ChallengeType = models.CharField(max_length=10)
    Platform = models.CharField(max_length=50)
    AccountSize = models.IntegerField(default=1000)
    PaymentMethod = models.CharField(max_length=50, default=None, blank=True, null=True)
    TransactionId = models.CharField(max_length=100, default=None, blank=True, null=True)
    ProofOfPayment = models.ImageField(upload_to='proofs/', blank=True, null=True)
    CouponCode = models.CharField(max_length=50, default=None, blank=True, null=True)
    Agreement = models.BooleanField(
        default=False,
        help_text="Check this box to agree to our terms and conditions."
    )

    def __str__(self):
        return f"{self.Name} ({self.ChallengeType})"