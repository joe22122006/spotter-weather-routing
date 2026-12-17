from rest_framework import serializers

from .providers.geocode import resolve
from .providers.http import ProviderError


class PlaceField(serializers.Field):
    """Accepts {"lat", "lon", "label"} from the autocomplete, or plain text to geocode."""

    def to_internal_value(self, data):
        if isinstance(data, str):
            if not data.strip():
                raise serializers.ValidationError("Enter a place.")
            try:
                return resolve(data)
            except ProviderError as exc:
                raise serializers.ValidationError(str(exc))
        if isinstance(data, dict):
            try:
                lat, lon = float(data["lat"]), float(data["lon"])
            except (KeyError, TypeError, ValueError):
                raise serializers.ValidationError("Place needs numeric lat and lon.")
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise serializers.ValidationError("Coordinates out of range.")
            return {"label": str(data.get("label") or f"{lat:.4f}, {lon:.4f}"), "lat": lat, "lon": lon}
        raise serializers.ValidationError("Give a place name or {lat, lon}.")

    def to_representation(self, value):
        return value


class PlanRequestSerializer(serializers.Serializer):
    origin = PlaceField()
    destination = PlaceField()
    departure = serializers.DateTimeField()
    load_lb = serializers.IntegerField(min_value=0, max_value=200_000)
    interval_mi = serializers.ChoiceField(choices=[10, 25, 50], default=25)
    hos = serializers.BooleanField(default=True)
    # Forecasts the browser fetched from Open-Meteo after this server hit its limit.
    weather = serializers.ListField(child=serializers.DictField(), required=False, max_length=2000)

    def validate(self, attrs):
        o, d = attrs["origin"], attrs["destination"]
        if abs(o["lat"] - d["lat"]) < 1e-4 and abs(o["lon"] - d["lon"]) < 1e-4:
            raise serializers.ValidationError("Origin and destination are the same place.")
        return attrs
