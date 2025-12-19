from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.core.mail import EmailMessage, get_connection
from django.conf import settings
from ...models import User
from django.conf import settings
import re
API_KEY = settings.API_KEY

class SendEmail(APIView):
    def post(self, request):
        try:
            XAPI_KEY = request.headers.get("x-api-key")
            if not XAPI_KEY:
                return Response({"error":"missing x-api-key"},status=400)
            if not XAPI_KEY==API_KEY:
                return Response({"error":"invalid x-api-key"},status=400)

            # 📥 Extract data
            target = str(request.data.get("target", "single")).strip().lower()
            recipient = str(request.data.get("recipient", "")).strip()
            sender = str(request.data.get("sender", settings.DEFAULT_FROM_EMAIL)).strip() 
            subject = str(request.data.get("subject", "")).strip()
            message = str(request.data.get("message", "")).strip()

            # 🧩 Validate
            if not subject or not message:
                return Response(
                    {"error": "Subject and message are required."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # 🎯 Build recipient list
            if target == "single":
                if not recipient:
                    return Response(
                        {"error": "Recipient email required when target='single'."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                recipients = [recipient]
            elif target == "all":
                recipients = list(
                    User.objects.filter(email__isnull=False)
                    .exclude(email="")
                    .values_list("email", flat=True)
                )
                if not recipients:
                    return Response(
                        {"error": "No valid user emails found."},
                        status=status.HTTP_404_NOT_FOUND,
                    )
            else:
                return Response(
                    {"error": "Invalid target. Use 'single' or 'all'."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # 🧠 Optional: ensure message is HTML-safe
            if not re.search(r"<[a-z][\s\S]*>", message, re.IGNORECASE):
                message = f"<p>{message}</p>"

            # 🔗 Connect to SMTP
            connection = get_connection(
                host=settings.EMAIL_HOST,
                port=settings.EMAIL_PORT,
                username=settings.EMAIL_HOST_USER,
                password=settings.EMAIL_HOST_PASSWORD,
                use_tls=settings.EMAIL_USE_TLS,
                # ssl_context=settings.EMAIL_SSL_CONTEXT,
            )


            sent_count = 0
            failed = []

            # ✉️ Send loop
            for email in recipients:
                try:
                    mail = EmailMessage(
                        subject=subject,
                        body=message,
                        from_email=sender,
                        to=[email],
                        connection=connection,
                    )
                    mail.content_subtype = "html"
                    mail.send(fail_silently=False)
                    sent_count += 1
                except Exception as e:
                    failed.append({"email": email, "error": str(e)})
                    continue

            # ✅ Response summary
            return Response(
                {
                    "success": True,
                    "sent": sent_count,
                    "failed": len(failed),
                    "target": target,
                    "senderUsed": sender,
                    "totalRecipients": len(recipients),
                    "failedRecipients": failed[:5],  # preview first 5
                },
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            return Response(
                {"success": False, "error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
