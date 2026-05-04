# Execution Plan — NonnasCookbook

## Detailed Analysis Summary

### Project Type
**Greenfield** — new project, no existing codebase to integrate with.

### Change Impact Assessment

| Impact Area | Affected | Description |
|---|---|---|
| User-facing changes | Yes | Full new web application for Admin (Catherine) and Viewer (family/friends) personas |
| Structural changes | Yes | Entire system architecture is new — backend, frontend, AI services, database, file storage |
| Data model changes | Yes | New PostgreSQL schema covering recipes, users, favourites, meal plans, categories |
| API changes | Yes | New backend REST API plus internal interfaces between services and AI components |
| NFR impact | Yes | Security (full SECURITY-01..15 enforcement), PBT (full PBT-01..10 enforcement), performance, scalability |

### Risk Assessment

| Dimension | Level | Rationale |
|---|---|---|
| **Overall Risk** | Medium-High | Custom AI pipeline is the largest unknown; everything else is well-trodden territory |
| **Rollback Complexity** | Easy | No production users; iteration is cheap until launch |
| **Testing Complexity** | Complex | PBT extension fully enforced; AI confidence routing, meal plan generation, and search invariants all need property-based tests alongside example-based tests |
| **Architectural Risk** | High (one area) | "Custom AI, no third-party APIs" decision must be resolved during NFR Requirements — choice between fine-tuned open-source LLM, self-hosted Ollama, or fully custom-trained pipeline drives the rest of the architecture |

---

## Workflow Visualization

```mermaid
flowchart TD
    Start(["User Request"])

    subgraph INCEPTION["INCEPTION PHASE"]
        WD["Workspace Detection<br/><b>COMPLETED</b>"]
        RA["Requirements Analysis<br/><b>COMPLETED</b>"]
        US["User Stories<br/><b>COMPLETED</b>"]
        WP["Workflow Planning<br/><b>IN PROGRESS</b>"]
        AD["Application Design<br/><b>EXECUTE</b>"]
        UG["Units Generation<br/><b>EXECUTE</b>"]
    end

    subgraph CONSTRUCTION["CONSTRUCTION PHASE"]
        FD["Functional Design<br/>per-unit<br/><b>EXECUTE</b>"]
        NFRA["NFR Requirements<br/>per-unit<br/><b>EXECUTE</b>"]
        NFRD["NFR Design<br/>per-unit<br/><b>EXECUTE</b>"]
        ID["Infrastructure Design<br/>per-unit<br/><b>EXECUTE</b>"]
        CG["Code Generation<br/>per-unit<br/><b>EXECUTE</b>"]
        BT["Build and Test<br/><b>EXECUTE</b>"]
    end

    subgraph OPERATIONS["OPERATIONS PHASE"]
        OPS["Operations<br/><b>PLACEHOLDER</b>"]
    end

    Start --> WD
    WD --> RA
    RA --> US
    US --> WP
    WP --> AD
    AD --> UG
    UG --> FD
    FD --> NFRA
    NFRA --> NFRD
    NFRD --> ID
    ID --> CG
    CG --> BT
    BT -.-> OPS
    BT --> End(["Complete"])

    style WD fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style RA fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style US fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style WP fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style AD fill:#FFA726,stroke:#E65100,stroke-width:3px,stroke-dasharray: 5 5,color:#000
    style UG fill:#FFA726,stroke:#E65100,stroke-width:3px,stroke-dasharray: 5 5,color:#000
    style FD fill:#FFA726,stroke:#E65100,stroke-width:3px,stroke-dasharray: 5 5,color:#000
    style NFRA fill:#FFA726,stroke:#E65100,stroke-width:3px,stroke-dasharray: 5 5,color:#000
    style NFRD fill:#FFA726,stroke:#E65100,stroke-width:3px,stroke-dasharray: 5 5,color:#000
    style ID fill:#FFA726,stroke:#E65100,stroke-width:3px,stroke-dasharray: 5 5,color:#000
    style CG fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style BT fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style OPS fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style INCEPTION fill:#BBDEFB,stroke:#1565C0,stroke-width:3px,color:#000
    style CONSTRUCTION fill:#C8E6C9,stroke:#2E7D32,stroke-width:3px,color:#000
    style OPERATIONS fill:#FFF59D,stroke:#F57F17,stroke-width:3px,color:#000
    style Start fill:#CE93D8,stroke:#6A1B9A,stroke-width:3px,color:#000
    style End fill:#CE93D8,stroke:#6A1B9A,stroke-width:3px,color:#000

    linkStyle default stroke:#333,stroke-width:2px
```

---

## Phases to Execute

