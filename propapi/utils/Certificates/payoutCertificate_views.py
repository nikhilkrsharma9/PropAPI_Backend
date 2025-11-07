from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.http import FileResponse
from io import BytesIO
from reportlab.lib.pagesizes import landscape, A4
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader
from django.conf import settings
from datetime import datetime
import os

from ...models import User, Challenge

API_KEY = settings.API_KEY

class PayoutCertificatePDF(APIView):
    """
    Generates a payout certificate PDF similar to the Aquorex example.
    Required fields: userId, payoutAmount
    """

    def post(self, request):
        try:
            # --- API KEY VALIDATION ---
            XAPI_KEY = request.headers.get("x-api-key")
            if not XAPI_KEY:
                return Response({"error": "missing x-api-key"}, status=400)
            if XAPI_KEY != API_KEY:
                return Response({"error": "invalid x-api-key"}, status=400)

            # --- INPUTS ---
            user_id = request.data.get("userId")
            payout_amount = request.data.get("payoutAmount")

            if not user_id or not payout_amount:
                return Response({"error": "userId and payoutAmount required"}, status=400)

            try:
                user = User.objects.get(id=user_id)
            except User.DoesNotExist:
                return Response({"error": "User not found"}, status=404)

            challenge = Challenge.objects.filter(userId=user).order_by('-createdAt').first()
            if not challenge:
                return Response({"error": "No challenge found for user"}, status=404)

            # --- PREP DATA ---
            user_name = f"{user.firstName} {user.lastName}".strip()
            amount = float(payout_amount)
            formatted_amount = f"${amount:,.2f}"
            payout_date = datetime.now().strftime("%d/%m/%Y")
            signed_by = "Jonathan Blake"
            designation = "COO"
            company_name = "Aquorex"

            # --- BACKGROUND IMAGE ---
            bg_path = os.path.join(settings.BASE_DIR, "propapi", "static", "payout_bg.png")

            # --- PDF BUFFER ---
            buffer = BytesIO()
            p = canvas.Canvas(buffer, pagesize=landscape(A4))
            width, height = landscape(A4)

            # --- Draw Background ---
            if os.path.exists(bg_path):
                background = ImageReader(bg_path)
                p.drawImage(background, 0, 0, width=width, height=height)
            else:
                # fallback gradient-like background
                p.setFillColorRGB(0.05, 0.1, 0.25)
                p.rect(0, 0, width, height, fill=True, stroke=False)

            # # --- Logo or company mark (optional placeholder) ---
            # p.setFillColorRGB(0.2, 0.7, 1)
            # p.setFont("Helvetica-Bold", 36)
            # p.drawString(60, height - 70, company_name)

            # --- Title ---
            p.setFillColorRGB(1, 1, 1)
            p.setFont("Helvetica", 30)
            p.drawCentredString(width / 4.8, height - 150, "Payout Certificate")

            # --- Amount ---
            p.setFillColorRGB(0.4, 0.8, 1.0)
            p.setFont("Helvetica", 90)
            p.drawCentredString(width / 3.95, height - 250, formatted_amount)

            # --- Presented To ---
            p.setFillColorRGB(1, 1, 1)
            p.setFont("Helvetica", 30)
            p.drawCentredString(width / 4.4, height - 320, "Proudly presented to")
            p.setFont("Helvetica-Bold", 50)
            p.drawCentredString(width / 5.7, height - 380, user_name) 

            # --- Signature + Date ---
            p.setFont("Helvetica", 20)
            sig_x = width / 4.7
            sig_y = 105
            p.line(sig_x - 120, sig_y, sig_x + 120, sig_y)
            p.drawCentredString(sig_x, sig_y - 30, f"{signed_by}, {designation}")
            
            p.setFont("Helvetica", 22)
            date_x = width / 2
            date_y = 145
            p.drawCentredString(date_x,date_y- 30, payout_date)
            p.setFont("Helvetica", 20)
            date_x = width / 2
            date_y = 105
            p.line(date_x - 80, date_y, date_x + 80, date_y)
            p.drawCentredString(date_x, date_y - 30, f"Payout Date")

            # # --- Footer ---
            # p.setFont("Helvetica-Oblique", 20)
            # p.setFillColorRGB(0.7, 0.9, 1)
            # p.drawCentredString(width / 2, 50, company_name)

            # Finalize PDF
            p.showPage()
            p.save()
            buffer.seek(0)

            # --- Return PDF as FileResponse ---
            filename = f"{user_name.replace(' ', '_')}_Payout_Certificate.pdf"
            return FileResponse(buffer, as_attachment=True, filename=filename, content_type="application/pdf")

        except Exception as e:
            return Response({"error": str(e)}, status=400)
