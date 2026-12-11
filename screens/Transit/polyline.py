"""Google encoded-polyline decoder.

The Transit API returns route geometry (`route_details.itineraries[].shape`) as a
Google encoded polyline string. This pure-Python decoder turns it into a list of
(lat, lon) tuples. Kept dependency-free and side-effect-free so it can be unit
tested headlessly (no Kivy / GL required).
"""


def decode(encoded, precision=5):
    """Decode a Google encoded polyline string into a list of (lat, lon) tuples.

    :param encoded: the encoded polyline string
    :param precision: coordinate precision (Google default is 5 decimal places)
    :return: list of (lat, lon) float tuples
    """
    if not encoded:
        return []

    coordinates = []
    index = 0
    lat = 0
    lon = 0
    length = len(encoded)
    factor = float(10 ** precision)

    while index < length:
        # Each coordinate component (lat then lon) is a signed varint-style delta.
        for is_lon in (False, True):
            shift = 0
            result = 0
            while True:
                if index >= length:
                    # Truncated input — return what we have rather than raising.
                    return coordinates
                byte = ord(encoded[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            # Convert the zig-zag encoded value back to a signed delta.
            delta = ~(result >> 1) if (result & 1) else (result >> 1)
            if is_lon:
                lon += delta
            else:
                lat += delta
        coordinates.append((lat / factor, lon / factor))

    return coordinates
