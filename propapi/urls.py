from django.contrib import admin
from django.urls import path, include
from .views import *
from .utils.users.user_views import *
from .utils.managers.manager_views import *
from .utils.managers.managerById import *
from .utils.challenges.challenge_views import *
from .utils.challenges.updateChallenges import *
from .utils.deposits.deposit_views import *
from .utils.phases.phase_views import *
from .utils.tradingDays.changeTradingDays_views import *
from .utils.accountTypeLimits.accountTypeLimits_views import *
from .utils.phases.tradingDaysPhasesUpdate_views import *
from .utils.phases.profitableDaysPhasesUpdate_views import *
from .utils.phases.profitablePhaseUpdate import *
from .utils.accountTypeLimits.getAccounTypeLimits_views import *
from .utils.transactions.transactionsByUsers import *
from .utils.challenges.getAllChallenges import *
from .utils.Emails.sendEmail_views import *
from .utils.Emails.TestEmail_views import *
from .utils.Certificates.testCertificate_views import *
from .utils.Certificates.phaseCertificate_views import *
from .utils.Certificates.payoutCertificate_views import *
from .utils.withdraw.Withdraw import *
from .utils.Trades.closeTrades import *
from .utils.Trades.openTrades import *
from .utils.consistency.consistencyUpdate import *
from .utils.phases.phase_helpers.api_view import *
from .utils.adminSettings.AdminSettings import *


urlpatterns = [
    path("prop/CreateUser/",CreateUserAccount.as_view(),name = "prop/CreateUser"),
    path("managers/all/",AllManagers.as_view(),name="managers/all" ),
    path("managers/",ManagerById.as_view(),name="managers"),
    path("prop/AddChallenge/",AddChallenge.as_view(),name = "prop/AddChallenge"),
    path("prop/UpdateChallenge/",updateChallengeBooleans.as_view(),name="UpdateChallenge"),
    path("prop/AddDeposit/",AddDeposit.as_view(), name = "prop/AddDeposit"),
    path("prop/PhaseUpdate/",PhaseUpdate.as_view(),name="prop/PhaseUpdate"),
    path("prop/ChangeTradingDays/",ChangeTradingDays.as_view(),name = "prop/ChangeTradingDays"),
    path("prop/UpdateAccountTypeLimits/",UpdateAccountTypeLimits.as_view(),name="prop/UpdateAccountTypeLimits"),
    path("prop/TradingDaysUpdate/",PhaseUpdateDaily.as_view(),name="prop/TradingDaysUpdate"),  
    path("prop/ProfitableDaysUpdate/",ProfitablePhaseUpdateDaily.as_view(),name="prop/ProfitableDaysUpdate"),
    path("prop/ProfitablePhaseUpdate/",ProfitableTesting.as_view(),name="prop/ProfitablePhaseUpdate"),
    path("prop/GetAccountTypeLimits/",GetAccountTypeLimits.as_view(),name="prop/GetAccountTypeLimits"),
    path("prop/GetTransactionsByUsers/",TransactionsListView.as_view(),name="prop/GetTransactionsByUsers"), 
    path("prop/GetAllChallenges/",getAllChallenges.as_view(),name="prop/GetAllChallenges"),
    path("prop/SendEmail/",SendEmail.as_view(),name="prop/SendEmail"),
    path("prop/TestEmail/",TestEmailView.as_view(),name="prop/TestEmail"),
    path("prop/TestCertificate/",TestCertificatePDF.as_view(),name="prop/TestCertificate"),
    path("prop/PhaseCertificate/",PhaseCertificatePDF.as_view(),name="prop/PhaseCertificate"),
    path("prop/PayoutCertificate/",PayoutCertificatePDF.as_view(),name = "prop/PayoutCertificate"),
    path("prop/WithdrawProfit/",WithdrawProfit.as_view(),name="prop/WithdrawProfit"),
    path("prop/CloseTrades/",CloseTrades.as_view(),name="prop/CloseTrades"),
    path("prop/OpenTrades/",OpenTrades.as_view(),name="prop/OpenTrades"),
    path("prop/ConsistencyUpdate/",UpdateConsistencySettings.as_view(),name="prop/ConsistencyUpdate"),
    path("prop/PhaseUpdateAPI/",PhaseUpdateAPI.as_view(),name="prop/PhaseUpdateAPI"),
    path("prop/admin/SetManualLiveUpgradeTF/",SetManualLiveUpgradeTF.as_view(),name="prop/admin/SetManualLiveUpgradeTF"),
    path("prop/admin/GetManualLiveUpgradeTF/",GetManualLiveUpgradeTF.as_view(),name="prop/admin/GetManualLiveUpgradeTF"),
]
 