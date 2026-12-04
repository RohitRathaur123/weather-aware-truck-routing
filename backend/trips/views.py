import logging
from datetime import datetime, timedelta, timezone

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from . import planner
from .serializers import PlaceSerializer, TripRequestSerializer
from .services import geocoding
from .services.http import UpstreamError

log = logging.getLogger(__name__)

ERROR = inline_serializer("Error", {"detail": serializers.CharField()})

PLAN_EXAMPLE = OpenApiExample(
    "Dallas to Denver",
    request_only=True,
    value={
        "origin": {"label": "Dallas, Texas, US", "lat": 32.7767, "lon": -96.797},
        "destination": {"label": "Denver, Colorado, US", "lat": 39.7392, "lon": -104.9903},
        # Tomorrow on the hour, so "Try it out" passes validation without any editing.
        "departure": (datetime.now(timezone.utc) + timedelta(days=1)).strftime("%Y-%m-%dT%H:00:00Z"),
        "load_lb": 35000,
        "interval_mi": 25,
    },
)


class PlanThrottle(AnonRateThrottle):
    rate = "20/min"


@extend_schema(
    tags=["Trips"],
    summary="Plan a trip",
    description=(
        "Returns up to three routes. Each has checkpoints with the ETA, the weather at that ETA and a risk "
        "level, plus miles per risk level, average risk, rank and the reasons for the recommendation. "
        "Also returns warnings and 49 hourly heatmap frames (departure to +48 h)."
    ),
    request=TripRequestSerializer,
    examples=[PLAN_EXAMPLE],
    responses={
        200: OpenApiTypes.OBJECT,
        400: OpenApiResponse(description="Invalid input; the errors are listed per field."),
        502: OpenApiResponse(ERROR, description="The routing or weather service failed or is rate-limiting."),
    },
)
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


@extend_schema(
    tags=["Trips"],
    summary="Search places",
    description="Suggestions for the origin and destination boxes (Photon, OpenStreetMap data).",
    parameters=[OpenApiParameter("q", str, required=True, description="At least 3 characters, e.g. denver")],
    responses={
        200: inline_serializer("PlaceResults", {"results": PlaceSerializer(many=True)}),
        502: OpenApiResponse(ERROR, description="The place search service failed."),
    },
)
@api_view(["GET"])
def geocode(request):
    query = request.query_params.get("q", "").strip()
    if len(query) < 3:
        return Response({"results": []})
    try:
        return Response({"results": geocoding.search(query[:120])})
    except UpstreamError as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)


@extend_schema(
    tags=["System"],
    summary="Health check",
    responses=inline_serializer("Health", {"status": serializers.CharField()}),
)
@api_view(["GET"])
def health(request):
    return Response({"status": "ok"})
