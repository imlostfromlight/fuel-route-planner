from django.urls import path

from planner.views import RouteView, home, route_map

urlpatterns = [
    path("", home, name="home"),
    path("api/route/", RouteView.as_view(), name="route"),
    path("map/", route_map, name="route-map"),
]
