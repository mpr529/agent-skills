## Purpose

Fixes FEF-1502: the home page boards widget showed a blank white card when a workspace had no dashboards, and spun forever when the dashboards request failed. The widget now shows clear empty and error states so users know what happened and what to do next.

- With no dashboards, the widget shows "No dashboards yet" with a **New dashboard** button that opens the new dashboard page.
- If dashboards fail to load, the widget shows "Couldn't load dashboards" with a **Try again** button that retries the request.
- The widget heading now reads **Dashboards** instead of **Boards**, matching the product rename.

## QA Steps

1. Sign in and open a workspace that has at least one dashboard. Go to the workspace home page.
2. Confirm the widget heading reads **Dashboards** (not **Boards**) and the dashboard list loads as before.
3. Open a workspace that has no dashboards and go to its home page.
4. Confirm the **Dashboards** widget shows "No dashboards yet" and a **New dashboard** button, not a blank card or a spinner.
5. Click **New dashboard** and confirm you land on the new dashboard page (`/dashboards/new`).
6. Go back to the home page. In the browser dev tools, block the dashboards request (request blocking, or set the network to offline after the page shell loads), then reload the home page.
7. Confirm the **Dashboards** widget shows "Couldn't load dashboards" and a **Try again** button, and does not spin indefinitely.
8. Unblock the request (or go back online) and click **Try again**.
9. Confirm the widget reloads and shows the dashboard list (or the empty state, for a workspace with no dashboards).
