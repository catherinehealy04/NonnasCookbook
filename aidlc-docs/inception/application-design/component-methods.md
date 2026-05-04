# Component Methods — NonnasCookbook

Method signatures and high-level purpose. Detailed business rules will be defined in **Functional Design** per unit.

Type names use Python-style hints. Frontend (C-21..C-29) methods are described conceptually since they will be Angular services/components.

---

## Backend API Service

### C-01: Auth Component

```python
class AuthService:
    def login(email: str, password: str) -> AccessToken: ...
    def verify_token(token: str) -> AuthenticatedUser: ...
    def logout(token: str) -> None: ...
    def issue_invitation_token(invitation_id: UUID) -> str: ...
    def consume_invitation_token(token: str) -> InvitationClaim: ...

# FastAPI dependencies
def require_authenticated() -> AuthenticatedUser: ...
def require_admin() -> AuthenticatedUser: ...
```

### C-02: User Management Component

```python
class UserService:
    def create_via_invitation(token: str, name: str, password: str) -> User: ...
    def list_users() -> List[User]: ...                      # admin-only
    def deactivate(user_id: UUID, actor: AuthenticatedUser) -> User: ...
    def reactivate(user_id: UUID, actor: AuthenticatedUser) -> User: ...

class InvitationService:
    def create(email: str, actor: AuthenticatedUser) -> Invitation: ...
    def list_pending() -> List[Invitation]: ...
    def revoke(invitation_id: UUID) -> None: ...
    def resend(invitation_id: UUID) -> None: ...
```

### C-03: Recipe Component

```python
class RecipeService:
    def create_manual(payload: RecipeCreate, actor: AuthenticatedUser) -> Recipe: ...
    def get(recipe_id: UUID, actor: AuthenticatedUser) -> Recipe: ...
    def list(filters: RecipeFilters, page: int, size: int) -> Page[Recipe]: ...
    def update(recipe_id: UUID, payload: RecipeUpdate, actor: AuthenticatedUser) -> Recipe: ...
    def soft_delete(recipe_id: UUID, actor: AuthenticatedUser) -> None: ...
    def set_nonna_flag(recipe_id: UUID, value: bool) -> Recipe: ...
    def set_categories(recipe_id: UUID, category_ids: List[UUID]) -> Recipe: ...

class CategoryService:
    def list_categories(dimension: CategoryDimension | None) -> List[Category]: ...
    def create_category(name: str, dimension: CategoryDimension) -> Category: ...
```

### C-04: Search Component

```python
class SearchService:
    def search(
        query: str | None,
        filters: RecipeFilters,
        page: int,
        size: int,
        actor: AuthenticatedUser,
    ) -> Page[RecipeSearchResult]: ...
```

### C-05: Upload & Ingestion Component

```python
class UploadService:
    def upload_scan(
        file: UploadFile,
        nonna_collection: bool,
        actor: AuthenticatedUser,
    ) -> Recipe:
        """Persist scan, create draft Recipe, publish extraction_job to queue."""
```

### C-06: Review Workflow Component

```python
class ReviewService:
    def list_pending(page: int, size: int) -> Page[ReviewItem]: ...
    def get_review_payload(recipe_id: UUID) -> ReviewPayload: ...
    def update_extracted_fields(recipe_id: UUID, payload: RecipeUpdate) -> Recipe: ...
    def approve(recipe_id: UUID, actor: AuthenticatedUser) -> Recipe: ...
    def reject(recipe_id: UUID, actor: AuthenticatedUser) -> Recipe: ...
    def reprocess(recipe_id: UUID, actor: AuthenticatedUser) -> Recipe: ...
```

### C-07: Favourites Component

```python
class FavouriteService:
    def add(recipe_id: UUID, user: AuthenticatedUser) -> Favourite: ...
    def remove(recipe_id: UUID, user: AuthenticatedUser) -> None: ...
    def list_for_user(user: AuthenticatedUser, page: int, size: int) -> Page[Recipe]: ...
    def is_favourite(recipe_id: UUID, user: AuthenticatedUser) -> bool: ...
```

