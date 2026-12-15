"""
Lab 7: Implementing Behavior Trees with Python for Autonomous Agents
Shubhashish Garimella (24215225) | BDA403-6N Agentic AI | 6BDA

Campus delivery robot controlled by a py_trees behaviour tree.
The robot picks up a parcel at the campus office, carries it to a staff room,
delivers it and goes back to the charging dock. A low battery always has
priority, and a blocked corridor makes the robot retry on another route.

Run:
    pip install py_trees
    python lab7_behavior_tree.py                # all three scenarios
    python lab7_behavior_tree.py --scenario obstacle --ticks 20 --period 0.5

Tree (root is a Selector, so the first child that does not fail wins):

    ? Root (Selector)
    |-- -> Recharge (Sequence)
    |   |-- Inverter: BatteryLow  (wraps BatteryOK)
    |   `-- GoToDock              (drives to the dock, then charges)
    |-- -> Deliver (Sequence)
    |   |-- ParcelAvailable
    |   |-- PickParcel
    |   |-- Retry x3: TryRoute
    |   |   `-- Timeout 6 s: Travel (Sequence)
    |   |       |-- PathClear
    |   |       `-- MoveToDestination
    |   |-- DeliverParcel
    |   `-- ReturnToDock
    `-- Idle

All shared state (battery, parcel status, obstacle flag, position, route) lives
on the py_trees blackboard. No behaviour uses a global variable.
"""

import argparse
import sys
import time

import py_trees
from py_trees.common import Access, Status

# ----------------------------------------------------------------------------
# Settings
# ----------------------------------------------------------------------------
LOW_BATTERY = 20.0        # below this the robot must go and charge
MOVE_COST = 5.0           # battery used per tick while moving
CHARGE_RATE = 25.0        # battery gained per tick at the dock
FULL_CHARGE = 100.0
TICKS_TO_DESTINATION = 4  # MoveToDestination returns RUNNING for these ticks
TICKS_TO_DOCK = 2         # ticks to drive back to the dock

ROUTES = ["Route A (main corridor)", "Route B (via library block)",
          "Route C (outside path)"]


class RobotBehaviour(py_trees.behaviour.Behaviour):
    """Base class: every node gets the same blackboard client and keys."""

    def __init__(self, name: str):
        super().__init__(name)
        self.bb = self.attach_blackboard_client(name=name)
        for key in ["battery", "parcel_status", "obstacle", "position",
                    "route_index", "blocked_routes", "destination", "log"]:
            self.bb.register_key(key=key, access=Access.WRITE)

    def note(self, text: str) -> None:
        """Keep a short trace of what the robot did (used in the README)."""
        self.bb.log.append(text)


# ----------------------------------------------------------------------------
# Conditions (return SUCCESS or FAILURE straight away, never RUNNING)
# ----------------------------------------------------------------------------
class BatteryOK(RobotBehaviour):
    def update(self) -> Status:
        if self.bb.battery >= LOW_BATTERY:
            self.feedback_message = f"battery {self.bb.battery:.0f}% ok"
            return Status.SUCCESS
        self.feedback_message = f"battery {self.bb.battery:.0f}% low"
        return Status.FAILURE


class ParcelAvailable(RobotBehaviour):
    """True while there is a parcel that still has to be delivered."""

    def update(self) -> Status:
        if self.bb.parcel_status in ("waiting", "picked"):
            self.feedback_message = f"parcel {self.bb.parcel_status}"
            return Status.SUCCESS
        self.feedback_message = f"no parcel ({self.bb.parcel_status})"
        return Status.FAILURE


class PathClear(RobotBehaviour):
    """Checks the current route. If it is blocked, the robot marks it and
    switches to the next route, then reports FAILURE so the Retry decorator
    above it can try again on the new route."""

    def update(self) -> Status:
        route = ROUTES[self.bb.route_index]
        if self.bb.obstacle and route in self.bb.blocked_routes:
            next_index = min(self.bb.route_index + 1, len(ROUTES) - 1)
            self.note(f"obstacle on {route}, switching to {ROUTES[next_index]}")
            self.bb.route_index = next_index
            self.feedback_message = f"{route} blocked"
            return Status.FAILURE
        self.feedback_message = f"{route} clear"
        return Status.SUCCESS


