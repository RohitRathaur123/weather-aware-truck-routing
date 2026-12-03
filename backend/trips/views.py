import logging

from rest_framework import status
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from . import planner
from .serializers import TripRequestSerializer
from .services import geocoding
from .services.http import UpstreamError

log = logging.getLogger(__name__)


class PlanThrottle(AnonRateThrottle):
    rate = "20/min"


@api_view(["POST"])
@throttle_classes([PlanThrottle])
def plan(request):
    serializer = TripRequestSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    try:
        result = planner.plan_trip(
            origin=dict(data["origin"]),
            destination=dict(data["destination"]),
            departure=data["departure"],
            load_lb=data["load_lb"],
            interval_mi=int(data["interval_mi"]),
        )
    except UpstreamError as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
    except Exception:  # keep the SPA on a readable JSON error instead of an HTML 500 page
        log.exception("Trip planning failed")
        return Response(
            {"detail": "Something went wrong while planning this trip. Please try again."},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
    return Response(result)


@api_view(["GET"])
def geocode(request):
    query = request.query_params.get("q", "").strip()
    if len(query) < 3:
        return Response({"results": []})
    try:
        return Response({"results": geocoding.search(query[:120])})
    except UpstreamError as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)


@api_view(["GET"])
def health(request):
    return Response({"status": "ok"})
