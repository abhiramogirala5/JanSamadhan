"""Nominatim (OpenStreetMap) forward/reverse geocoding wrapper with graceful fallback."""

import httpx

NOMINATIM_URL = "https://nominatim.openstreetmap.org"
USER_AGENT = "JanSamadhan/1.0 (civic-complaints-app)"


def reverse_geocode(latitude: float, longitude: float, timeout: float = 5.0) -> dict:
    try:
        with httpx.Client(timeout=timeout, headers={"User-Agent": USER_AGENT}) as client:
            resp = client.get(
                f"{NOMINATIM_URL}/reverse",
                params={"lat": latitude, "lon": longitude, "format": "json", "addressdetails": 1},
            )
            resp.raise_for_status()
            data = resp.json()
        addr = data.get("address") or {}
        address_str = ", ".join(
            part
            for part in [
                addr.get("road"),
                addr.get("suburb"),
                addr.get("neighbourhood"),
                addr.get("city") or addr.get("town") or addr.get("village"),
            ]
            if part
        )
        return {
            "address": address_str or data.get("display_name", ""),
            "pincode": addr.get("postcode", ""),
            "state": addr.get("state"),
            "district": addr.get("state_district") or addr.get("county") or addr.get("city"),
        }
    except Exception:
        return {"address": "", "pincode": "", "state": None, "district": None}


def forward_geocode(address: str, country: str = "in", timeout: float = 5.0) -> dict | None:
    if not address or len(address.strip()) < 3:
        return None
    try:
        with httpx.Client(timeout=timeout, headers={"User-Agent": USER_AGENT}) as client:
            resp = client.get(
                f"{NOMINATIM_URL}/search",
                params={
                    "q": address.strip(),
                    "format": "json",
                    "countrycodes": country.lower(),
                    "limit": 1,
                },
            )
            resp.raise_for_status()
            results = resp.json()
        if not results:
            return None
        first = results[0]
        return {
            "latitude": float(first["lat"]),
            "longitude": float(first["lon"]),
            "formatted_address": first.get("display_name", ""),
        }
    except Exception:
        return None
