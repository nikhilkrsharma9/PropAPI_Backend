from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from ...models import Coupon
from ...serializers import CouponSerializer
from django.shortcuts import get_object_or_404

class DeleteCoupon(APIView):
    def delete(self, request, coupon_id):
        coupon = get_object_or_404(Coupon, id=coupon_id)
        coupon.delete()

        return Response(
            {"message": "Coupon deleted successfully"},
            status=status.HTTP_200_OK
        )
