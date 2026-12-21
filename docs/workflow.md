# The maintenance workflow

From a flagged picture to finished work. Every step is saved in the database, together with its audit entry.

## The eight statuses

| Status | How an incident gets there |
| --- | --- |
| New | A person confirms a flagged inspection, a video meets the conditions set for it, or a person reports a problem |
| Under investigation | The agent starts, or an engineer takes it on |
| Awaiting approval | The agent or an engineer proposes a ticket |
| Approved | A supervisor approves. The ticket is created at this moment, not earlier |
| Assigned | A technician is chosen, normally straight after the approval |
| In progress | An engineer starts the work |
| Resolved | An engineer closes it and writes what was done |
| Rejected | A supervisor rejects the proposal, or an engineer rejects the incident, with a reason. It can be reopened |

A run that fails or is cancelled puts its incident back to New. If the agent hands over to a person, the incident stays Under investigation.

One database function changes the status and refuses every step that is not in this workflow. So no page, and no mistake in our code above it, can skip the approval.

## What counts as a verified detection

The model only says that a picture looks unusual, and it makes mistakes. So a photo becomes an incident when **a person confirms it** in Anomaly Analysis. The rest is automatic: the incident, its priority, the notification, and the agent if a rule is on. **False alarm** is saved too, and such inspections no longer count towards a priority.

A video creates its incident by itself, but only if the person who started it asked for that and enough frames in a row were flagged.

## Priority

The rules are in the table `priority_rules`. All matching rules are found and the highest priority wins.

| Rule | Score of at least | Flagged inspections of the machine in 24 hours | Priority |
| --- | --- | --- | --- |
| Flagged | any | 1 | Medium |
| Very unusual | 0.80 | 1 | High |
| Repeated | any | 3 | High |
| Very unusual and repeated | 0.90 | 3 | Critical |

A ticket never gets less than the severity of its incident. The approval screen shows which rule was used. The language model no longer has a say in the priority.

These limits are our own choice for the demonstration. They were not derived from factory data, and a high anomaly score does not measure how dangerous a defect is.

## Technicians

The directory is **simulated**: the names are made up and nobody is contacted. An admin can add technicians, change their products and their most open jobs, and turn them off.

After an approval, the database picks an active technician who has room and the right product. A specialist comes before someone who takes any product, then the one with the fewest open jobs. If nobody fits, the work stays Approved and supervisors are told. An engineer can also choose someone by hand.

## Automation rules

A rule in the Automation Center starts the agent when a new incident comes from an inspection with a high enough score. Its history shows what was started, or why it was skipped, for example because the agent was busy. If several rules match, the agent starts once.

## Notifications

Saved for a new incident, a waiting approval, a rejection, assigned work, no free technician, and a resolved incident. Each names who it is for. They are shown in the app only. **No email or message leaves the system**, because no such service is set up.

## Limits

- Supervisor means the engineer or admin role. The same person can propose and approve. A larger factory would want two people.
- Technicians have no login, so an engineer records the start and the end of their work.
- Several confirmed pictures of the same fault give several incidents.
- The ticket has no status of its own. It shows the status of its incident, so the two cannot disagree.
