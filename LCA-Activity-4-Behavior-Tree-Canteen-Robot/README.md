# LCA Activity 4: Design a Safe Robot Brain

**Canteen Order Robot: a behaviour tree with guardrails and a control barrier**

| | |
|---|---|
| Student | Shubhashish Garimella |
| Registration number | 24215225 |
| Class | B.Sc. Data Science and Artificial Intelligence, VI Semester |
| Course | BDA403-6N Agentic AI, Unit 4 |
| Scenario | A. Canteen Order Robot |
| PDF report | [`report/24215225_Shubhashish_Garimella_LCA4.pdf`](report/24215225_Shubhashish_Garimella_LCA4.pdf) |

---

## 1. Scenario (Step 1)

The robot stands at the canteen counter, takes a student's order, checks the item is in stock, checks it is safe for the student's declared allergies, takes payment, carries the tray to the student's table and serves it. The risky actions are handing over food (wrong item, unpaid order, or an allergen the student cannot eat) and moving through a crowded canteen with a hot tray.

## 2. Back-chaining from the goal (Step 2)

Goal as a condition: **"Student has their food and the order is paid."** Working backwards:

| Level | What must be true | Action that makes it true |
|---|---|---|
| Goal | Student has their food and the order is paid | Serve food and close order |
| 1 | Robot is at the table with the correct tray, food is allergen-safe, payment confirmed | Carry tray to table |
| 2 | Tray holds the item; allergen check passed; payment confirmed | Take payment (only if not already paid) |
| 3 | Item is on the tray: in stock, or the student accepted an alternative | Pick item / Offer alternative |
| 4 | An order has been received and the battery is at least 20% | Go to charging dock (if low) |

## 3. Behaviour tree (Step 3)

![Behaviour tree](behavior_tree.png)

19 nodes: 3 Selectors, 3 Sequences, 5 Conditions and 8 Actions. The root Selector tries **Recharge first**, then **Serve order**, then **Idle**, so a low battery always wins over a new order. Inside Serve order, the **Get item** Selector picks the item or offers an alternative, and the **Payment** Selector skips payment if the student already paid by UPI or card. The allergen check comes before payment, so a student is never charged for food they cannot eat.

## 4. Execution traces (Step 4)

| Situation | Path through the tree | Result |
|---|---|---|
| Normal: veg sandwich, paid by UPI, battery 70% | Recharge fails (battery fine) → Serve order: in stock, picked, allergen-safe, already paid, carried, served | SUCCESS |
| Low battery: 15% when an order arrives | Battery < 20%? succeeds → pause orders → go to dock | RUNNING (order waits) |
| Out of stock: masala dosa finished, idli declined | Get item fails, so Serve order fails before Payment → Idle | No charge, robot idles |

The full node-by-node tables are in the PDF.

## 5. Safety (Step 5)

| Check | Type | Where on the tree |
|---|---|---|
| G1. Never hand over food before payment is confirmed ("pending" counts as not paid) | Guardrail | Payment Selector, before Carry tray and Serve food |
| G2. Never serve an item with an allergen the student declared | Guardrail | Allergen-safe condition, on whatever item is on the tray, before payment |
| h(x) = d_person − 0.5 m ≥ 0 | Control barrier | Checked before every movement step in Carry tray and Go to dock |

If the next move would make h < 0, the robot stops, says "Excuse me, carrying hot food" and returns RUNNING; after 10 seconds it re-plans around the person. Speed drops as h approaches 0.

## 6. Connecting to an assistant (Step 6)

| Tool | Inputs | Returns |
|---|---|---|
| `take_payment` | `order_id: str, amount_inr: float, method: "upi" \| "card"` | `"paid"` / `"declined"` / `"timeout"` |
| `carry_tray_to_table` | `order_id: str, table_no: int, max_speed_mps: float = 0.5` | `"arrived"` / `"blocked_by_person"` / `"error"` |

Example: "one cold coffee to table 6, I'll pay by UPI" → the assistant calls `take_payment("ORD-1042", 60.0, "upi")`, and only on `"paid"` calls `carry_tray_to_table("ORD-1042", 6)`. G1 is enforced by the order of the calls, and the CBF runs inside `carry_tray_to_table`.

## 7. Files

```
LCA-Activity-4-Behavior-Tree-Canteen-Robot/
├── report/24215225_Shubhashish_Garimella_LCA4.pdf   submitted report (Steps 1 to 6)
├── behavior_tree.png                                 behaviour tree diagram
└── README.md
```

Step 7 (posting a photo of the tree in the Classroom stream) is done in Classroom.
