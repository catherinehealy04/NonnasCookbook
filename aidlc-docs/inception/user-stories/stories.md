# User Stories — NonnasCookbook

**Format**: As a [persona], I want [goal], so that [benefit]  
**Acceptance Criteria Format**: Plain English bullet points  
**Organisation**: Feature-based  
**Granularity**: Medium  
**INVEST**: All stories are Independent, Negotiable, Valuable, Estimable, Small, Testable

---

## EPIC 1: Recipe Ingestion & AI Extraction
*FR-01, FR-02*

---

### US-01: Upload and Auto-Extract a Recipe Scan

**As Catherine (Admin)**, I want to upload a scanned recipe image or PDF and have the AI automatically extract the title, ingredients, instructions, and other details, so that I don't have to manually type out each recipe from scratch.

**Acceptance Criteria**:
- The upload interface accepts JPEG, PNG, and PDF files
- After upload, the AI processes the scan and extracts: title, ingredients (as a structured list with quantity and unit), instructions (as ordered steps), and any detectable metadata (servings, prep time, cook time, notes, source attribution, tags)
- A confidence score between 0.0 and 1.0 is generated for the overall extraction
- Extractions above the confidence threshold are automatically saved as approved and visible to Viewers
- Extractions below the threshold are saved as pending review and routed to the review queue
- The original scan file is stored permanently alongside the recipe record
- Catherine receives confirmation that the upload was received and processing has started (processing is asynchronous)
- If processing fails entirely, Catherine is notified with a clear error message and can retry

---

### US-02: Flag a Recipe as Part of Nonna's Original Collection

**As Catherine (Admin)**, I want to mark a recipe as belonging to Nonna's original inherited collection when uploading or editing it, so that the family heritage of each recipe is clearly preserved.

**Acceptance Criteria**:
- A "Nonna's Collection" toggle/checkbox is available on the upload form and the recipe edit form
- The flag defaults to unchecked (false) for all new recipes
- Catherine can toggle the flag on or off at any time from the edit interface
- The flag is displayed as a visual badge on the recipe detail page and recipe cards

---

## EPIC 2: Review & Correction Workflow
*FR-05*

---

### US-03: Review and Correct a Low-Confidence AI Extraction

**As Catherine (Admin)**, I want to see AI-extracted recipes side by side with the original scan so I can spot and fix any errors before they're published, so that the collection is accurate and no family details are lost to OCR mistakes.

**Acceptance Criteria**:
- The review queue shows all recipes with a pending review status, sorted by date added
- The review interface shows the original scan image on the left and the extracted recipe fields (editable form) on the right
- Catherine can edit any extracted field directly in the review interface without leaving the page
- An "Approve" button publishes the recipe, making it visible to all Viewers
- A "Reject" button marks the recipe as rejected; it remains in the system but is never shown to Viewers
- A "Re-process" button re-submits the original scan to the AI pipeline for a fresh extraction attempt
- The review queue badge/count updates in real time as recipes are approved or rejected

---

## EPIC 3: Recipe Browsing & Discovery
*FR-06, FR-03*

---

### US-04: Browse the Full Recipe Collection

**As Aoife (Viewer)**, I want to browse all approved recipes with visual cards showing the recipe name, categories, and a photo of the original scan, so that I can discover recipes that interest me without having to search for something specific.

**Acceptance Criteria**:
- The browse page is the default landing page after login
- Each recipe card displays: title, category tags (meal type, cuisine, dietary labels), and a thumbnail of the original scan (placeholder shown if no scan available)
- The Nonna's Collection badge is shown on cards where the flag is true
- The page supports pagination or infinite scroll and handles 500+ recipes without performance degradation
- Catherine and Aoife both have access to the browse page

---

### US-05: Filter Recipes by Category

**As Aoife (Viewer)**, I want to filter the recipe collection by meal type, cuisine, and dietary labels simultaneously, so that I can quickly narrow down to recipes that fit what I'm looking for right now.

**Acceptance Criteria**:
- Filter controls are available on the browse page for all three category dimensions: meal type, cuisine type, and dietary/allergen labels
- Multiple filters can be active at the same time (e.g. "Italian" + "Dinner" + "Gluten-free")
- Applying or removing a filter updates the results immediately without a page reload
- The active filter selections are clearly visible so Aoife knows what she's filtered on
- A "clear all filters" option is available

---

### US-06: View a Recipe in Full Detail

**As Aoife (Viewer)**, I want to open a recipe and see every detail — including the original scan, personal notes, and family stories — so that I can follow it exactly and feel connected to where it came from.

**Acceptance Criteria**:
- The recipe detail page displays all populated fields: title, ingredients (structured list), instructions (ordered steps), servings, prep time, cook time, notes/stories, source attribution, categories, tags, and date added
- The original scan is displayed on the page and can be opened/zoomed to full resolution
- The Nonna's Collection badge is shown prominently if the recipe is part of the original collection
- The favourite heart icon is visible and reflects Aoife's current favourite status for this recipe
- If any optional fields are empty, they are gracefully hidden (not shown as blank)

---

## EPIC 4: Search
*FR-04*

---

### US-07: Search Across the Entire Recipe Collection

**As Aoife (Viewer)**, I want to type any keyword — an ingredient, a dish name, a cuisine, or a word from a personal note — and instantly see matching recipes, so that I can find exactly the recipe I'm thinking of even if I only remember one small detail about it.

**Acceptance Criteria**:
- The search box is accessible from every page (persistent header or navigation)
- Search covers all text fields: title, ingredients, instructions, notes/stories, source attribution, and tags
- Results appear within 2 seconds for a collection of up to 500 recipes
- Search results display as recipe cards (title, category summary, thumbnail)
- Aoife can combine a search term with active category filters at the same time
- If no results are found, a helpful empty-state message is shown (e.g. "No recipes matched 'artichoke' — try a different search")

