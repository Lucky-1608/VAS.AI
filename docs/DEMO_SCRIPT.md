# Four-minute judging walkthrough

Use a fresh guest workspace, a running worker, and a brief the audience can recognize. For a live AI demonstration, configure the backend model and check the provider and model shown on the generated plan. If using the offline fixture, identify it aloud.

| Time | What to do | What the audience can check |
|---|---|---|
| 0:00–0:30 | Open Try Demo. Explain that the operations team needs someone to review changes to its task list. | The judge can enter an isolated workspace without a shared password. |
| 0:30–1:15 | Enter “Prepare a drainage inspection checklist for the west site.” Choose Plan. Show the provider, model and risk labels. Add an Approval step if needed. | The proposed plan is visible before work starts. |
| 1:15–2:00 | Change the task to “Inspect the west culvert before Friday.” Save the new version, execute it, and open the pending action. | The task title in the approval preview matches the edit. The task is absent from Personal before approval. |
| 2:00–2:40 | Choose Approve & execute. Wait for the linked run to finish. Open View saved tasks and reload. | One task with the exact title persists. The timeline and receipts show the recorded action. |
| 2:40–3:25 | Create a second proposal with a different title. Reject it and open Personal again. | The run is blocked and the second title is absent. |
| 3:25–4:00 | Start a third run and press Stop while it is active. Open the run timeline. | The run is canceled. Pending work stays unexecuted. Previously completed work remains visible. |

Point to the policy and trust documentation when discussing retrieved instructions, the tool allowlist, and human approval. Use the actual production URL and provider name in the recording.
