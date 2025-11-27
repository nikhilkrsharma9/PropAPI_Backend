from django.contrib import admin
from django.urls import path

# ============================
#  USERS
# ============================
from .utils.users.user_views import CreateUserAccount

# ============================
#  MANAGERS
# ============================
from .utils.managers.manager_views import AllManagers
from .utils.managers.managerById import ManagerById

# ============================
#  CHALLENGES
# ============================
from .utils.challenges.challenge_views import AddChallenge
from .utils.challenges.updateChallenges import updateChallengeBooleans
from .utils.challenges.getAllChallenges import getAllChallenges

# ============================
#  DEPOSITS
# ============================
from .utils.deposits.deposit_views import AddDeposit

# ============================
#  PHASES
# ============================
from .utils.phases.phase_views import PhaseUpdate
from .utils.phases.tradingDaysPhasesUpdate_views import PhaseUpdateDaily
from .utils.phases.profitableDaysPhasesUpdate_views import ProfitablePhaseUpdateDaily
from .utils.phases.profitablePhaseUpdate import ProfitableTesting
from .utils.phases.phase_helpers.api_view import PhaseUpdateAPI

# ============================
#  TRADING DAYS
# ============================
from .utils.tradingDays.changeTradingDays_views import ChangeTradingDays

# ============================
#  ACCOUNT TYPE LIMITS
# ============================
from .utils.accountTypeLimits.accountTypeLimits_views import UpdateAccountTypeLimits
from .utils.accountTypeLimits.getAccounTypeLimits_views import GetAccountTypeLimits

# ============================
#  TRANSACTIONS
# ============================
from .utils.transactions.transactionsByUsers import TransactionsListView

# ============================
#  EMAILS
# ============================
from .utils.Emails.sendEmail_views import SendEmail
from .utils.Emails.TestEmail_views import TestEmailView

# ============================
#  CERTIFICATES
# ============================
from .utils.Certificates.testCertificate_views import TestCertificatePDF
from .utils.Certificates.phaseCertificate_views import PhaseCertificatePDF
from .utils.Certificates.payoutCertificate_views import PayoutCertificatePDF

# ============================
#  WITHDRAW
# ============================
from .utils.withdraw.Withdraw import WithdrawProfit

# ============================
#  TRADES
# ============================
from .utils.Trades.closeTrades import CloseTrades
from .utils.Trades.openTrades import OpenTrades

# ============================
#  CONSISTENCY
# ============================
from .utils.consistency.consistencyUpdate import UpdateConsistencySettings

# ============================
#  ADMIN SETTINGS
# ============================
from .utils.adminSettings.AdminSettings import SetManualLiveUpgradeTF, GetManualLiveUpgradeTF

# ============================
#  Coupons
# ============================
from .utils.coupons.addCoupons import *
from .utils.coupons.getCoupons import *
from .utils.coupons.editCoupon import *
from .utils.coupons.deleteCoupon import *
from .utils.coupons.validateCoupon import *

urlpatterns = [

    # USERS
    path("prop/CreateUser/", CreateUserAccount.as_view(), name="prop/CreateUser"),

    # MANAGERS
    path("managers/all/", AllManagers.as_view(), name="managers/all"),
    path("managers/", ManagerById.as_view(), name="managers"),

    # CHALLENGES
    path("prop/AddChallenge/", AddChallenge.as_view(), name="prop/AddChallenge"),
    path("prop/UpdateChallenge/", updateChallengeBooleans.as_view(), name="UpdateChallenge"),
    path("prop/GetAllChallenges/", getAllChallenges.as_view(), name="prop/GetAllChallenges"),

    # DEPOSITS
    path("prop/AddDeposit/", AddDeposit.as_view(), name="prop/AddDeposit"),

    # PHASES
    path("prop/PhaseUpdate/", PhaseUpdate.as_view(), name="prop/PhaseUpdate"),
    path("prop/TradingDaysUpdate/", PhaseUpdateDaily.as_view(), name="prop/TradingDaysUpdate"),
    path("prop/ProfitableDaysUpdate/", ProfitablePhaseUpdateDaily.as_view(), name="prop/ProfitableDaysUpdate"),
    path("prop/ProfitablePhaseUpdate/", ProfitableTesting.as_view(), name="prop/ProfitablePhaseUpdate"),
    path("prop/PhaseUpdateAPI/", PhaseUpdateAPI.as_view(), name="prop/PhaseUpdateAPI"),

    # TRADING DAYS
    path("prop/ChangeTradingDays/", ChangeTradingDays.as_view(), name="prop/ChangeTradingDays"),

    # ACCOUNT TYPE LIMITS
    path("prop/UpdateAccountTypeLimits/", UpdateAccountTypeLimits.as_view(), name="prop/UpdateAccountTypeLimits"),
    path("prop/GetAccountTypeLimits/", GetAccountTypeLimits.as_view(), name="prop/GetAccountTypeLimits"),

    # TRANSACTIONS
    path("prop/GetTransactionsByUsers/", TransactionsListView.as_view(), name="prop/GetTransactionsByUsers"),

    # EMAILS
    path("prop/SendEmail/", SendEmail.as_view(), name="prop/SendEmail"),
    path("prop/TestEmail/", TestEmailView.as_view(), name="prop/TestEmail"),

    # CERTIFICATES
    path("prop/TestCertificate/", TestCertificatePDF.as_view(), name="prop/TestCertificate"),
    path("prop/PhaseCertificate/", PhaseCertificatePDF.as_view(), name="prop/PhaseCertificate"),
    path("prop/PayoutCertificate/", PayoutCertificatePDF.as_view(), name="prop/PayoutCertificate"),

    # WITHDRAW
    path("prop/WithdrawProfit/", WithdrawProfit.as_view(), name="prop/WithdrawProfit"),

    # TRADES
    path("prop/CloseTrades/", CloseTrades.as_view(), name="prop/CloseTrades"),
    path("prop/OpenTrades/", OpenTrades.as_view(), name="prop/OpenTrades"),

    # CONSISTENCY
    path("prop/ConsistencyUpdate/", UpdateConsistencySettings.as_view(), name="prop/ConsistencyUpdate"),

    # ADMIN SETTINGS
    path("prop/admin/SetManualLiveUpgradeTF/", SetManualLiveUpgradeTF.as_view(), name="prop/admin/SetManualLiveUpgradeTF"),
    path("prop/admin/GetManualLiveUpgradeTF/", GetManualLiveUpgradeTF.as_view(), name="prop/admin/GetManualLiveUpgradeTF"),
    
    # COUPONS.
    path("prop/AddCoupon/",AddCoupon.as_view(),name="prop/AddCoupon"),
    path("prop/GetCoupons/",GetCoupon.as_view(),name="prop/GetCoupons"),
    path("prop/EditCoupon/<int:coupon_id>/", EditCoupon.as_view(),name="prop/EditCoupon"),
    path("prop/DeleteCoupon/<int:coupon_id>/",DeleteCoupon.as_view(),name="prop/DeleteCoupon"),
    path("prop/ValidateCoupon/",ValidateCoupon.as_view(),name="prop/ValidateCoupon"),
]