---

## EPIC 5: Nonna's Collection
*FR-02 — Nonna's Collection flag*

---

### US-08: Browse Only Nonna's Original Recipes

**As Aoife (Viewer)**, I want to filter the collection to show only Nonna's original inherited recipes, so that I can rediscover the dishes that defined our family and feel close to that heritage.

**Acceptance Criteria**:
- A dedicated "Nonna's Collection" filter option is available on the browse and search pages
- When active, only recipes with the Nonna's Collection flag = true are displayed
- The total count of Nonna's Collection recipes is shown when the filter is active
- The filter can be combined with other category filters and a search term

---

## EPIC 6: Favourites
*FR-09*

---

### US-09: Favourite and Manage Personal Favourite Recipes

**As Aoife (Viewer)**, I want to save recipes to my personal favourites list and access them anytime, so that I can build a collection of the recipes I love without having to search for them again.

**Acceptance Criteria**:
- Every approved recipe card and detail page displays a heart icon indicating whether the recipe is in my favourites
- Clicking the heart icon adds or removes the recipe from my favourites immediately (no page reload)
- A "My Favourites" section in the navigation shows only my favourited recipes
- My favourites list is private — other users cannot see my list
- My favourites persist across logout and login sessions
- Catherine (Admin) can also favourite recipes in the same way

---

## EPIC 7: Meal Planning Agent
*FR-10*

---

### US-10: Plan a Dinner Party Menu from the Collection

**As Catherine (Admin)**, I want to describe a dinner party I'm hosting — how many guests, what cuisine, any dietary needs — and get a full multi-course menu suggested from Nonna's collection, so that I can serve authentic family recipes and impress my guests without spending hours deciding what to cook.

**Scenario**: *Catherine is hosting 8 people for an Italian dinner party. Two guests are vegetarian.*

**Acceptance Criteria**:
- The meal planner accepts: occasion type ("dinner party"), number of guests, preferred cuisine, dietary restrictions
- The AI suggests recipes from the approved collection for: appetiser, main course, and dessert
- Each suggestion links directly to the full recipe detail page
- The plan includes a brief rationale for each suggested recipe (e.g. "Classic Nonna Italian pasta — crowd-pleaser, easily scaled to 8")
- A combined ingredient/shopping list is generated for all recipes in the plan, scaled to the number of guests
- The meal plan can be saved with a name (e.g. "Italian Dinner Party — May 2026") for future reference
- The planner only suggests approved recipes — no pending or rejected recipes appear in suggestions

---

### US-11: Generate a Goal-Based Meal Plan

**As Aoife (Viewer)**, I want to describe what I'm trying to cook this week — a theme, a constraint, or a goal — and get a personalised meal plan using the recipe collection, so that I have a ready-made plan without having to think about what to make every day.

**Scenario**: *Aoife wants a week of quick Italian dinners, nothing over 45 minutes, that she can make after work.*

**Acceptance Criteria**:
- The meal planner accepts a free-text goal description (e.g. "quick Italian weeknight dinners") and optional constraints: dietary restrictions, cuisine type, maximum cook/prep time
- The AI generates a multi-day meal plan using only approved recipes from the collection
- Each recipe in the plan links to its full detail page
- A combined shopping list is generated covering all recipes in the plan
- The plan can be saved for future reference
- If the collection doesn't have enough recipes to fulfil the constraints, the planner returns a helpful message explaining what couldn't be matched rather than suggesting unrelated recipes

---

## EPIC 8: User Management
*FR-07*

---

### US-12: Invite a Family Member to Access the Collection

**As Catherine (Admin)**, I want to invite someone by email so they can create a Viewer account and browse the collection, so that I control who has access without opening the site to the public.

**Acceptance Criteria**:
- Catherine can enter an email address in the admin panel to send an invitation
- The invitee receives an email with a secure, time-limited invitation link
- The invitee can create an account only via the invitation link (no open self-registration)
- New accounts are automatically assigned the Viewer role
- Catherine can see a list of pending invitations and revoke them before they are used
- If an invitation link expires, Catherine can resend it

---

### US-13: Manage User Access

**As Catherine (Admin)**, I want to see all registered users and be able to remove access for anyone who should no longer have it, so that I always know who can see the collection and can act quickly if needed.

**Acceptance Criteria**:
- The admin panel shows a list of all registered users with their name, email, role, and account status
- Catherine can deactivate any Viewer account; deactivated users lose access immediately
- Catherine can reactivate a deactivated account at any time
- Catherine cannot accidentally deactivate her own admin account
- Only users with the Admin role can access the user management section

---

## Story Coverage Matrix

| Requirement Group | User Stories Covered |
|---|---|
| FR-01: Recipe Ingestion & AI Extraction | US-01 |
| FR-02: Recipe Data Model (incl. Nonna flag) | US-01, US-02 |
| FR-03: Multi-Category Classification | US-04, US-05 |
| FR-04: Search & Discovery | US-07 |
| FR-05: Review & Correction Workflow | US-03 |
| FR-06: Recipe Browsing & Display | US-04, US-05, US-06 |
| FR-07: User Management & Access Control | US-12, US-13 |
| FR-08: Original Scan Preservation | US-01, US-06 |
| FR-09: Favourite Recipes | US-09 |
| FR-10: AI Meal Planning Agent | US-10, US-11 |

All 10 FR groups are covered. ✓  
All 13 stories meet INVEST criteria. ✓
