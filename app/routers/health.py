from fastapi import APIRouter

# Create a router to group health-related endpoints (shows as "health" in docs)
router = APIRouter(tags=["health"])

@router.get("/health")
def health():
    # Returning a dict makes FastAPI serialize it as JSON automatically
    return {"status": "ok"}