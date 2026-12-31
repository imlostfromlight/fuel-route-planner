"""Choose where to refuel and how much to buy.

Pure Python with no Django imports. Distances are miles; amounts of fuel are also
expressed in miles, so the vehicle's consumption does not matter here.
"""

from math import inf

EPSILON = 1e-6


def cheapest_refuels(miles, prices, distance, max_range, initial_range):
    """Minimum-cost refuelling plan, or None if the trip is impossible.

    `miles` must be ascending. Returns [(station_index, miles_of_fuel_bought), ...].

    This is the classic greedy, which is provably optimal: at each station buy just
    enough to reach the next one that is no more expensive (the destination counts as
    free), or fill the tank if that is out of range. Runs in O(n).
    """
    stops = [*miles, distance]
    costs = [*prices, -inf]

    # next_cheaper[i]: first later stop with a price <= costs[i] (monotonic stack).
    next_cheaper = [0] * len(stops)
    stack = []
    for i, cost in enumerate(costs):
        while stack and costs[stack[-1]] >= cost:
            next_cheaper[stack.pop()] = i
        stack.append(i)

    refuels = []
    fuel, position = initial_range, 0.0
    for i, mile in enumerate(miles):
        fuel -= mile - position
        position = mile
        if fuel < -EPSILON:
            return None
        needed = min(stops[next_cheaper[i]] - mile, max_range)
        if needed - fuel > EPSILON:
            refuels.append((i, needed - fuel))
            fuel = needed
    return refuels if fuel - (distance - position) >= -EPSILON else None


def plan_refuels(miles, prices, distance, max_range, initial_range, min_saving=0.0):
    """Cheapest plan, minus the stops that are not worth making.

    The pure minimum contains stops that save only cents. The least useful stop is
    dropped repeatedly for as long as doing so costs less than `min_saving`, which is in
    the units of price * miles. With min_saving=0 the exact optimum is returned.
    """

    def solve(indices):
        plan = cheapest_refuels(
            [miles[i] for i in indices],
            [prices[i] for i in indices],
            distance,
            max_range,
            initial_range,
        )
        if plan is None:
            return inf, None
        plan = [(indices[i], amount) for i, amount in plan]
        return sum(prices[i] * amount for i, amount in plan), plan

    cost, plan = solve(range(len(miles)))
    while plan:
        used = [i for i, _ in plan]
        new_cost, new_plan = min(
            (solve([i for i in used if i != skipped]) for skipped in used), key=lambda s: s[0]
        )
        if new_cost - cost >= min_saving:
            break
        cost, plan = new_cost, new_plan
    return plan
