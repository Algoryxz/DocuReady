# Instructions for AI Coding Agents in DocuReady

## Design Intelligence Contract
Before modifying any user-facing UI or layout components in `apps/desktop/src/renderer`, you MUST read and adhere to `DESIGN.md` in the project root.
- Follow the 9-section design specification: Visual Theme, Color Palette & Roles, Typography, Component Stylings, Layout Principles, Depth & Elevation, Do's and Don'ts, Responsive Behavior, and Agent Prompt Guide.
- Zero AI slop: no purple/pink gradients, no emoji icons, no fake confidence bars, no simulated audit states.

## Code Efficiency & Ponytail
DocuReady adheres to the Ponytail code efficiency principles defined in `.agents/skills/ponytail/SKILL.md`.
- **The Ladder:**
  1. Does this need to exist at all? (YAGNI)
  2. Already in this codebase? Reuse existing utilities, types, and components.
  3. Stdlib does it? Use built-in JS/Node APIs.
  4. Native platform feature covers it? Native browser tags, CSS over JS.
  5. Minimum code that works.
- Fix root causes, not symptoms.
- Shortest working diff wins.
