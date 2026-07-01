# Cursor Cloud Agents Demo

A simple showcase page built entirely by a Cursor Cloud Agent to demonstrate autonomous web development.

## What's included

- `index.html` — A self-contained landing page with animations, feature cards, a live terminal demo, and a build timeline
- `record_demo.py` — Playwright script that records a walkthrough video of the page

## View the page locally

Open `index.html` in any browser, or serve it:

```bash
python3 -m http.server 8080 --directory demo/cloud-agents-showcase
```

Then visit http://localhost:8080

## Record the demo video

```bash
pip install playwright
playwright install chromium
python3 demo/cloud-agents-showcase/record_demo.py
```

The video is saved to `/opt/cursor/artifacts/cloud-agents-demo.webm`.
