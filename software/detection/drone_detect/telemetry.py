import math

class SimulatedTelemetry:
    def __init__(self, start_lat=1.3010, start_lon=103.9120,
                 altitude=60.0, speed=8.0, heading=90.0, hfov=82.0):
        self.start_lat = start_lat
        self.start_lon = start_lon
        self.altitude = altitude      # metres above the water
        self.speed = speed            # metres per second
        self.heading = heading        # degrees: 0 = north, 90 = east
        self.hfov = hfov              # camera's horizontal field of view, degrees

    def at(self, timestamp):
        distance = self.speed * timestamp
        north = distance * math.cos(math.radians(self.heading))
        east = distance * math.sin(math.radians(self.heading))
        lat, lon = self.offset(self.start_lat, self.start_lon, north, east)
        return {"drone_lat": round(lat, 7), "drone_lon": round(lon, 7),
                "altitude": self.altitude, "heading": self.heading,
                "speed": self.speed}

    def offset(self, lat, lon, north, east):
        new_lat = lat + north / 111320
        new_lon = lon + east / (111320 * math.cos(math.radians(lat)))
        return new_lat, new_lon

    def object_position(self, telem, bbox, frame_w, frame_h):
        # assumes the camera points straight down, with the top of the image facing the heading
        ground_width = 2 * telem["altitude"] * math.tan(math.radians(self.hfov / 2))
        m_per_px = ground_width / frame_w

        cx = (bbox[0] + bbox[2]) / 2
        cy = (bbox[1] + bbox[3]) / 2
        right = (cx - frame_w / 2) * m_per_px
        forward = (frame_h / 2 - cy) * m_per_px

        h = math.radians(telem["heading"])
        north = forward * math.cos(h) - right * math.sin(h)
        east = forward * math.sin(h) + right * math.cos(h)

        lat, lon = self.offset(telem["drone_lat"], telem["drone_lon"], north, east)
        return round(lat, 7), round(lon, 7)