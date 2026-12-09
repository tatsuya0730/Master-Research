import unittest
from battle_effects import breath_bursts


class BreathTests(unittest.TestCase):
    centers = {'boss': (310, 170), 0: (780, 180)}

    def test_explosion_center_is_fixed_while_radius_grows_then_expires(self):
        early = {n: (center, radius) for n, center, radius, age
                 in breath_bursts(self.centers, 0, .12)}
        later = {n: (center, radius) for n, center, radius, age
                 in breath_bursts(self.centers, 0, .24)}
        self.assertEqual(early[0][0], later[0][0])
        self.assertGreater(later[0][1], early[0][1])
        self.assertNotIn(0, {n for n, *_ in breath_bursts(self.centers, 0, .5)})
        self.assertFalse(list(breath_bursts(self.centers, 0, 1)))

    def test_target_explosion_is_larger_and_appears_later(self):
        early = {n: (center, radius) for n, center, radius, age
                 in breath_bursts(self.centers, 0, .22)}
        late = {n: (center, radius) for n, center, radius, age
                in breath_bursts(self.centers, 0, .76)}
        self.assertNotIn(11, early)
        self.assertEqual(late[11][0], self.centers[0])
        self.assertGreater(late[11][1], early[0][1])
