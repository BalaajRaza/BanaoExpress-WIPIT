---
name: WIPit app
description: The signed-in workspace at app.wipit.dev, set as a Swiss grid where every artifact traces back to the sentence that caused it.
colors:
  ink: "#111114"
  paper: "#FAFAF8"
  rule: "#E4E4E0"
  rule-light: "#EDEDEA"
  input-border: "#DADAD5"
  text-secondary: "#6A6A76"
  text-body: "#2E2E36"
  rail-text: "#B9B9C2"
  rail-muted: "#8A8A94"
  violet: "#6D4AFF"
  violet-bright: "#8C70FF"
  violet-deep: "#5B37EE"
  violet-tint: "#EEE8FF"
  violet-mark: "#E5DDFF"
  stage-phase: "#FF5A1F"
  stage-phase-text: "#C2410C"
  stage-feature: "#1F5EFF"
  stage-task: "#00A36C"
  stage-task-text: "#007A51"
  alert: "#E0341C"
typography:
  display:
    fontFamily: "Schibsted Grotesk Variable, Schibsted Grotesk, system-ui, sans-serif"
    fontSize: "64px"
    fontWeight: 900
    lineHeight: 0.9
    letterSpacing: "-0.035em"
  figure:
    fontFamily: "Schibsted Grotesk Variable, Schibsted Grotesk, system-ui, sans-serif"
    fontSize: "28px"
    fontWeight: 900
    lineHeight: 1.15
    letterSpacing: "-0.02em"
  title:
    fontFamily: "Schibsted Grotesk Variable, Schibsted Grotesk, system-ui, sans-serif"
    fontSize: "22px"
    fontWeight: 800
    lineHeight: 1.2
    letterSpacing: "-0.02em"
  column-head:
    fontFamily: "Schibsted Grotesk Variable, Schibsted Grotesk, system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 800
    lineHeight: 1.3
  body:
    fontFamily: "Schibsted Grotesk Variable, Schibsted Grotesk, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.45
  item:
    fontFamily: "Schibsted Grotesk Variable, Schibsted Grotesk, system-ui, sans-serif"
    fontSize: "13.5px"
    fontWeight: 600
    lineHeight: 1.35
  code:
    fontFamily: "JetBrains Mono Variable, JetBrains Mono, ui-monospace, monospace"
    fontSize: "10.5px"
    fontWeight: 500
    fontFeature: "\"tnum\" 1"
rounded:
  sm: "4px"
  md: "6px"
  lg: "8px"
  xl: "10px"
  2xl: "12px"
  full: "9999px"
spacing:
  page-x: "28px"
  page-x-mobile: "16px"
  column-gutter: "14px"
  item-y: "10px"
  head-top: "24px"
components:
  button-primary:
    backgroundColor: "{colors.violet}"
    textColor: "{colors.paper}"
    rounded: "{rounded.lg}"
    padding: "0 14px"
    height: "36px"
  button-primary-hover:
    backgroundColor: "{colors.violet-deep}"
  button-outline:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.lg}"
    padding: "0 14px"
    height: "36px"
  button-outline-hover:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.paper}"
  rail:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.rail-text}"
    width: "212px"
  rail-item-active:
    backgroundColor: "{colors.violet}"
    textColor: "{colors.paper}"
  task-card:
    backgroundColor: "#FFFFFF"
    textColor: "{colors.ink}"
    rounded: "{rounded.xl}"
    padding: "14px"
  search-field:
    backgroundColor: "#FFFFFF"
    textColor: "{colors.text-secondary}"
    rounded: "{rounded.lg}"
    height: "34px"
---

# Design System: WIPit app

## Overview
**Creative North Star: "The Swiss Plan Sheet"**

The app is set like a page of International Typographic Style: a black rail on the left, warm paper for the work, one neo-grotesk set big and flush left, and hairline rules instead of boxes. Every page opens with its name at display size, one plain line on what it is for, and (when one matters) a single figure on the right in its own colour: "+14 working days" in alert red, "0%" in ink.

