from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.api.deps import verify_user_or_api_key
from app.core.database import get_db
from app.schemas.analytics import (
    HatcheryOverviewKPIs, BreedComparisonResponse, MortalityTrendsResponse,
    EconomicYieldResponse, MortalityProgressionResponse
)
from app.services.analytics_service import AnalyticsService
from app.models.batch import DuckBreed, BatchStatus

router = APIRouter(prefix="/analytics", tags=["Hatchery Analytics"])


@router.get("/overview", response_model=HatcheryOverviewKPIs, summary="Get overall hatchery KPIs")
def get_overview(db: Session = Depends(get_db), current_user=Depends(verify_user_or_api_key)):
    return AnalyticsService.get_overview_kpis(db)


@router.get("/breed-comparison", response_model=BreedComparisonResponse, summary="Get breed fertility and hatch yield comparisons")
def get_breed_comparison(db: Session = Depends(get_db), current_user=Depends(verify_user_or_api_key)):
    return AnalyticsService.get_breed_comparison(db)


@router.get("/mortality-trends", response_model=MortalityTrendsResponse, summary="Get Day 10 cull trend")
def get_mortality_trends(db: Session = Depends(get_db), current_user=Depends(verify_user_or_api_key)):
    return AnalyticsService.get_mortality_trends(db)


@router.get("/mortality-progression", response_model=MortalityProgressionResponse, summary="Get Day 10 outcomes by breed")
def get_mortality_progression(db: Session = Depends(get_db), current_user=Depends(verify_user_or_api_key)):
    return AnalyticsService.get_mortality_progression(db)


@router.get("/economic-yield", response_model=EconomicYieldResponse, summary="Get Day-10 Penoy salvage revenue & financial ROI")
def get_economic_yield(batch_id: str | None = None, breed: DuckBreed | None = None,
                       status: BatchStatus | None = None, db: Session = Depends(get_db),
                       current_user=Depends(verify_user_or_api_key)):
    return AnalyticsService.get_economic_yield(db, batch_id=batch_id, breed=breed, status=status)