### C-08: Meal Plan Component

```python
class MealPlanService:
    def request_plan(payload: PlanRequest, actor: AuthenticatedUser) -> MealPlanJob: ...
    def get_status(plan_id: UUID, actor: AuthenticatedUser) -> MealPlanStatus: ...
    def get(plan_id: UUID, actor: AuthenticatedUser) -> MealPlan: ...
    def list_for_user(user: AuthenticatedUser) -> List[MealPlan]: ...
    def save(plan_id: UUID, name: str, actor: AuthenticatedUser) -> MealPlan: ...
    def delete(plan_id: UUID, actor: AuthenticatedUser) -> None: ...
```

### C-09: Storage Component

```python
class StorageBackend(Protocol):
    def save(file: bytes, content_type: str) -> StorageRef: ...
    def get(ref: StorageRef) -> BinaryIO: ...
    def url(ref: StorageRef) -> str: ...
    def delete(ref: StorageRef) -> None: ...

class LocalFilesystemBackend(StorageBackend): ...
class S3Backend(StorageBackend): ...                    # future

class ThumbnailService:
    def generate(ref: StorageRef, size: ThumbnailSize) -> StorageRef: ...
```

### C-10: Audit & Logging Component

```python
class AuditLogger:
    def log_auth_event(user_id: UUID, event: AuthEvent, request_id: str) -> None: ...
    def log_admin_action(actor: User, action: str, target: str, request_id: str) -> None: ...
    def log_security_event(event_type: SecurityEventType, details: dict) -> None: ...
```

---

## Recipe Extraction Worker

### C-11: Job Consumer Component

```python
class ExtractionJobConsumer:
    def run(self) -> None:
        """Block on Redis, process jobs forever."""
    def handle_job(job: ExtractionJob) -> None: ...
```

### C-12: OCR Component

```python
class OcrService:
    def extract(scan_path: Path) -> OcrResult: ...
    def preprocess(image: Image) -> Image: ...

@dataclass
class OcrResult:
    text: str
    page_confidences: List[float]
    overall_confidence: float
```

### C-13: Extraction LLM Client Component

```python
class ExtractionLLMClient:
    def extract(ocr_text: str) -> ExtractedRecipe: ...

@dataclass
class ExtractedRecipe:
    title: str
    ingredients: List[Ingredient]
    instructions: List[str]
    servings: int | None
    prep_time_minutes: int | None
    cook_time_minutes: int | None
    notes: str | None
    source_attribution: str | None
    tags: List[str]
    field_confidences: Dict[str, float]
```

### C-14: Classification Component

```python
class ClassifierService:
    def classify(recipe_text: str) -> CategoryPredictions: ...
    def warmup(self) -> None: ...

@dataclass
class CategoryPredictions:
    meal_types: Dict[str, float]      # label -> probability
    cuisines: Dict[str, float]
    dietary_labels: Dict[str, float]
    overall_confidence: float
```

### C-15: Confidence Calibrator Component

```python
class ConfidenceCalibrator:
    def calibrate(
        ocr: OcrResult,
        extraction: ExtractedRecipe,
        classification: CategoryPredictions,
    ) -> ConfidenceReport: ...

@dataclass
class ConfidenceReport:
    overall_score: float                 # 0.0–1.0
    auto_accept: bool
    field_flags: Dict[str, float]        # field name -> confidence
```

### C-16: Embedding Component

```python
class EmbeddingService:
    def embed(recipe: Recipe) -> List[float]:                    # 384- or 768-dim vector
    def persist(recipe_id: UUID, embedding: List[float]) -> None: ...
```

---

## Meal Planning Worker

### C-17: Plan Job Consumer Component

```python
class MealPlanJobConsumer:
    def run(self) -> None: ...
    def handle_job(job: MealPlanJob) -> None: ...
```

