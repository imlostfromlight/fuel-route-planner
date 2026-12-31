from urllib.parse import urlencode

from django.shortcuts import render
from django.urls import reverse
from django.utils.html import json_script
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.utils.encoders import JSONEncoder
from rest_framework.views import APIView

from planner.serializers import TripQuerySerializer
from planner.services.trip import plan_trip


def _plan_from_query(request):
    query = TripQuerySerializer(data=request.GET)
    query.is_valid(raise_exception=True)
    return plan_trip(**query.validated_data)


class RouteView(APIView):
    """GET /api/route/?start=...&finish=..."""

    def get(self, request):
        plan = _plan_from_query(request)
        map_url = f"{reverse('route-map')}?{urlencode(request.GET.dict())}"
        return Response({"map_url": request.build_absolute_uri(map_url), **plan})


FUEL_CHOICES = [("500", "Full tank"), ("250", "Half tank"), ("50", "Almost empty"), ("0", "Empty")]
SAVING_CHOICES = [("5", "Fewer stops"), ("0", "Lowest cost")]


def _render_page(request, status=200, **context):
    context |= {
        "query": request.GET,
        "fuel_choices": FUEL_CHOICES,
        "saving_choices": SAVING_CHOICES,
    }
    return render(request, "planner/map.html", context, status=status)


def home(request):
    return _render_page(request)


def route_map(request):
    """The same plan drawn on an interactive map. Reuses the cached route."""
    try:
        plan = _plan_from_query(request)
    except ValidationError as exc:
        error = " ".join(f"{field}: {' '.join(errors)}" for field, errors in exc.detail.items())
        return _render_page(request, status=400, error=error)
    except APIException as exc:
        return _render_page(request, status=exc.status_code, error=exc.detail)
    # json_script escapes the data, so names cannot break out of the <script> tag.
    return _render_page(request, plan=plan, plan_json=json_script(plan, "plan", JSONEncoder))
