from rest_framework.views import APIView
from rest_framework.response import Response
from ..models import User, Challenge
from ..serializers import ChallengeSerializer

class AddChallenge(APIView):
    def post(self, request):
        serializer = ChallengeSerializer(data=request.data)
        if serializer.is_valid():
            challenge = serializer.save()
            return Response({
                "success": True,
                "message": "Challenge created and linked to user successfully",
                "data": serializer.data
            }, status=201)
        return Response({
            "success": False,
            "errors": serializer.errors
        }, status=400)
  