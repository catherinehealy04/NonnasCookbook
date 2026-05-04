# User Stories Generation Plan — NonnasCookbook

Please answer each question by filling in the letter choice after the `[Answer]:` tag.  
If none of the options match, choose **X** and describe your preference.

---

## SECTION 1: Personas

## Question 1
How should I develop the user personas for this project?

A) Role-only — just "Admin" and "Viewer" with brief descriptions (lightweight, faster)
B) Named personas with backstories — e.g. "Catherine, the Admin" and "Aoife, the Viewer" with motivations and frustrations (richer, more useful for design empathy)
C) Named personas plus a "non-technical older relative" persona to represent less tech-savvy Viewers separately
X) Other (please describe after [Answer]: tag below)

[Answer]: B

---

## Question 2
Are there any Viewer sub-types you want distinguished in the stories? For example, a younger tech-savvy family member who browses on mobile vs an older relative who needs a very simple interface.

A) No — treat all Viewers as a single persona
B) Yes — split into "comfortable with technology" and "needs a simple interface"
C) Yes — I have specific Viewer types in mind (describe after [Answer]: tag)
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 2: Story Breakdown Approach

## Question 3
How should user stories be organised?

A) Feature-based — stories grouped by feature area (Ingestion, Search, Review, Favourites, Meal Planning, User Management)
B) Persona-based — stories grouped by who does the action (Admin stories, Viewer stories)
C) Epic-based — high-level epics with child stories beneath them (e.g. Epic: "Digitise Recipe Collection" → child stories)
D) Journey-based — stories follow the user's experience from start to finish in sequence
X) Other (please describe after [Answer]: tag below)

[Answer]: I do not care

---

## Question 4
What level of story granularity do you prefer?

A) Fine-grained — each small user action is its own story (more stories, more detail)
B) Medium — group related actions into one story where they form a single meaningful unit (e.g. "upload and process a scan" as one story)
C) Coarse — one story per major feature (fewer stories, less detail)
X) Other (please describe after [Answer]: tag below)

[Answer]: b, Medium

---

## SECTION 3: Acceptance Criteria Format

## Question 5
What format should acceptance criteria use?

A) Plain English bullet points — simple "The system must..." statements
B) Gherkin format — Given / When / Then scenarios (more formal, maps directly to automated tests)
C) Mix — Gherkin for complex AI/workflow features, plain English for simpler ones
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 4: Special Features — Nonna's Collection & Heritage

## Question 6
The "Nonna's Collection" flag is a meaningful heritage feature. Should user stories specifically capture the emotional/heritage context (e.g. browsing only Nonna's original recipes as a distinct experience)?

A) Yes — include dedicated stories around browsing/filtering Nonna's original collection as a special experience
B) No — the flag is just a data field; standard filter/browse stories cover it
C) Yes, but keep it minimal — one story for filtering by Nonna's collection is enough
X) Other (please describe after [Answer]: tag below)

[Answer]: C

---

## SECTION 5: Meal Planning Agent

## Question 7
For the AI meal planning agent, how detailed should the user stories be around the types of meal plans?

A) High-level — one or two stories covering "generate a meal plan with constraints" generally
B) Detailed — separate stories for each plan type (dinner party, vegetarian week, quick meals, etc.)
C) Scenario-based — stories written as specific realistic scenarios the user would actually do (e.g. "Plan a 3-course Italian dinner party for 6")
X) Other (please describe after [Answer]: tag below)

[Answer]:  C

---

## SECTION 6: Story Execution Plan

Once questions are answered, generation will follow these steps:

- [x] Step 1: Create personas.md — define all personas with role, goals, frustrations, and technical comfort level
- [x] Step 2: Create stories.md — write user stories in "As a [persona], I want [goal], so that [benefit]" format
- [x] Step 3: Add acceptance criteria to each story using the approved format
- [x] Step 4: Organise stories using the approved breakdown approach (feature-based, chosen as user had no preference)
- [x] Step 5: Map each persona to their relevant stories
- [x] Step 6: Verify all FR groups from requirements.md are covered by at least one story — all 10 FR groups covered
- [x] Step 7: Verify all stories meet INVEST criteria — all 13 stories verified
