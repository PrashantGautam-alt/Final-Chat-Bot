"""
City and state from coordinates (24 Dec): real, public points.  No internet.
  .venv/bin/python -m interview.test_places
"""
import re, time, unittest

from interview import places

DN = "Dadra and Nagar Haveli and Daman and Diu"
STATES = """Andaman and Nicobar Islands|Andhra Pradesh|Arunachal Pradesh|Assam|Bihar|Chandigarh|Chhattisgarh|%s|Delhi|Goa|Gujarat|Haryana|Himachal Pradesh|
Jammu and Kashmir|Jharkhand|Karnataka|Kerala|Ladakh|Lakshadweep|Madhya Pradesh|Maharashtra|Manipur|Meghalaya|Mizoram|Nagaland|Odisha|Puducherry|Punjab|
Rajasthan|Sikkim|Tamil Nadu|Telangana|Tripura|Uttar Pradesh|Uttarakhand|West Bengal""".replace("\n", "") % DN


class Places(unittest.TestCase):
    def all(self, state, *points):
        for p in points:
            self.assertEqual(places.state_of(*p), state, p)

    def test_todays_36_names(self):
        self.assertEqual({b[0] for b in places._borders()}, set(STATES.split("|"))); self.assertEqual({t[4] for t in places._towns()} - set(STATES.split("|")), set())

    def test_new_states_and_borders(self):
        self.all("Telangana", (17.385, 78.4867), (17.9689, 79.5941), (18.6725, 78.0941), (19.6641, 78.532), (17.6688, 80.8936))      # Hyderabad, Warangal, Nizamabad, Adilabad, Bhadrachalam
        self.all("Andhra Pradesh", (16.5062, 80.648), (17.6868, 83.2185), (13.6288, 79.4192), (17.7430, 81.3900))      # Vijayawada, Visakhapatnam, Tirupati, Chintoor (moved from Telangana in 2014)
        self.all("Ladakh", (34.1526, 77.5771), (34.5539, 76.1349), (33.4669, 76.8842), (34.6090, 77.5000))      # Leh, Kargil, Padum, Nubra
        self.all("Jammu and Kashmir", (34.0837, 74.7973), (32.7266, 74.857), (33.7311, 75.1487), (33.3116, 75.7662), (34.1970, 74.3636))     # Srinagar, Jammu, Anantnag, Kishtwar, Baramulla
        self.all(DN, (20.3974, 72.8328), (20.7144, 70.9874), (20.2766, 73.0083))      # Daman, Diu, Silvassa: one territory since 2020
        self.all("Uttarakhand", (30.3165, 78.0322)); self.all("Jharkhand", (23.3441, 85.3096)); self.all("Chhattisgarh", (21.2514, 81.6296))
        self.all("Puducherry", (11.9416, 79.8083), (10.9254, 79.838), (11.701, 75.536), (16.7333, 82.2167))      # its four parts, inside three other states

    def test_both_sides_of_a_border(self):
        for a, sa, b, sb in (((12.7790, 77.7710), "Karnataka", (12.7409, 77.8253), "Tamil Nadu"),       # Attibele / Hosur
                             ((16.3990, 74.3820), "Karnataka", (16.5790, 74.3150), "Maharashtra"),      # Nipani / Kagal
                             ((17.9133, 77.5301), "Karnataka", (17.6814, 77.6074), "Telangana"),        # Bidar / Zaheerabad
                             ((28.4595, 77.0266), "Haryana", (28.5921, 77.0460), "Delhi"), ((28.5700, 77.3260), "Uttar Pradesh", (28.6139, 77.2090), "Delhi"),
                             ((30.7046, 76.7179), "Punjab", (30.7333, 76.7794), "Chandigarh")):
            self.all(sa, a); self.all(sb, b)

    def test_close_to_a_border_is_not_certain(self):
        """Walk from Attibele to Hosur: the state changes once, and around the change both are named."""
        seen = []
        for i in range(101):
            p = places.look_up(12.7790 - .0381 * i / 100, 77.7710 + .0543 * i / 100, 10)
            seen.append((p["state"], tuple(p["maybe"])))
        order = [s for i, (s, _) in enumerate(seen) if not i or s != seen[i - 1][0]]
        self.assertEqual(order, ["Karnataka", "Tamil Nadu"]); k = [s for s, _ in seen].index("Tamil Nadu")
        self.assertEqual((seen[k - 1], seen[k]), (("Karnataka", ("Tamil Nadu",)), ("Tamil Nadu", ("Karnataka",)))); self.assertEqual(seen[-1], ("Tamil Nadu", ()))
        far = places.look_up(12.7409, 77.8253, 20000)      # the same town, but the position is 20 km rough
        self.assertEqual((far["maybe"], "city" in far), (["Karnataka"], False))

    def test_sea_and_other_countries(self):
        for p in ((17, 69), (13, 82.5), (8.5, 74.8), (0, 0), (27.7172, 85.324), (23.81, 90.41), (31.52, 74.35), (6.9271, 79.8612), (27.4728, 89.639), (51.5, -.12), (-33.9, 151.2), (90, 180), (-90, -180)):
            self.assertEqual(places.look_up(*p, 15), {"state": None, "maybe": [], "outside": True}, p)

    def test_beach_and_harbour(self):
        p = places.look_up(18.9220, 72.8347, 15); self.assertEqual((p["state"], p["outside"]), ("Maharashtra", False))      # Gateway of India

    def test_city_or_nearest_town(self):
        for lat, lon, city in ((18.5204, 73.8567, "Pune"), (19.2183, 72.9781, "Thane"), (17.6868, 83.2185, "Visakhapatnam"), (12.9716, 77.5946, "Bengaluru"), (28.4595, 77.0266, "Gurugram"),
                               (28.6139, 77.2090, "Delhi"), (22.5726, 88.3639, "Kolkata"), (26.1445, 91.7362, "Guwahati")):
            self.assertEqual(places.look_up(lat, lon, 15).get("city"), city)
        p = places.look_up(18.70, 73.40, 15); self.assertEqual((p.get("city"), p["nearest"]), (None, "Lonavla")); self.assertTrue(5 < p["km"] < 7)

    def test_quick(self):
        places.look_up(20, 78); t = time.time()
        for i in range(50):
            places.look_up(20 + i / 10, 78, 100)
        self.assertLess(time.time() - t, 2.5)

    def test_credits(self):
        for f in (places.DIR / "CREDITS.md", places.DIR.parent.parent / "README.md"):
            for w in ("GeoNames", "DataMeet", "geoBoundaries", "CC BY 4.0", "CC BY 2.5 IN"):
                self.assertIn(w, f.read_text(encoding="utf-8"), f.name)


if __name__ == "__main__":
    unittest.main()
