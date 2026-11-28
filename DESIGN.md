# DocuReady Design System (DESIGN.md) — The Modern Archive
*Executable design contract for AI agents, frontend engineers, and human contributors.*

**Core Design Philosophy:** *Old-world character. Modern-day precision.*  
DocuReady is a digital archival studio and document-readiness workbench. Inspired by maintained government records, archival folders, antique brass instruments, and classical editorial typography, it pairs warm scholarly restraint with deterministic forensic traceability.

---

## 1. Visual Theme & Atmosphere

- **Core Aesthetic:** A prestigious records office redesigned by a contemporary product-design studio. Nostalgic yet crisp; rustic yet immaculate; scholarly yet approachable.
- **Material & Texture:** Subtle references to archival paper grain, fine 1px ruled borders, letterpress hierarchy, and antique brass selection accents. Source PDF and image canvases remain strictly untextured and unaltered for forensic accuracy.
- **Anti-Patterns:** Zero generic SaaS pill-bubbles, zero neon colors, zero electric-blue accents, zero purple gradients, zero sterile pure-white-everywhere surfaces, zero decorative glassmorphism.

---

## 2. Color Palette & Roles (The Archive Collection)

### Primary Tokens
| Token Name | Hex | Role |
|---|---|---|
| **Walnut Ink** | `#29251F` | Primary dark surfaces, primary editorial text (Light), deep backgrounds (Dark) |
| **Deep Olive** | `#454638` | Navigation emphasis, primary actions, active selections |
| **Antique Brass** | `#B08A55` | Selection highlights, focus rings, active stage borders, brass accents |
| **Aged Parchment** | `#E9DFC9` | Secondary surfaces, archival cards, inspector drawers (Light), primary text (Dark) |
| **Warm Ivory** | `#F5F0E5` | Primary Light-mode canvas ("Reading Room") |

### Supporting Tokens
| Token Name | Hex | Role |
|---|---|---|
| **Ox-blood** | `#704C43` | Warnings, discrepancies, destructive actions, review distinctions |
| **Sage** | `#78816A` | Verified/success indicators, subtle positive badges |
| **Forest** | `#394B3E` | Strong verification confirmation, completed stage badges |
| **Stone** | `#A69A84` | Hairline borders, metadata labels, muted secondary text |
| **Sand** | `#C9B99A` | Dividers, inset borders, subtle ruled lines |

### Theme Architecture
- **Reading Room (Light Theme — Default):** Warm Ivory (`#F5F0E5`) main canvas, Aged Parchment (`#E9DFC9`) secondary surfaces, Walnut Ink (`#29251F`) text, Deep Olive (`#454638`) navigation rail, Antique Brass (`#B08A55`) active accents.
- **After Hours Archive (Dark Theme):** Deep Walnut (`#1C1915` / `#29251F`) backgrounds, Muted Olive (`#32342A`) navigation, Aged Parchment (`#E9DFC9`) typography, Antique Brass (`#B08A55`) highlights, restrained Sage (`#78816A`) success states.
- **System Preference:** Respects `prefers-color-scheme` when set to System, persisted in `localStorage`.

---

## 3. Typography Rules

No remote font dependencies. Uses reliable local editorial and system stacks:
- **Editorial & Display Headings (`--font-serif`):** `"Newsreader", "Source Serif 4", Georgia, "Times New Roman", serif` — used for hero headlines, page titles, section headings, and document titles.
- **Interface & Body Copy (`--font-sans`):** `"Source Sans 3", "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif` — used for operational UI, controls, explanations, and guidance.
- **Technical Identifiers (`--font-mono`):** `"IBM Plex Mono", "JetBrains Mono", Consolas, monospace` — restricted strictly to rule IDs, coordinates, file sizes, hashes, and timestamps.
- **Numerals:** `font-variant-numeric: tabular-nums` for scores, page counters, and stage numbers.

---

## 4. Component Stylings (Rectangular Archival Geometry)

- **Corner Radii:** Restrained `4px` to `6px` (`--radius-sm: 4px`, `--radius-md: 6px`). **No pill-shaped buttons or bubble-shaped filter chips.**
- **Buttons:** Rectangular with crisp `1px` borders, clear hover, `:focus-visible` brass ring (`2px solid #B08A55`), `:active` press state, and `:disabled` opacity.
  - Primary: Deep Olive (`#454638`) with Warm Ivory text.
  - Accent / Brass: Antique Brass (`#B08A55`) border/highlight for key actions.
  - Secondary / Tertiary: Aged Parchment (`#E9DFC9`) or transparent with `1px` Stone border.
  - Destructive: Ox-blood (`#704C43`).
- **Dividers:** Fine `1px` Sand (`#C9B99A`) or Stone (`#A69A84`) ruled lines.

---

## 5. Layout Principles (The Digital Records Room)

- **Top Navigation:** Brand mark, current workspace/packet, scheme context, global search, workflow status summary, theme control, Settings dropdown, About access.
- **Collapsible Left Navigation Sidebar:**
  - Sections: Overview, Document Library, Current Application, Verification, Evidence Review, Cross-Document Comparison, Issues to Resolve, Reports, Settings.
  - Expand/collapse toggle persisted in `localStorage`; compact icon-only mode (`56px`) with accessible tooltips; central workspace expands to reclaim freed horizontal space.
- **Spacious Adaptive Main Workspace:** Adapts to active section (Library grid, Intake & Preflight checklist, Cross-Document Comparison table, or 3-pane Evidence Review).
- **Collapsible Right Inspector Panel:** Document metadata, extracted fields, findings, source references, verification status, reviewer guidance. Collapsible so PDF/image viewer receives maximum space when desired.

---

## 6. Depth & Elevation

- **Flat Archival Hierarchy:** Depth comes from surface contrast (Warm Ivory vs Aged Parchment vs Walnut Ink) and crisp `1px` borders rather than heavy drop-shadows.
- **Dropdowns & Modals:** Restrained `0 8px 24px rgba(41, 37, 31, 0.14)` shadow with `1px` Stone/Brass border.
- **Evidence Bounding Boxes:** Crisp `2px` border (Forest/Sage for Pass, Antique Brass for Review, Ox-blood for Fail/Warn) over unaltered source document pixels.

---

## 7. Do's and Don'ts

- **DO** preserve missing page numbers as `null` / `"Page unavailable"` — never fabricate page 1.
- **DO** use honest privacy wording: `"Local Processing · Ephemeral Workspace"`.
- **DO** respect `prefers-reduced-motion` and explicit user motion preferences in Settings.
- **DON'T** invent cross-document comparison results or silently resolve discrepancies.
- **DON'T** use pill-shaped buttons, neon colors, or decorative textures over source PDFs/images.

---

## 8. Responsive Behavior

- Tested at `1400×900` and `1280×800` desktop viewports.
- Natural scrolling per pane without awkward nested scrollbars; scrollable filter bars (`overflow-x: auto`) prevent wrapping overflow.

---

## 9. Agent Prompt Guide

- Read `DESIGN.md` and `.agents/skills/ponytail/SKILL.md` before modifying UI code.
- Maintain S1.0 freeze: do not alter backend `EvidenceRecord`, `Provenance`, `BoundingBox`, `RATION_CARD`, or evaluation semantics.
