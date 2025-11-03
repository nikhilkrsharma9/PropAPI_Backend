from django.contrib import admin
from django.urls import path, include
from .views import *
from .utils.user_views import *
from .utils.manager_views import *
from .utils.challenge_views import *
from .utils.deposit_views import *
from .utils.phase_views import *
from .utils.changeTradingDays_views import *
from .utils.accounttypelimits_views import *
from .utils.tradingDaysPhasesUpdate_views import *
from .utils.profitableDaysPhasesUpdate_views import *
from .utils.getAccounTypeLimits_views import *
from .utils.transactionsByUsers import *
# from .utils.getAllChallenges import *
 
urlpatterns = [
    path("prop/CreateUser/",CreateUserAccount.as_view(),name = "prop/CreateUser"),
    path("managers/all/",AllManagers.as_view(),name="managers/all" ),
    path("managers/",ManagerById.as_view(),name="managers"),
    path("prop/AddChallenge/",AddChallenge.as_view(),name = "prop/AddChallenge"),
    path("prop/AddDeposit/",AddDeposit.as_view(), name = "prop/AddDeposit"),
    path("prop/PhaseUpdate/",PhaseUpdate.as_view(),name="prop/PhaseUpdate"),
    path("prop/ChangeTradingDays/",ChangeTradingDays.as_view(),name = "prop/ChangeTradingDays"),
    path("prop/UpdateAccountTypeLimits/",UpdateAccountTypeLimits.as_view(),name="prop/UpdateAccountTypeLimits"),
    path("prop/TradingDaysUpdate/",PhaseUpdateDaily.as_view(),name="prop/TradingDaysUpdate"),  
    path("prop/ProfitableDaysUpdate/",ProfitablePhaseUpdateDaily.as_view(),name="prop/ProfitableDaysUpdate"),
    path("prop/GetAccountTypeLimits/",GetAccountTypeLimits.as_view(),name="prop/GetAccountTypeLimits"),
    path("prop/GetTransactionsByUsers/",TransactionsListView.as_view(),name="prop/GetTransactionsByUsers"),
    path("prop/getAllChallenges/",getAllChallenges.as_view(),name="prop/getAllChallenges"),
    
]
 