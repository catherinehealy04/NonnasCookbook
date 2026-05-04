# Requirements Clarification Questions — NonnasCookbook

Please answer each question by filling in the letter choice after the `[Answer]:` tag.  
If none of the options match your needs, choose **X** and describe your preference after the tag.

---

## SECTION 1: Source Material & Digitization

## Question 1
What are the primary source formats for the physical/unstructured recipes that need to be digitized?

A) Photos or scans of handwritten recipe cards/notebooks
B) Typed or printed documents (PDF, Word, paper printouts)
C) A mix of handwritten, typed, and printed sources
D) Digital text files that are messy/unstructured (e.g. emails, notes apps)
X) Other (please describe after [Answer]: tag below)

[Answer]:  C, there are alot of lose papers and homemade cookbooks, some are hand-written, others are cut out from magazines, the recipies are in all different formats and some of them have pictures 

---

## Question 2
How do you plan to get recipe content into the system for digitization?

A) Upload photos/scans directly through the website
B) Manually type or paste text into the website
C) Both — upload images AND type/paste text
D) Batch import (e.g. upload many files at once)
X) Other (please describe after [Answer]: tag below)

[Answer]: I plan to scan the files and then what I do from there I do not have a preference, I eventually want to have a section in the website where a user can upload their own scanned recipies but that is not needed for MVP 


---

## Question 3
Should the system use AI (e.g. OCR + language model) to automatically extract and structure recipe content from uploaded images or raw text?

A) Yes — AI should auto-extract ingredients, steps, title, etc. from uploaded material
B) No — I will manually enter recipe details; AI is only needed for classification
C) Both — AI extracts a first draft, but I review and correct before saving
X) Other (please describe after [Answer]: tag below)

[Answer]:  A, I want to utilize AI as much as I can during this project. I would not mind a feature that if the AI is not confident on something it wants human review but for the most part it should do it itself 

---

## SECTION 2: Users & Access

## Question 4
Who will use this application?

A) Just me — private personal/family cookbook (single user, no login needed)
B) A small group (family members) — requires simple login/accounts
C) Potentially public — anyone can browse, but only I can add/edit
D) Fully public — anyone can browse and contribute recipes
X) Other (please describe after [Answer]: tag below)

[Answer]: B, for now, maybe eventually I would like it to be public but for this first mvp iteration (which might last a long time since this a person project) is just for my family and friends 

---

## Question 5
Is user authentication (login) required?

A) No — the site is open, no login needed
B) Yes — single admin account (just me)
C) Yes — multiple user accounts with different roles (admin, viewer, contributor)
X) Other (please describe after [Answer]: tag below)

[Answer]: C, yes I would like some multiple accounts but I will be the only admin  

---

## SECTION 3: Recipe Data & Categories

## Question 6
What recipe data fields should be captured? (select the best match)

A) Basic — title, ingredients, instructions, category
B) Standard — title, ingredients, instructions, category, servings, prep time, cook time, notes
C) Rich — all standard fields plus: source attribution, date added, original image/scan, personal notes/stories, tags
D) Custom — I have a specific set of fields in mind (describe after [Answer]: tag)
X) Other (please describe after [Answer]: tag below)

[Answer]: C, rich I want as much information from these recipies 

---

## Question 7
What are the primary categories you want recipes classified into? (select the best match)

A) Meal type — breakfast, lunch, dinner, dessert, snack, drink
B) Cuisine type — Italian, Irish, French, American, etc.
C) Both meal type and cuisine type
D) Custom categories — I have specific categories in mind (describe after [Answer]: tag)
X) Other (please describe after [Answer]: tag below)

[Answer]: C, I want as many categories as realistically possible, any that someone would search up for when looking for a recipie 

---

## Question 8
Should categories also include dietary/allergen labels (e.g. vegetarian, vegan, gluten-free, nut-free)?

A) Yes — dietary and allergen labels are important
B) No — not needed for now
C) Maybe later — skip for MVP but design to support it
X) Other (please describe after [Answer]: tag below)

[Answer]: I will want to add it so if it would be alot of work then we can push it past mvp but if its easier to add it now then lets add it 

---

## SECTION 4: Search & Discovery

## Question 9
What search capabilities are most important?

A) Search by recipe title or keyword only
B) Search by ingredient (e.g. "find all recipes with chicken")
C) Full search — title, ingredients, instructions, notes, categories all searchable
D) Filter/browse by category only (no free-text search needed)
X) Other (please describe after [Answer]: tag below)

[Answer]: c full seach 

---

## SECTION 5: Review & Correction

## Question 10
How should the review and correction workflow work after AI digitization?

A) Show a side-by-side view of the original source and the extracted text for me to correct
B) Show a simple form pre-filled with extracted data that I can edit
C) Flag low-confidence extractions for review; accept high-confidence ones automatically
D) All extracted recipes go into a "pending review" queue before being published
X) Other (please describe after [Answer]: tag below)

[Answer]: C, Flag low-confidence extractions for review and for those that need review Show a side-by-side view of the original source and the extracted text for me to correct

---

## SECTION 6: Technology & Deployment

## Question 11
Do you have a preference for the technology stack?

A) Python backend (e.g. FastAPI or Flask) + React or Vue frontend
B) Python backend + simple HTML/CSS/JS frontend (no frontend framework)
C) Node.js backend + React or Vue frontend
D) No preference — choose what best fits the project
X) Other (please describe after [Answer]: tag below)

[Answer]: Python backend and maybe an angular frontend

---

## Question 12
Where should the application be deployed/hosted?

A) Local machine only (runs on my computer, not accessible online)
B) Cloud — AWS, GCP, or Azure (describe preferred cloud after [Answer]: tag if applicable)
C) Simple hosting platform — Heroku, Railway, Render, Fly.io, or similar
D) No preference — suggest the simplest option for MVP
X) Other (please describe after [Answer]: tag below)

[Answer]: lets do local for mvp but eventually I would like it hosted on a public internet site, I am not sure how to do that in the most cost effective way 

---

## Question 13
Should original source images/scans be stored and viewable alongside the digitized recipe?

A) Yes — preserve and display the original alongside the digitized version
B) No — only the digitized text version needs to be stored
C) Optional — store originals but don't prominently display them
X) Other (please describe after [Answer]: tag below)

[Answer]: A, yes preserve the original 

---

## SECTION 7: Scale & Growth

## Question 14
Approximately how many recipes are in the initial collection to be digitized?

A) Small — under 50 recipes
B) Medium — 50 to 200 recipes
C) Large — 200 to 500 recipes
D) Very large — over 500 recipes
X) Other (please describe after [Answer]: tag below)

[Answer]: D, I have three reuseable grocery bags full of recipies 

---

## SECTION 8: Extensions

## Question 15
Should security extension rules be enforced for this project?

A) Yes — enforce all SECURITY rules as blocking constraints (recommended for production-grade applications)
B) No — skip all SECURITY rules (suitable for PoCs, prototypes, and experimental projects)
X) Other (please describe after [Answer]: tag below)

[Answer]: A, yes I eventually want this to be production 

---

## Question 16
Should property-based testing (PBT) rules be enforced for this project?

A) Yes — enforce all PBT rules as blocking constraints (recommended for projects with business logic, data transformations, serialization, or stateful components)
B) Partial — enforce PBT rules only for pure functions and serialization round-trips
C) No — skip all PBT rules (suitable for simple CRUD applications or thin integration layers)
X) Other (please describe after [Answer]: tag below)

[Answer]:  A
