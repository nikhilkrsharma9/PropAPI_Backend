from rest_framework.views import APIView
from rest_framework.response import Response
import requests
from django.conf import settings
from django.utils import timezone
from ...serializers import *
from ...models import *
import random
from django.db import IntegrityError, transaction

BASE_URL = settings.BASE_URL
EXTERNAL_KEY = settings.EXTERNAL_KEY
API_KEY = settings.API_KEY

