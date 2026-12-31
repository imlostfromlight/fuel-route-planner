import numpy as np

EARTH_RADIUS_MILES = 3958.8


def haversine_miles(a, b):
    """Distance between points given as arrays of (latitude, longitude) degrees."""
    a, b = np.radians(a), np.radians(b)
    half = (b - a) / 2
    h = (
        np.sin(half[..., 0]) ** 2
        + np.cos(a[..., 0]) * np.cos(b[..., 0]) * np.sin(half[..., 1]) ** 2
    )
    return 2 * EARTH_RADIUS_MILES * np.arcsin(np.sqrt(h))


def unit_vectors(points):
    """(latitude, longitude) degrees -> points on the unit sphere, shape (n, 3)."""
    lat, lon = np.radians(points).T
    return np.column_stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)])
