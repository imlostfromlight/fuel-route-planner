from rest_framework.exceptions import APIException


class LocationNotFound(APIException):
    status_code = 400
    default_code = "location_not_found"


class NoRouteFound(APIException):
    status_code = 422
    default_code = "no_route"


class TripNotFeasible(APIException):
    status_code = 422
    default_code = "trip_not_feasible"


class UpstreamError(APIException):
    status_code = 502
    default_code = "upstream_error"
