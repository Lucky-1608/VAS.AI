# Judge walkthrough checks

- Open the public frontend in a fresh browser and enter with **Try Demo**. Check that **Plan** shows the configured model and that the worker advances a new run.
- Edit the proposed task title, save the plan version, and inspect the same title in the approval preview.
- Approve, open **View saved tasks**, and refresh. The task should appear once.
- Reject a second proposal with a distinct title. Its run should be blocked and its task absent.
- Start a third plan and press **Stop** while it is running. Pending tasks should remain unsaved.
- Record the walkthrough from the public URL and check that the repository, application and video open in a signed-out browser.

## Reproduce the local browser regression

Start the API and worker against the same local database, select `VAS_PRIMARY_PROVIDER=fake`, enable the isolated guest demo, and start the web app. The frontend origin must be included in `VAS_CORS_ORIGINS`. Each scenario creates its own temporary guest workspace.

```bash
python -m pip install playwright
python -m playwright install chromium
python tests/browser/approval_demo.py --base-url http://127.0.0.1:5173
```

The check uses the UI for sign-in, editing, execution, approval, rejection and Stop. It also reads the authenticated task list to verify the persisted result, reloads the page, and checks that a human can correct the task status.
