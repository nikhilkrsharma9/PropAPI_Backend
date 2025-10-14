from django.contrib import admin
from django.urls import path, include
from .views import *
from .utils.user_views import *
from .utils.manager_views import *
from .utils.challenge_views import *
 
urlpatterns = [
    path("prop/CreateUser/",CreateUserAccount.as_view(),name = "CreateUser"),
    path("managers/all/",AllManagers.as_view(),name="managers/all" ),
    path("prop/AddChallenge/",AddChallenge.as_view(),name = "AddChallenge"),
    
]
 