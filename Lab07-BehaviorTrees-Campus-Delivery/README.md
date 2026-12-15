# Lab 7: Behavior Trees with Python for Autonomous Agents

Shubhashish Garimella (24215225) · B.Sc. Data Science and AI, VI Semester · BDA403-6N Agentic AI

## Objective

Design and implement a behavior tree (BT) in Python with `py_trees` that controls a campus delivery robot, using sequences, a selector (fallback), decorators and a shared blackboard, and test how the robot reacts when conditions change.

## Scenario

A robot carries a parcel from the campus office to Staff Room B-204. It must:

- go to the charging dock if the battery is below 20%
- pick up the parcel, move to the destination and deliver it
- take another route if an obstacle blocks the path
- return to the dock when the job is done

## Tree design

![Tree diagram](screenshots/00_tree_diagram.png)

```
? Root (Selector, no memory)
|-- -> Recharge (Sequence)
|   |-- Inverter "BatteryLow?"  (wraps BatteryOK)
|   `-- GoToDock               drives to the dock, then charges to 100%
|-- -> Deliver (Sequence)
|   |-- ParcelAvailable
|   |-- PickParcel
|   |-- Retry x3
|   |   `-- Timeout 6 s
|   |       `-- -> Travel (Sequence): PathClear, MoveToDestination
|   |-- DeliverParcel
|   `-- ReturnToDock
`-- Idle                       waits at the dock for the next parcel
```

| Type | Nodes |
|---|---|
| Conditions | `BatteryOK`, `ParcelAvailable`, `PathClear` |
| Actions | `GoToDock`, `PickParcel`, `MoveToDestination`, `DeliverParcel`, `ReturnToDock`, `Idle` |
| Composites | `Root` (Selector), `Recharge`, `Deliver`, `Travel` (Sequences) |
| Decorators | `Inverter`, `Retry`, `Timeout` |

**Why the root is a Selector without memory:** on every tick the tree starts again from the `Recharge` branch. If the battery is fine, `Recharge` fails and the selector falls through to `Deliver`. If the battery drops below 20% at any point, `Recharge` succeeds first and interrupts whatever the robot was doing. That gives charging priority without any extra code.

**Why `Deliver` is a Sequence with memory:** the steps must happen in order (pick, travel, deliver, return), and a step that is still RUNNING should continue on the next tick instead of starting the whole sequence again.

### Blackboard (Task 2)

All shared state is on the `py_trees` blackboard. Every behaviour registers the keys through its own blackboard client; nothing uses a global variable.

| Key | Meaning | Written by |
|---|---|---|
| `battery` | battery level in % | `GoToDock` (charges), `MoveToDestination` and `ReturnToDock` (5% per tick) |
| `parcel_status` | `waiting`, `picked` or `delivered` | `PickParcel`, `DeliverParcel` |
| `obstacle` | whether something is blocking a route | scenario setup |
| `position` | where the robot is | all actions |
| `route_index`, `blocked_routes` | current route and which routes are blocked | `PathClear`, `ReturnToDock` |
| `destination`, `log` | target room and a short trace of events | setup, all actions |

`MoveToDestination` returns RUNNING for 3 ticks and SUCCESS on the 4th, and takes 5% battery on every tick.

### Decorators (Task 3)

1. **Inverter** around `BatteryOK`: the recharge branch must run when the battery is *not* ok. Flipping the existing condition avoids writing a second class that repeats the same check.
2. **Retry (3 attempts)** around the travel step: when `PathClear` finds an obstacle it switches to the next route and fails. Retry catches that failure and runs the travel again on the new route. There are three routes, so three attempts.
3. **Timeout (6 s)** around `Travel`: a trip should take about 2 seconds (4 ticks at 0.5 s). If the robot is stuck on a route for longer, the Timeout turns RUNNING into FAILURE so the robot gives up that attempt and the Retry moves it on, instead of waiting forever.

The reason for each decorator is also written as a comment in `create_tree()`.

## Running it (Task 4)

```bash
pip install -r requirements.txt
python lab7_behavior_tree.py                                  # all three scenarios
python lab7_behavior_tree.py --scenario obstacle --ticks 20 --period 0.5
python lab7_behavior_tree.py --dot                            # optional Graphviz image (needs Graphviz installed)
```

The script ticks the tree 20 times, 0.5 s apart, with `tree.tick()`, and after every tick prints the battery, position, parcel status and route, followed by `py_trees.display.unicode_tree(root, show_status=True)`. The full output of each run is in [`outputs/`](outputs). The tree diagram above is the ASCII printout from `py_trees.display.ascii_tree`.

## Scenario results (Task 5)

| Case | Start | What the tree did | End |
|---|---|---|---|
| a) Normal delivery | battery 90%, path clear | Picked the parcel, travelled 4 ticks on Route A, delivered at tick 4, back at the dock at tick 6, then idle | delivered, battery 60%, at dock |
| b) Low battery at start | battery 15% | `BatteryLow?` succeeded, so `Recharge` ran first: 2 ticks to the dock, charged to 100% by tick 6. Delivery started at tick 7 and the robot was back at the dock at tick 11 | delivered, battery 70%, at dock |
| c) Obstacle on the path | battery 90%, Route A blocked | `PathClear` failed on Route A and switched to Route B, `Retry` ran the travel again (1 failure from 3), delivery on Route B, back at the dock at tick 6 | delivered, battery 60%, at dock |

Captures of the terminal output: [scenario a](screenshots/01_scenario_a_normal_delivery.png), [scenario b](screenshots/02_scenario_b_low_battery.png), [scenario c](screenshots/03_scenario_c_obstacle.png).

### How the tree reacted and why a BT beats an FSM here

In the normal case the selector skipped `Recharge` because the battery was fine and ran the delivery sequence from start to end. With a low battery the same selector picked `Recharge` first, and the robot only started the delivery once it was charged, without any code telling it to "come back" to the job. With an obstacle, the failure stayed inside the travel step: `PathClear` failed, `Retry` tried Route B, and the rest of the sequence carried on as normal.

A finite state machine would need a state for every situation (moving, blocked, charging, returning) and a transition between almost every pair, for example "moving to charging", "blocked to charging" and "charging back to moving". Every new feature, such as a door check or a second parcel, adds more states and more transitions to keep consistent. In the behavior tree, priority comes from the order of the selector's children and recovery comes from decorators, so a new feature is just a new subtree or one more node in a sequence. Each node is small and can be tested and reused on its own, and the tree can be read top to bottom like the robot's plan.

## Files

```
Lab07-BehaviorTrees-Campus-Delivery/
├── lab7_behavior_tree.py     behaviours, tree, scenarios and tick loop
├── outputs/                  full printed output of each scenario run
├── screenshots/              tree diagram and the three scenario runs
├── requirements.txt
└── README.md
```
