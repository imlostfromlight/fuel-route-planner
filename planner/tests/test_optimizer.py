import random
from math import inf
from unittest import TestCase

from planner.services.optimizer import cheapest_refuels, plan_refuels


def cost_of(plan, prices):
    return sum(prices[i] * amount for i, amount in plan)


def brute_force_cost(miles, prices, distance, max_range, initial_range):
    """Try every whole-mile fuel level at every station."""
    levels = {initial_range: 0}
    position = 0
    for mile, price in zip(miles, prices):
        arrived = {f - (mile - position): c for f, c in levels.items() if f >= mile - position}
        position = mile
        levels = {}
        for fuel, cost in arrived.items():
            for level in range(fuel, max_range + 1):
                total = cost + (level - fuel) * price
                levels[level] = min(total, levels.get(level, inf))
    return min((c for f, c in levels.items() if f >= distance - position), default=inf)


class OptimizerTests(TestCase):
    def test_short_trip_needs_no_refuel(self):
        self.assertEqual(cheapest_refuels([100], [3.0], 400, 500, 500), [])

    def test_buys_only_enough_to_reach_cheaper_station(self):
        plan = cheapest_refuels([400, 600], [4.0, 3.0], 1000, 500, 500)
        self.assertEqual(plan, [(0, 100), (1, 400)])

    def test_fills_up_before_expensive_stretch(self):
        plan = cheapest_refuels([400, 600], [3.0, 4.0], 1000, 500, 500)
        self.assertEqual(plan, [(0, 400), (1, 100)])

    def test_impossible_when_gap_exceeds_range(self):
        self.assertIsNone(cheapest_refuels([100, 700], [3.0, 3.0], 900, 500, 500))
        self.assertIsNone(cheapest_refuels([], [], 501, 500, 500))

    def test_matches_brute_force_on_random_trips(self):
        rng = random.Random(1)
        feasible = 0
        for _ in range(400):
            distance = rng.randint(20, 60)
            miles = sorted(rng.randint(0, distance) for _ in range(rng.randint(0, 8)))
            prices = [rng.randint(1, 9) for _ in miles]
            initial = rng.randint(0, 20)
            expected = brute_force_cost(miles, prices, distance, 20, initial)
            plan = cheapest_refuels(miles, prices, distance, 20, initial)
            actual = inf if plan is None else cost_of(plan, prices)
            self.assertAlmostEqual(actual, expected)
            feasible += expected < inf
        self.assertGreater(feasible, 100)

    def test_skips_stops_that_barely_save_money(self):
        miles, prices = [400, 450], [3.01, 3.00]
        self.assertEqual(plan_refuels(miles, prices, 900, 500, 410, 0), [(0, 40), (1, 450)])
        # Buying everything at the first station costs only 4.5 more.
        self.assertEqual(plan_refuels(miles, prices, 900, 500, 410, 10), [(0, 490)])

    def test_pruning_never_makes_a_trip_infeasible(self):
        plan = plan_refuels([400, 800], [3.0, 3.0], 1200, 500, 500, 1e9)
        self.assertEqual([i for i, _ in plan], [0, 1])
