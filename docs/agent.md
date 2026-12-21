# The incident investigation agent

A person or an automation rule starts it on an incident. From there it works alone until it needs a decision it may not make. Then it stops and waits for a supervisor. So it is a **supervised agent**: nobody clicks through the steps, but it cannot change a maintenance record by itself.

## What happens in a run

| Step | Tool | Who chooses it |
| --- | --- | --- |
| 1. Read the inspection of the incident | `get_inspection_result` | Fixed rule |
| 2. Read the machine's earlier records | `get_machine_history` | Fixed rule |
| 3. Search the manuals, 2 to 4 times | `search_maintenance_manual`, `retrieve_safety_procedure` | The model chooses the tool, the words, and when to stop. Each kind is required at least once. |
| 4. Write the report | `generate_incident_report` | The model writes it, our code checks it |
| 5. Propose a ticket, or hand over to a person | `request_supervisor_approval` | The model, if the report has a supported recommendation. It also chooses which recommendations to include. The priority comes from fixed rules: see [workflow.md](workflow.md). |
| 6. Tell the team | `send_notification` | Fixed rule |
| 7. Create the ticket | `create_maintenance_ticket` | A person, by approving |

Steps 1, 2 and 6 always happen, so a language model is not asked about them. That also saves part of Groq's free limit.

## How it is kept under control

- **Allowed tools.** At each moment our code offers only the tools that make sense. Any other choice is recorded as blocked, and the rest of the run follows a fixed plan.
- **Checked inputs and outputs.** Every tool has a typed input and output (`agent_tools.py`). A wrong value is refused, not guessed.
- **Approval is enforced by the database.** `maintenance_tickets.approval_id` is required, and the ticket is created in the same transaction as the decision. The tool itself always refuses the agent.
- **An end is certain.** At most 4 searches, 1 report and 1 proposal. After one blocked search the model no longer chooses.
- **Failures.** A tool that fails because of an outage is tried a second time. If it still fails, the report says so. When Groq's limit per minute is reached, the agent waits. If the report cannot be written, the run ends as failed and can be started again.
- **Restarts.** A run that waits for approval lives in the database, so it survives a restart. A run that was working is marked as failed.

## No unsupported conclusions

- A statement is removed unless it names a source it was given and every number in it occurs in that source.
- Recommendations and safety steps must come from a **manual**. One that only cites a record is removed.
- Without a supported recommendation no ticket can be proposed, and a person is asked to look.
- Safety steps in the report are always copied into the ticket. The model cannot leave them out.
- What was not found is listed by our code, not by the model: no linked inspection, no manual passage, no safety procedure, or a tool that failed.

## What is recorded

`agent_steps` holds every call with its input, output, status, time and who chose it. Each call also has an entry in the audit log, which cannot be changed. The approval, the person, the reason and the ticket are recorded too.

## Why not LangGraph

The run is one line with one loop and one pause. The pause can last days, so its state has to be in our database anyway. A controller of about 250 lines does this without adding a library to a server with 2.7 GB of memory.

## Limits

- **Quality is not measured yet.** The tests check the rules above with a stand-in for the language model, including one that misbehaves. How good the real model's choices and reports are needs test cases and a Groq key.
- A statement without numbers can still misread its source. That is why the approval screen shows the sources.
- The model's reason for a choice is shown as its own words. It is not checked.
- The agent cannot know the cause of a defect. The vision model only says that a picture looks unusual.
- The same engineer can start a run and approve its ticket. A larger factory would want two people.
- Notifications are shown in the app only.
- One investigation runs at a time.
