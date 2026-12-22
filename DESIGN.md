# AI Recruit Pro interface

The public site uses a panoramic blue mountain landscape, a warm horizon and an interactive example of the product. Authentication crops the same landscape to a portrait. Workspaces put the application data first, using the blue of the landscape for actions and selection.

Use local Inter, ink #15223c, cobalt #3055d9, canvas #f5f7fc and thin cool borders. Reserve green for positive outcomes and amber for pending work. Use stage names alongside color. Use Lucide line icons and visible text for navigation. Keep motion brief and respect reduced motion. The compact menu replaces the desktop rail below 850px.

## Browser checks

Use the Python environment with project dependencies and a local Playwright installation with Chromium. From the project root run these commands with a new output directory.

```sh
npm run build
PYTHONPATH=. python tests/ui_fixtures.py /tmp/recruit-ui-check
node tests/ui_browser.cjs /tmp/recruit-ui-check
```

The Flask fixture uses an in-memory database. It renders the public site, every workspace role, candidate pages and error states. Account recovery and security templates use fixture data. Chromium serves the exported HTML and local assets through intercepted requests, checks for overflow, script errors and unresolved icons, and exercises the product tour, password visibility, mobile menu, pipeline dialog and file selection. It saves a full screenshot at each width. Use the Python test suite for server actions.
