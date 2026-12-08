"""Route Optimization Agent (Phase 6).

Consumes prioritized recommendations from Phase 5 and generates
optimized truck routes using VRP solving algorithms.

Responsibilities:
- Load recommendations from database (Phase 5 output)
- Apply VRP solver to generate routes
- Validate routes against constraints
- Store routes for execution (Phase 7+)
- Track scheduling metrics

No LLM required - pure optimization logic.
"""

from typing import Any, Dict, List, Optional
from datetime import datetime
import uuid

from psycopg2.extras import Json
from config import get_config
from utils import get_logger
from database.connection import transaction
from agents.routing.vrp import VRPSolver, VRPAlgorithm, VRPConstraints
from agents.routing.routes import RouteSet

logger = get_logger(__name__)


class RouteOptimizationAgent:
    """Generate and optimize truck routes for bike redistribution."""

    def __init__(
        self,
        time_zone: str = "America/New_York",
        vrp_algorithm: VRPAlgorithm = VRPAlgorithm.GREEDY,
        truck_capacity: int = 100,
        max_route_distance_km: float = 50.0,
        max_route_time_minutes: float = 480.0,
        truck_speed_kmh: float = 20.0,
        min_bikes_per_route: int = 10,
        max_trucks: int = 10,
    ):
        """Initialize route optimization agent.

        Args:
            time_zone: Timezone for timestamps
            vrp_algorithm: VRP solving algorithm
            truck_capacity: Bikes per truck
            max_route_distance_km: Maximum route distance
            max_route_time_minutes: Maximum route time (minutes)
            truck_speed_kmh: Average truck speed
            min_bikes_per_route: Minimum bikes to justify a route
            max_trucks: Maximum trucks available
        """
        self.time_zone = time_zone
        self.vrp_algorithm = vrp_algorithm
        self.truck_capacity = int(truck_capacity)
        self.max_route_distance_km = float(max_route_distance_km)
        self.max_route_time_minutes = float(max_route_time_minutes)
        self.truck_speed_kmh = float(truck_speed_kmh)
        self.min_bikes_per_route = int(min_bikes_per_route)
        self.max_trucks = int(max_trucks)

        # Validate parameters
        if truck_capacity <= 0:
            raise ValueError("truck_capacity must be positive")
        if max_trucks < 1:
            raise ValueError("max_trucks must be at least 1")

    def _load_recommendations(self, conn, recommendation_run_id: str) -> List[Dict[str, Any]]:
        """Load prioritized recommendations from Phase 5.

        Args:
            conn: Database connection
            recommendation_run_id: Agent run ID from Phase 5

        Returns:
            List of recommendations with coordinates
        """
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    r.recommendation_id,
                    r.source_station_id,
                    r.target_station_id,
                    r.suggested_bike_count,
                    r.priority,
                    r.priority_score,
                    source.latitude AS source_lat,
                    source.longitude AS source_lon,
                    target.latitude AS target_lat,
                    target.longitude AS target_lon
                FROM recommendations r
                JOIN stations source ON r.source_station_id = source.station_id
                JOIN stations target ON r.target_station_id = target.station_id
                WHERE r.status = 'pending'
                  AND r.agent_run_id = %s
                ORDER BY r.priority_score DESC
                """,
                (recommendation_run_id,),
            )

            recommendations = []
            for row in cur.fetchall():
                recommendations.append(
                    {
                        "recommendation_id": row[0],
                        "source_station_id": row[1],
                        "target_station_id": row[2],
                        "suggested_bike_count": row[3],
                        "priority": row[4],
                        "priority_score": row[5],
                        "source_lat": row[6],
                        "source_lon": row[7],
                        "target_lat": row[8],
                        "target_lon": row[9],
                    }
                )

            logger.info(f"Loaded {len(recommendations)} recommendations for routing")
            return recommendations

    def run(
        self,
        conn,
        recommendation_run_id: str,
        agent_run_id: str,
    ) -> Dict[str, Any]:
        """Generate optimized routes for bike redistribution.

        Args:
            conn: Database connection
            recommendation_run_id: ID of Phase 5 recommendation run
            agent_run_id: Unique ID for this routing run

        Returns:
            Summary dict with route count, metrics, etc.
        """
        logger.info(f"Starting route optimization (run_id={agent_run_id})")

        # Load recommendations
        recommendations = self._load_recommendations(conn, recommendation_run_id)
        if not recommendations:
            logger.warning("No recommendations available for routing")
            return {
                "agent_name": "route_optimization",
                "recommendation_run_id": recommendation_run_id,
                "agent_run_id": agent_run_id,
                "routes_generated": 0,
                "total_distance_km": 0.0,
                "total_time_minutes": 0.0,
                "recommendations_scheduled": 0,
                "recommendations_unscheduled": len(recommendations),
            }

        # Create VRP solver
        constraints = VRPConstraints(
            truck_capacity=self.truck_capacity,
            max_route_distance_km=self.max_route_distance_km,
            max_route_time_minutes=self.max_route_time_minutes,
            truck_speed_kmh=self.truck_speed_kmh,
        )
        solver = VRPSolver(algorithm=self.vrp_algorithm, constraints=constraints)

        # Solve VRP
        logger.info(f"Solving VRP with {len(recommendations)} recommendations")
        route_set = solver.solve(recommendations)

        # Validate routes
        for route in route_set.routes:
            is_feasible, reason = route.is_feasible(
                truck_capacity=self.truck_capacity,
                max_route_distance=self.max_route_distance_km,
                max_route_time=self.max_route_time_minutes,
            )
            if not is_feasible:
                logger.warning(
                    f"Route {route.route_id} infeasible: {reason}. "
                    f"Distance: {route.total_distance_km:.1f}km, "
                    f"Time: {route.total_time_minutes:.0f}min"
                )

        # Store routes in database
        with transaction(conn) as cursor:
            for route in route_set.routes:
                route_evidence = {
                    "algorithm": self.vrp_algorithm.value,
                    "truck_capacity": self.truck_capacity,
                    "max_distance_km": self.max_route_distance_km,
                    "max_time_minutes": self.max_route_time_minutes,
                    "stops": [
                        {
                            "sequence": s.sequence,
                            "station_id": s.station_id,
                            "type": s.stop_type.value,
                            "bikes": s.bikes_count,
                            "priority": s.priority,
                        }
                        for s in route.stops
                    ],
                    "metrics": {
                        "total_distance_km": round(route.total_distance_km, 2),
                        "total_time_minutes": round(route.total_time_minutes, 1),
                        "bikes_delivered": route.bikes_delivered,
                    },
                }

                cursor.execute(
                    """
                    INSERT INTO truck_routes (
                        route_id,
                        truck_id,
                        status,
                        stops_count,
                        total_distance_km,
                        total_time_minutes,
                        bikes_to_move,
                        evidence,
                        agent_run_id
                    ) VALUES (
                        %s, %s, 'pending', %s, %s, %s, %s, %s, %s
                    )
                    """,
                    (
                        route.route_id,
                        route.truck_id,
                        len(route.stops),
                        round(route.total_distance_km, 2),
                        round(route.total_time_minutes, 1),
                        route.bikes_delivered,
                        Json(route_evidence),
                        agent_run_id,
                    ),
                )

                logger.info(
                    f"Stored route {route.route_id}: "
                    f"{len(route.stops)} stops, "
                    f"{route.total_distance_km:.1f}km, "
                    f"{route.bikes_delivered} bikes"
                )

        # Return summary
        return {
            "agent_name": "route_optimization",
            "recommendation_run_id": recommendation_run_id,
            "agent_run_id": agent_run_id,
            "routes_generated": len(route_set.routes),
            "total_distance_km": round(route_set.total_distance_km, 2),
            "total_time_minutes": round(route_set.total_time_minutes, 1),
            "total_bikes_to_move": route_set.total_bikes_delivered,
            "recommendations_scheduled": len(recommendations)
            - route_set.unscheduled_recommendations,
            "recommendations_unscheduled": route_set.unscheduled_recommendations,
            "vrp_algorithm": self.vrp_algorithm.value,
            "truck_capacity": self.truck_capacity,
            "max_route_distance_km": self.max_route_distance_km,
            "max_route_time_minutes": self.max_route_time_minutes,
        }
