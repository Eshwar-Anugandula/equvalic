from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional
from services.conversion_engine_manager import get_conversion_engine_manager


@dataclass
class PlatformHealthResponse:
    overall: str             # HEALTHY | DEGRADED | UNHEALTHY
    analysis_engine: dict    # {"status": "up", "version": "1.0.0"}
    conversion_engine: dict  # {"status": "up|down", "uptime": float, "last_health_check": str}
    timestamp: str           # ISO 8601


class HealthAggregator:
    async def check(self) -> PlatformHealthResponse:
        timestamp = datetime.now(timezone.utc).isoformat()
        try:
            conv_manager = get_conversion_engine_manager()
            ce_healthy = await conv_manager.is_healthy()
            ce_status = {
                "status": "up" if ce_healthy else "down",
                "uptime": conv_manager.uptime,
                "last_health_check": (
                    conv_manager.last_health_check.isoformat()
                    if conv_manager.last_health_check else None
                ),
            }
            ae_status = {"status": "up", "version": "1.0.0"}
            overall = "HEALTHY" if ce_healthy else "DEGRADED"
            return PlatformHealthResponse(overall, ae_status, ce_status, timestamp)
        except Exception as e:
            return PlatformHealthResponse(
                overall="UNHEALTHY",
                analysis_engine={"status": "error", "error": str(e)},
                conversion_engine={"status": "unknown"},
                timestamp=timestamp,
            )
