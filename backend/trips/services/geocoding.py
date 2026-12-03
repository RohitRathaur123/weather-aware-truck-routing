"""Place search via Photon (OpenStreetMap data, free, no key)."""
from django.conf import settings

from .http import get_json


def _label(props):
    name = props.get("name") or props.get("street") or ""
    if props.get("housenumber") and props.get("street"):
        name = f"{props['housenumber']} {props['street']}"
    parts = [name, props.get("city") if props.get("city") != name else None, props.get("state"), props.get("countrycode")]
    return ", ".join(p for p in parts if p)


def search(query, limit=6, bias=None):
    params = {"q": query, "limit": limit, "lang": "en"}
    if bias:
        params["lat"], params["lon"] = bias
    data = get_json(settings.PHOTON_URL, params, timeout=10, cache_seconds=24 * 3600)
    results = []
    for f in data.get("features", []):
        lon, lat = f["geometry"]["coordinates"]
        results.append({"label": _label(f["properties"]), "lat": lat, "lon": lon})
    # Photon can return the same town several times (node, relation, etc).
    seen, unique = set(), []
    for r in results:
        if r["label"] not in seen:
            seen.add(r["label"])
            unique.append(r)
    return unique
