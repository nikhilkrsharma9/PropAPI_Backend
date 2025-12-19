from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.http import FileResponse
from io import BytesIO
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader
from datetime import datetime
import os
from django.conf import settings
from ...models import User, Challenge  # Make sure Challenge is imported
API_KEY = settings.API_KEY

class PhaseCertificatePDF(APIView):
    def post(self, request):
        try:
            # API-KEY
            XAPI_KEY = request.headers.get("x-api-key")
            if not XAPI_KEY:
                return Response({"error":"missing X-api-key"},status = 400)
            if not XAPI_KEY==API_KEY:
                return Response({"error":"invalid x-api-key"},status=400)
            # --- Input Data ---
            user_id = request.data.get("userId")
            challenge_id = request.data.get("challengeId")

            if not user_id:
                return Response({"error": "user_id is required"}, status=status.HTTP_400_BAD_REQUEST)

            # --- Fetch User and Challenge ---
            user = User.objects.get(id=user_id)
            
            if challenge_id:
                challenge = Challenge.objects.get(id=challenge_id, userId=user)
            else:
                challenge = Challenge.objects.filter(userId=user).order_by('-createdAt').first()


            if not challenge:
                if challenge_id:
                    error_msg = f"Challenge with id {challenge_id} not found for this user."
                else:
                    error_msg = "No challenges found for this user."
                return Response({"error": error_msg}, status=status.HTTP_404_NOT_FOUND)

            # --- Check if eligible (only for live accounts) ---
            if challenge.demoOrLive.lower() != "live":
                return Response({
                    "message": f"User with challenge {challenge_id} has not reached live phase yet. Certificate not generated."
                }, status=status.HTTP_200_OK)

            # --- Certificate Data ---
            user_name = f"{user.firstName} {user.lastName}".strip()
            phase = challenge.phase or "Final"
            account_size = challenge.accountSize or "N/A"
            account_type = challenge.accountType.title()
            certificate_date = datetime.now().strftime("%Y-%m-%d")
            signed_by = "Jonathan Blake"
            designation = "COO"

            # --- Background Image Path ---
            bg_path = os.path.join(settings.BASE_DIR, "propapi", "static", "payout_bg.png")

            # # --- Create PDF in memory ---
            # buffer = BytesIO()
            # p = canvas.Canvas(buffer, pagesize=A4)
            # width, height = A4
            # --- Create PDF in memory (square layout) ---
            buffer = BytesIO()
            CERT_WIDTH = 1200   # width in points (~16.7 inches)
            CERT_HEIGHT = 800   # height in points (~11 inches)
            p = canvas.Canvas(buffer, pagesize=(CERT_WIDTH, CERT_HEIGHT))
            width, height = CERT_WIDTH, CERT_HEIGHT



            # --- Draw Background ---
            if os.path.exists(bg_path):
                background = ImageReader(bg_path)
                p.drawImage(background, 0, 0, width=width, height=height)
            else:
                p.setFillColorRGB(0.1, 0.3, 0.6)
                p.rect(0, 0, width, height, fill=True, stroke=False)

            # --- Certificate Text ---
            p.setFillColorRGB(1, 1, 1)
            p.setFont("Helvetica", 80)
            p.drawCentredString(width / 2, height - 270, "Certificate of Achievement")

            p.setFont("Helvetica", 25)
            p.drawCentredString(width / 2, height - 320, "Congratulations on becominga a Company Name Trader!")
            p.drawCentredString(width / 2, height - 350, "This certificate is proudly presented to: ")
            
            # --- User Name with gradient blue effect ---
            user_name_y = height - 430
            p.setFont("Helvetica-Bold", 70)

            # --- Trader Name (dual-tone simulated color) ---
            p.setFillColorRGB(0.1, 0.5, 0.9)  # rich aqua-blue between light & dark
            p.setFont("Helvetica-Bold", 70)
            p.drawCentredString(width / 2, height - 430, user_name)

            # Reset back to white for all other text
            p.setFillColorRGB(1, 1, 1)
            p.setFont("Helvetica", 20)
            p.drawCentredString(width / 2, height - 470, f"for successfully completing phase {phase}")
            p.drawCentredString(width / 2, height - 490, f"and has been promoted to a Live Funded Account")

            p.setFont("Helvetica", 23)
            p.drawCentredString(width / 2, height - 530, f"Account Type: {account_type}")
            p.setFont("Helvetica", 50)
            p.drawCentredString(width / 2, height - 580, f"Account Size: ${account_size:,}")

            # --- Footer ---
            p.setStrokeColorRGB(1, 1, 1)  # white lines
            p.setFillColorRGB(1, 1, 1)    # white text
            p.setLineWidth(1.5)
            # Signature line (left)
            sig_x = width / 4
            sig_y = height - 670
            p.line(sig_x - 150, sig_y, sig_x + 150, sig_y)
            # Date line (right)
            date_x = width / 1.35
            date_y = height - 670
            p.line(date_x - 150, date_y, date_x + 150, date_y)
            # Signature text (below line)
            p.setFont("Helvetica", 28)
            p.drawCentredString(sig_x, sig_y - 30, f"{signed_by}, {designation}")
            # Date text split: date value above, label below
            p.setFont("Helvetica-Bold", 28)
            p.drawCentredString(date_x, date_y + 15, certificate_date)  # numbers above line
            p.setFont("Helvetica", 28)
            p.drawCentredString(date_x, date_y - 35, "Date")  # label below line
            p.setFont("Helvetica-Oblique", 20)
            p.drawCentredString(width / 2, 50, "Company Name")
            # Finalize PDF
            p.showPage()
            p.save()
            buffer.seek(0)

            # --- Return PDF as file response ---
            return FileResponse(
                buffer,
                as_attachment=True,
                filename=f"{user_name.replace(' ', '_')}_Phase_Upgrade_Certificate.pdf",
                content_type="application/pdf"
            )

        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