# ----------------------------------------------------------------------------
# Actions
# ----------------------------------------------------------------------------
class GoToDock(RobotBehaviour):
    """Drives to the charging dock (RUNNING), then charges (RUNNING) until the
    battery is full, then SUCCESS."""

    def initialise(self) -> None:
        self.ticks_driving = 0 if self.bb.position != "dock" else TICKS_TO_DOCK
        self.note(f"low battery ({self.bb.battery:.0f}%), heading to dock")

    def update(self) -> Status:
        if self.ticks_driving < TICKS_TO_DOCK:
            self.ticks_driving += 1
            self.bb.position = "on the way to dock"
            self.bb.battery = max(self.bb.battery - 1.0, 0.0)  # slow, careful drive
            self.feedback_message = "driving to dock"
            return Status.RUNNING
        self.bb.position = "dock"
        if self.bb.battery < FULL_CHARGE:
            self.bb.battery = min(self.bb.battery + CHARGE_RATE, FULL_CHARGE)
            self.feedback_message = f"charging {self.bb.battery:.0f}%"
            return Status.RUNNING if self.bb.battery < FULL_CHARGE else Status.SUCCESS
        return Status.SUCCESS


class PickParcel(RobotBehaviour):
    def update(self) -> Status:
        if self.bb.parcel_status == "picked":
            self.feedback_message = "already carrying parcel"
            return Status.SUCCESS
        self.bb.position = "campus office"
        self.bb.parcel_status = "picked"
        self.note(f"picked parcel for {self.bb.destination}")
        self.feedback_message = "parcel picked"
        return Status.SUCCESS


class MoveToDestination(RobotBehaviour):
    """Takes a few ticks (RUNNING) and uses battery on every tick."""

    def initialise(self) -> None:
        self.progress = 0
        self.note(f"moving on {ROUTES[self.bb.route_index]}")

    def update(self) -> Status:
        self.bb.battery = max(self.bb.battery - MOVE_COST, 0.0)
        self.progress += 1
        if self.progress < TICKS_TO_DESTINATION:
            self.bb.position = f"{self.progress}/{TICKS_TO_DESTINATION} of the way"
            self.feedback_message = f"moving, battery {self.bb.battery:.0f}%"
            return Status.RUNNING
        self.bb.position = self.bb.destination
        self.feedback_message = "arrived"
        return Status.SUCCESS


class DeliverParcel(RobotBehaviour):
    def update(self) -> Status:
        if self.bb.position != self.bb.destination:
            self.feedback_message = "not at destination"
            return Status.FAILURE
        self.bb.parcel_status = "delivered"
        self.note(f"delivered parcel at {self.bb.destination}")
        self.feedback_message = "delivered"
        return Status.SUCCESS


class ReturnToDock(RobotBehaviour):
    def initialise(self) -> None:
        self.ticks = 0

    def update(self) -> Status:
        self.bb.battery = max(self.bb.battery - MOVE_COST, 0.0)
        self.ticks += 1
        if self.ticks < TICKS_TO_DOCK:
            self.bb.position = "returning to dock"
            self.feedback_message = "returning"
            return Status.RUNNING
        self.bb.position = "dock"
        self.bb.route_index = 0          # next job starts on the main route again
        self.note("back at dock, job done")
        self.feedback_message = "at dock"
        return Status.SUCCESS


class Idle(RobotBehaviour):
    def update(self) -> Status:
        self.feedback_message = "waiting at dock for the next parcel"
        return Status.SUCCESS


