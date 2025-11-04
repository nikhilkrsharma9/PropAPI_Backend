from django.core.mail import send_mail
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.conf import settings

class TestEmailView(APIView):
    def post(self, request):
        to_email = request.data.get("to")
        subject = request.data.get("subject", "Test Email from Django")
        message = request.data.get("message", "This is a test message from RaiseScope.")
        if not to_email:
            return Response({"error": "Missing recipient email"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            send_mail(
                subject,
                message,
                settings.DEFAULT_FROM_EMAIL,
                [to_email],
                fail_silently=False,
            )
            return Response({"success": True, "message": f"Email sent to {to_email}"})
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