### C-18: RAG Retriever Component

```python
class RagRetriever:
    def retrieve(request: PlanRequest, k: int = 30) -> List[CandidateRecipe]: ...
```

### C-19: Plan Generator LLM Client Component

```python
class PlanGeneratorLLMClient:
    def generate(request: PlanRequest, candidates: List[CandidateRecipe]) -> RawMealPlan: ...
    def validate_no_hallucination(plan: RawMealPlan, candidates: List[CandidateRecipe]) -> bool: ...
```

### C-20: Shopping List Aggregator Component

```python
class ShoppingListAggregator:
    def aggregate(recipes: List[Recipe], guest_count: int) -> ShoppingList: ...
    def normalize_unit(quantity: float, unit: str) -> Tuple[float, str]: ...
```

---

## Frontend Components (conceptual — Angular)

### C-21: Auth Module
- `LoginComponent` — form with email/password, calls API client, stores JWT
- `InviteAcceptComponent` — token-driven registration form
- `AuthGuard` — Angular route guard for authenticated routes
- `AdminGuard` — route guard for admin-only routes

### C-22: Browse Module
- `RecipeListComponent` — main recipe browse page with cards, pagination
- `CategoryFilterComponent` — filter sidebar/dropdown
- `NonnaToggleComponent` — Nonna's Collection switch

### C-23: Recipe Detail Module
- `RecipeDetailComponent` — full recipe page with original scan viewer
- `OriginalScanViewerComponent` — zoomable image/PDF viewer
- `FavouriteToggleComponent` — heart icon component

### C-24: Search Module
- `SearchInputComponent` — persistent search bar in header
- `SearchResultsComponent` — results list

### C-25: Favourites Module
- `MyFavouritesComponent` — current user's favourite recipes

### C-26: Admin Module (lazy-loaded)
- `UploadComponent` — scan upload form
- `ReviewQueueComponent` — pending review list
- `ReviewDetailComponent` — side-by-side review with edit form
- `UserManagementComponent` — user list with deactivate controls
- `InvitationManagementComponent` — invite/list/revoke

### C-27: Meal Planner Module
- `PlanRequestFormComponent` — input form (occasion, constraints, guests)
- `PlanGenerationStatusComponent` — polls status while generating
- `PlanResultComponent` — generated plan display with shopping list
- `SavedPlansComponent` — list of saved plans

### C-28: Shared API Client Service

```typescript
class ApiClient {
  get<T>(path: string, params?: object): Observable<T>;
  post<T>(path: string, body: object): Observable<T>;
  put<T>(path: string, body: object): Observable<T>;
  delete<T>(path: string): Observable<T>;
  upload<T>(path: string, file: File, fields?: object): Observable<T>;
}
```

### C-29: Shared State Service

```typescript
class SessionState {
  currentUser$: Observable<User | null>;
  setUser(user: User): void;
  clear(): void;
}

class FilterState {
  activeFilters$: Observable<RecipeFilters>;
  updateFilters(filters: Partial<RecipeFilters>): void;
}
```

---

## Cross-Service Data Contracts

The Backend API and Workers communicate via Redis-queued JSON messages. Key job schemas:

```python
@dataclass
class ExtractionJob:
    job_id: UUID
    recipe_id: UUID
    scan_ref: StorageRef
    reprocess: bool = False

@dataclass
class MealPlanJob:
    job_id: UUID
    plan_id: UUID
    user_id: UUID
    request: PlanRequest

@dataclass
class PlanRequest:
    occasion_type: Literal["dinner_party", "goal_based"]
    goal_description: str | None
    cuisine: str | None
    meal_type: str | None
    dietary_restrictions: List[str]
    guest_count: int | None
    max_total_time_minutes: int | None
    days: int | None                     # for multi-day goal-based plans
```

These are the public contracts between services and will be carried forward into the Functional Design stage for each unit.