# ----------------------------------------------------------------------------
# Tree
# ----------------------------------------------------------------------------
def create_tree() -> py_trees.behaviour.Behaviour:
    # Decorator 1: Inverter.
    # The Recharge branch must run when the battery is NOT ok. Instead of
    # writing a second "BatteryLow" class that repeats the same check, the
    # Inverter flips BatteryOK (SUCCESS <-> FAILURE). One condition, used both ways.
    battery_low = py_trees.decorators.Inverter(name="BatteryLow?", child=BatteryOK("BatteryOK"))
    recharge = py_trees.composites.Sequence(
        name="Recharge", memory=True, children=[battery_low, GoToDock("GoToDock")])

    travel = py_trees.composites.Sequence(
        name="Travel", memory=False,
        children=[PathClear("PathClear"), MoveToDestination("MoveToDestination")])

    # Decorator 2: Timeout.
    # A single trip should take about TICKS_TO_DESTINATION ticks. If the robot
    # is stuck on a route for longer than 6 seconds (for example a lift is out
    # of order), the Timeout turns RUNNING into FAILURE so the robot gives up
    # that attempt instead of waiting forever.
    timed_travel = py_trees.decorators.Timeout(name="Timeout 6s", child=travel, duration=6.0)

    # Decorator 3: Retry.
    # When PathClear finds an obstacle it switches to the next route and fails.
    # Retry catches that failure and runs Travel again (now on the new route),
    # up to 3 attempts, which is one attempt per route. Only after 3 failures
    # does the whole delivery fail.
    try_route = py_trees.decorators.Retry(name="Retry x3", child=timed_travel, num_failures=3)

    deliver = py_trees.composites.Sequence(
        name="Deliver", memory=True,
        children=[ParcelAvailable("ParcelAvailable"), PickParcel("PickParcel"), try_route,
                  DeliverParcel("DeliverParcel"), ReturnToDock("ReturnToDock")])

    # Root Selector without memory: every tick it starts again from Recharge,
    # so a low battery interrupts a delivery that is in progress.
    root = py_trees.composites.Selector(
        name="Root", memory=False, children=[recharge, deliver, Idle("Idle")])
    return root


SCENARIOS = {
    "normal": {"title": "a) Normal delivery", "battery": 90.0, "obstacle": False,
               "blocked_routes": []},
    "low_battery": {"title": "b) Low battery at the start", "battery": 15.0, "obstacle": False,
                    "blocked_routes": []},
    "obstacle": {"title": "c) Obstacle on the path", "battery": 90.0, "obstacle": True,
                 "blocked_routes": [ROUTES[0]]},
}


def setup_blackboard(config: dict) -> py_trees.blackboard.Client:
    py_trees.blackboard.Blackboard.clear()
    bb = py_trees.blackboard.Client(name="Setup")
    for key in ["battery", "parcel_status", "obstacle", "position", "route_index",
                "blocked_routes", "destination", "log"]:
        bb.register_key(key=key, access=Access.WRITE)
    bb.battery = config["battery"]
    bb.parcel_status = "waiting"
    bb.obstacle = config["obstacle"]
    bb.blocked_routes = list(config["blocked_routes"])
    bb.position = "campus office"
    bb.route_index = 0
    bb.destination = "Staff Room B-204"
    bb.log = []
    return bb


def run_scenario(key: str, ticks: int = 20, period: float = 0.5, out=sys.stdout) -> dict:
    config = SCENARIOS[key]
    bb = setup_blackboard(config)
    root = create_tree()
    tree = py_trees.trees.BehaviourTree(root)
    tree.setup(timeout=5)

    print("=" * 72, file=out)
    print(f"Scenario {config['title']}  | start battery {config['battery']:.0f}%"
          f"  | obstacle: {config['obstacle']}", file=out)
    print("=" * 72, file=out)
    for i in range(1, ticks + 1):
        tree.tick()
        print(f"\n--- Tick {i} | battery {bb.battery:.0f}% | position: {bb.position}"
              f" | parcel: {bb.parcel_status} | route: {ROUTES[bb.route_index]}", file=out)
        print(py_trees.display.unicode_tree(root, show_status=True), file=out)
        if period:
            time.sleep(period)
    print("\nWhat happened:", file=out)
    for line in bb.log:
        print(f"  - {line}", file=out)
    print(f"Final: battery {bb.battery:.0f}%, parcel {bb.parcel_status}, position {bb.position}\n",
          file=out)
    return {"battery": bb.battery, "parcel": bb.parcel_status, "position": bb.position,
            "log": list(bb.log)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Campus delivery robot behaviour tree")
    parser.add_argument("--scenario", choices=list(SCENARIOS) + ["all"], default="all")
    parser.add_argument("--ticks", type=int, default=20)
    parser.add_argument("--period", type=float, default=0.5, help="seconds between ticks")
    parser.add_argument("--dot", action="store_true",
                        help="also save the tree as a Graphviz image (needs Graphviz and pydot)")
    args = parser.parse_args()

    if args.dot:
        py_trees.display.render_dot_tree(create_tree(), name="lab7_tree")

    print("Tree structure:\n")
    print(py_trees.display.ascii_tree(create_tree()))
    keys = list(SCENARIOS) if args.scenario == "all" else [args.scenario]
    for key in keys:
        run_scenario(key, ticks=args.ticks, period=args.period)


if __name__ == "__main__":
    main()
