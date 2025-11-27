from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.utils import timezone
from ...models import Coupon, User
from ...serializers import CouponSerializer


class ValidateCoupon(APIView):
    def post(self, request):
        try:
            user_id = request.data.get("userId")
            account_type = request.data.get("accountType")
            coupon_code = request.data.get("couponCode")
            deposit = request.data.get("deposit")  # <---- NEW

            # -------- Required Fields --------
            if not user_id:
                return Response({"message": "userId is required"}, status=400)

            if not account_type:
                return Response({"message": "accountType is required"}, status=400)

            if not coupon_code:
                return Response({"message": "couponCode is required"}, status=400)

            if deposit is None:
                return Response({"message": "deposit is required"}, status=400)

            # Convert deposit to float
            try:
                deposit = float(deposit)
            except:
                return Response({"message": "deposit must be numeric"}, status=400)

            # -------- Validate User --------
            if not User.objects.filter(id=user_id).exists():
                return Response({"message": "Invalid userId"}, status=404)

            # -------- Fetch Coupon (correct field: couponCode) --------
            try:
                coupon = Coupon.objects.get(couponCode=coupon_code)
            except Coupon.DoesNotExist:
                return Response({"message": "Invalid coupon couponCode"}, status=404)

            # -------- Validate Core Rules --------
            if not coupon.isActiveTF:
                return Response({"message": "Coupon is not active"}, status=400)

            if coupon.expiryDate < timezone.now():
                return Response({"message": "Coupon has expired"}, status=400)

            if coupon.timesUsed >= coupon.usageLimit:
                return Response({"message": "Coupon usage limit reached"}, status=400)

            # -------- Validate Account Type (Basic / Silver / Gold) --------
            acc = account_type.lower()

            if acc == "basic" and not coupon.basicCouponTF:
                return Response({"message": "Coupon not valid for Basic accounts"}, status=400)

            if acc == "silver" and not coupon.silverCouponTF:
                return Response({"message": "Coupon not valid for Silver accounts"}, status=400)

            if acc == "gold" and not coupon.goldCouponTF:
                return Response({"message": "Coupon not valid for Gold accounts"}, status=400)

            # -------- Discount Calculation --------
            original_deposit = deposit
            discount_amount = 0

            if coupon.discountType == "flat":
                discount_amount = coupon.discountValue

            elif coupon.discountType == "percent":
                discount_amount = (deposit * coupon.discountValue) / 100

            # Prevent negative final value
            final_deposit = max(deposit - discount_amount, 0)

            # -------- Response --------
            serializer = CouponSerializer(coupon)

            return Response(
                {
                    "message": "Coupon is valid",
                    "coupon": serializer.data,
                    "override": {
                        "originalDeposit": original_deposit,
                        "discountType": coupon.discountType,
                        "discountValue": coupon.discountValue,
                        "discountAmount": round(discount_amount, 2),
                        "finalDeposit": round(final_deposit, 2)
                    }
                },
                status=200
            )

        except Exception as e:
            return Response({"message": f"Error validating coupon: {str(e)}"}, status=500)
