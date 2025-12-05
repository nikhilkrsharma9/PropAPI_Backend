from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from ...models import Coupon
from ...serializers import CouponSerializer
from django.shortcuts import get_object_or_404


class EditCoupon(APIView):
    def put(self, request, coupon_id):
        coupon = get_object_or_404(Coupon, id=coupon_id)
        serializer = CouponSerializer(coupon, data=request.data, partial=True)

        if serializer.is_valid():
            serializer.save()
            return Response(
                {
                    "message": "Coupon updated successfully",
                    "coupon": serializer.data,
                },
                status=status.HTTP_200_OK
            )

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
