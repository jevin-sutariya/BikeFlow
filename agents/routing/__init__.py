"""Route Optimization Agent (Phase 6).

Converts prioritized recommendations into optimized truck routes.

Main classes:
- RouteOptimizationAgent: Orchestrates routing and stores results
- VRPSolver: Solves Vehicle Routing Problem (multiple algorithms)
- Route: Represents a single truck's route
- RouteSet: Collection of all routes for a optimization run

Algorithms:
- Greedy Nearest-Neighbor (Phase 6 MVP)
- Cluster-First Route-Second (Phase 6+)
- Clarke-Wright Savings (Phase 6+)

Usage:
    from agents.routing import RouteOptimizationAgent
    from config import get_config

    config = get_config()
    agent = RouteOptimizationAgent(
        truck_capacity=config.recommendation.truck_capacity,
        max_route_distance_km=config.recommendation.max_route_distance_km
    )

    conn = database.get_db_connection()
    result = agent.run(conn, recommendation_run_id, agent_run_id)
    print(f"Generated {result['routes_generated']} routes")
"""

from agents.routing.agent import RouteOptimizationAgent
from agents.routing.vrp import VRPSolver, VRPAlgorithm, VRPConstraints
from agents.routing.routes import Route, RouteSet, Stop, StopType

__all__ = [
    "RouteOptimizationAgent",
    "VRPSolver",
    "VRPAlgorithm",
    "VRPConstraints",
    "Route",
    "RouteSet",
    "Stop",
    "StopType",
]