The signature is the trace. Artifacts keep the colour of the stage that produced them (document ink, requirements violet, phases orange, features blue, tasks green) as a thin band above their column, and selecting any one draws violet lines to where it came from and what it became. Violet is otherwise reserved for live state: the selected row, the running AI, focus, In review.

The old look this replaced, a white SaaS shell of grey rounded cards with one purple button, is the anti-reference. So is decoration: gradients stay faint and directional, glass appears only on surfaces that float over the work, and nothing moves unless a person or a commit caused it.

**Key Characteristics:**
- Display names at 64px weight 900, flush left, beside a 14px line of meta.
- Columns separated by hairline rules, each under a 6px stage band.
- Stable mono codes on every artifact (R-1, F-4, PRES-12) in the same small style everywhere.
- A black rail whose rows carry each section's size in mono on the right.
- Menus and popovers grow out of their trigger and fold back into it.

## Colors
A restrained paper-and-ink field with one owning accent (violet) and four stage hues that only ever appear as bands, bars, dots and codes.

### Primary
- **Plan Violet** (#6D4AFF): primary buttons, the active rail row, selected and traced items, focus rings, text selection, the In review band. Contrast 5.1:1 on white.
- **Bright Violet** (#8C70FF): the wordmark's full stop and the top of the primary button's light.
- **Violet Tint** (#EEE8FF) and **Highlighter** (#E5DDFF): selected-item fills and quoted text marks; a hot quote inverts to Plan Violet with white text.

### Secondary (stage hues)
- **Phase Orange** (#FF5A1F): phase bands and capacity bars only; its text form is #C2410C.
- **Feature Blue** (#1F5EFF): the features band.
- **Task Green** (#00A36C): tasks band, Done band, progress fills; its text form is #007A51.
- **Alert Red** (#E0341C): schedule overruns and late dates, at display weight.

### Neutral
- **Ink** (#111114): the rail, display type, the To do band, outline buttons.
- **Paper** (#FAFAF8): the work ground, with a faint violet light from the top right.
- **Rule** (#E4E4E0) and **Light Rule** (#EDEDEA): column dividers and item separators.
- **Secondary Text** (#6A6A76), **Body Text** (#2E2E36), **Rail Text** (#B9B9C2), **Rail Muted** (#8A8A94).

### Named Rules
**The Stage Colour Rule.** A stage hue marks where an artifact sits in the PRD-to-plan chain and nothing else; it is never a fill behind text or a button colour.

**The One Live Colour Rule.** Violet means "this is live or chosen". If it is violet, a person selected it, the AI is working on it, or it is waiting on a person.

## Typography
**Display / Body Font:** Schibsted Grotesk (self-hosted variable, 400–900), a sturdy neo-grotesk that holds at 64px black and reads plainly at 13px.
**Label-Mono Font:** JetBrains Mono (self-hosted variable), used only for codes, counts, dates and branch names.

### Hierarchy
- **Display** (900, 64px desktop / 44–48px mobile, line-height 0.9, -0.035em): one per page, the page's name.
- **Figure** (900, 28px, -0.02em): the one number that matters, right-aligned in the page head.
- **Title** (800, 22px, -0.02em): project names in the hub index.
- **Column head** (800, 13px) with a mono count beside it.
- **Item** (600, 13.5–14px, line-height 1.35): requirements, features, tasks, card titles.
- **Body** (400, 13–14px, line-height 1.45–1.6; measure under 480px in page heads).
- **Code** (mono 500, 10.5–12px, tabular): keys, page refs, estimates, counts.

### Named Rules
**The Same Code Rule.** An artifact's code looks identical wherever it appears: map, board card, drawer, search.

## Layout
A full-height black rail (212px; slides in over the page below 1024px) beside a main column whose 56px top bar stays glassy as work scrolls beneath it. Page padding is 28px (16px on phones). Page heads align their display name, meta and figure on a shared bottom edge. The Plan map is a fixed-height grid of independently scrolling columns (min 1000px wide, horizontal scroll on small screens) separated by 1px rules, 14px gutters each side; the board uses the same column grammar with a 6px band per status. Page content is centred in the main column and caps at 1600px, so wide screens have equal margins on both sides instead of an empty right half; the project hub caps at 1280px. Two screens keep their original look on purpose: sign-in (the animated violet contour field, under `html.site-classic`) and the project hub (greeting card, filter pills, project cards, recent commits).

## Elevation & Depth
Mostly flat: structure comes from rules and bands, not shadows. Elevation is declared only for things that float.

**Shadow Vocabulary:**
- `card-hover` (`0 8px 20px -10px rgb(17 17 20 / .18)`): a task card lifting 2px under the pointer.
- `pop` (`0 22px 48px -18px rgb(17 17 20 / .32), 0 2px 6px -2px rgb(17 17 20 / .08)`): menus, popovers, the command palette.
- `elevated` (`0 18px 40px -16px rgb(17 17 20 / .28)`): the task drawer, dialogs, the mobile rail.
- `purple-sm` / `purple-md`: the primary button's own glow, deepening on hover.

### Named Rules
**The Glass Only Floats Rule.** Backdrop blur (white at 90%, 22px blur) is for surfaces above the work: the top bar, menus, popovers, the palette. Never on a card in the page.

## Shapes
Small, consistent radii: 8px for buttons, inputs and search; 10px for task cards; 12px for dialogs and the drawer edge; full rounds for avatars and status dots. Bands and capacity bars are 2px-rounded strips. Item highlights on the map are 6px fills that bleed 10px past the column text.

## Components
**Rail rows.** Label left (15px semibold), mono count right. The active row is a violet strip that slides between rows (300ms ease-out); pending reviews add a pulsing amber dot to the count.

**Buttons.** Primary: violet with a faint top light, 36px tall, 13.5px bold, glow on hover, 1px press. Outline: 1.5px ink border that fills ink on hover. Quiet: text-only with a tinted hover.

**Page head.** Display name, a meta line, an optional right-hand figure. Shared by Plan, Board, Reviews, Progress, Code, Activity, Team, Repositories and My tasks.

**Plan map (signature).** Columns Document, (Requirements), Features, Tasks, Phases. Items show a mono code line, a title, and one line of facts; selecting one tints it, tints everything linked, dims the rest to 45%, scrolls linked items into view and draws violet trace curves with dot ends (520ms draw). Phase rows show a capacity bar: orange work against an ink tick for the time available, with "Over by N days" in alert red.

**Task card.** White, 1px rule border, 10px radius: key and due date, 14px title, waits-on and unblocks lines, a commit suggestion block (claim, Why? link, score, then the commit sha and message), and a footer with owner and priority dot. A card that moved column since it was last seen flips into place (perspective rotateX, 420ms).

**Menus and popovers.** Glass, 12px radius, `pop` shadow; scale from 0.92 with a 2px blur out of their trigger's corner and fold back on close (180–220ms).

**Task drawer.** Slides from the right edge over a blurred scrim and back out on close; a 6px band in the task's status colour runs along its top and the status label flips when it changes.

**Inputs.** White, 1px #DADAD5 border, 8px radius, violet border and 2px violet-200 ring on focus.

## Do's and Don'ts
### Do:
- **Do** open every workspace page with the display name (64px/900) and one line of meta.
- **Do** put stage hues on bands, bars, dots and codes only.
- **Do** show an artifact's mono code wherever the artifact appears.
- **Do** animate only in answer to an action or a commit: traces draw, cards flip, menus grow from their trigger, the drawer slides; all of it collapses under reduced motion.
- **Do** use skeleton rows, not spinners, while a page loads.

### Don't:
- **Don't** box content into grey rounded cards; separate with rules and bands.
- **Don't** use violet for anything that isn't live, selected or waiting on a person.
- **Don't** put glass or blur on in-page surfaces.
- **Don't** add eyebrow labels above headings or gradient text.
- **Don't** use mono for prose; it is for codes, counts, dates and branches.
