from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from ...models import Coupon
from ...serializers import CouponSerializer

class GetCoupon(APIView):
    def get(self, request):
        coupons = Coupon.objects.all().order_by('-id')
        serializer = CouponSerializer(coupons, many=True)
        
        return Response(
            {
                "message": "Coupons fetched successfully",
                "Coupons": serializer.data
            },status=status.HTTP_200_OK
        )