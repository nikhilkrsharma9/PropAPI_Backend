from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from ...models import Coupon
from ...serializers import CouponSerializer


class AddCoupon(APIView):
    def post(self, request):
        serializer = CouponSerializer(data=request.data)

        if serializer.is_valid():
            coupon = serializer.save()
            return Response(
                {
                    "message": "Coupon created successfully",
                    "coupon": CouponSerializer(coupon).data,
                },
                status=status.HTTP_201_CREATED,
            )

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