### INCEPTION PHASE
- [x] **Workspace Detection** — COMPLETED (Greenfield confirmed)
- [x] **Requirements Analysis** — COMPLETED (10 FR groups, 8 NFR groups, security + PBT enforced)
- [x] **User Stories** — COMPLETED (13 stories, 8 epics, 2 personas)
- [x] **Workflow Planning** — IN PROGRESS
- [ ] **Application Design** — EXECUTE
  - **Rationale**: Multiple new components needed (backend API, frontend SPA, AI extraction pipeline, meal planning agent). Service layer design required. Component boundaries and dependencies need clarification before unit decomposition.
- [ ] **Units Generation** — EXECUTE
  - **Rationale**: System naturally decomposes into 5+ distinct units of work (backend, frontend, AI extraction, meal planning, infrastructure). Decomposition needed for parallel construction and clear ownership.

### CONSTRUCTION PHASE (Per-Unit Loop)
- [ ] **Functional Design** (per-unit) — EXECUTE
  - **Rationale**: Each unit has new data models, business logic, and complex behaviour requiring detailed design (e.g. AI confidence routing, meal plan generation, search invariants).
- [ ] **NFR Requirements** (per-unit) — EXECUTE
  - **Rationale**: Security extension fully enabled (15 rules); PBT extension fully enabled (10 rules); custom-AI architectural decision must be resolved (fine-tune vs self-hosted vs custom-trained); tech stack still has open questions (specific LLM choice, OCR confidence calibration, Angular vs vanilla setup).
- [ ] **NFR Design** (per-unit) — EXECUTE
  - **Rationale**: Follows NFR Requirements; security patterns and PBT property identification need to be formalised before code generation.
- [ ] **Infrastructure Design** (per-unit) — EXECUTE
  - **Rationale**: Docker Compose setup, PostgreSQL config, file storage abstraction, AI service hosting (likely local Ollama for MVP), and future cloud migration preparation all need explicit design.
- [ ] **Code Generation** (per-unit) — EXECUTE (always)
  - **Rationale**: Implementation needed for every unit.
- [ ] **Build and Test** — EXECUTE (always)
  - **Rationale**: Build instructions, unit tests, integration tests, PBT execution, and security verification all required.

### OPERATIONS PHASE
- [ ] **Operations** — PLACEHOLDER (not implemented in current AI-DLC version)

---

## Preliminary Unit Decomposition (will be finalised in Units Generation)

Approximate units the system is likely to decompose into:

| Unit | Scope |
|---|---|
| **U1: Backend API & Data Layer** | FastAPI app, PostgreSQL schema, authentication, recipe CRUD, search, favourites, user management, meal plan persistence |
| **U2: AI Extraction Pipeline** | OCR (Tesseract), custom AI extraction service, confidence scoring, classification, review-queue routing |
| **U3: AI Meal Planning Agent** | Separate AI agent service, plan generation, shopping list aggregation |
| **U4: Frontend Web Application** | Angular SPA covering Admin and Viewer experiences (browse, search, review queue, favourites, meal planner UI) |
| **U5: Infrastructure & Deployment** | Docker Compose, file storage abstraction, environment configuration, local-to-cloud migration scaffolding |

Final unit boundaries may shift slightly during Application Design.

---

## Key Decisions Deferred to Later Stages

These open questions are intentionally deferred — they belong in stages where the right context exists:

1. **Custom AI approach** (resolved in NFR Requirements / Application Design) — fine-tune open-source model, self-host via Ollama, or train from scratch?
2. **OCR confidence threshold** (Functional Design of U2) — what numerical threshold separates auto-accept from review-queue?
3. **Category taxonomy** (Application Design) — which specific cuisines, meal types, and dietary labels go in the seed data?
4. **Frontend state management** (NFR Design of U4) — NgRx, Akita, or simpler service-based state?
5. **Future hosting target** (Infrastructure Design) — Railway vs Render vs Fly.io for cost-effective public deployment.

---

## Estimated Scope

- **Total INCEPTION stages**: 6 (4 complete, 2 remaining)
- **Total CONSTRUCTION stages**: 6 per unit × ~5 units = ~30 per-unit stage executions, plus 1 Build and Test
- **Project size**: Personal project, single contributor (Catherine), no fixed deadline

## Success Criteria

- **Primary Goal**: A working local-deployment NonnasCookbook MVP that can ingest, AI-process, store, search, favourite, and meal-plan from a digitised recipe collection.
- **Key Deliverables**:
  - All 13 user stories implemented and verified
  - All 10 FR groups satisfied
  - All applicable SECURITY rules verified compliant
  - All applicable PBT rules verified compliant with passing property tests
  - Local deployment via Docker Compose runs end-to-end
  - Documentation: README, architecture overview, deployment instructions
- **Quality Gates**:
  - User stories acceptance criteria all pass
  - Security compliance summary clean at each stage gate
  - PBT compliance summary clean at each stage gate
  - Build and Test stage produces a green run before close-out
