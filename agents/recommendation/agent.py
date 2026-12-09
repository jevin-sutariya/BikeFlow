"""Deterministic bike redistribution recommendation agent.

The agent compares each station's observed net flow with its historical
expected net flow at a common recent timestamp. Stations with unexpected
surplus pressure become possible sources; stations with unexpected deficit
pressure become possible targets. High-confidence anomaly signals and
geographic distance are used to rank feasible transfer pairs.

No LLM is required for this numerical decision logic.
"""

from __future__ import annotations

import math
from typing import Any

from psycopg2.extras import Json


class RecommendationAgent:
    SOURCE_ANOMALY_TYPES = ("return_spike", "pickup_drop")
    TARGET_ANOMALY_TYPES = ("pickup_spike", "return_drop")
    SEVERITY_WEIGHT = {"low": 1, "medium": 2, "high": 3, "critical": 4}

    def __init__(
        self,
        time_zone: str = "America/New_York",
        baseline_method: str = "weekday_hour_historical_mean_min3",
        min_snapshot_stations: int = 10,
        min_flow_pressure: float = 2.0,
        max_distance_km: float = 2.0,
        min_bikes_to_move: int = 2,
        max_bikes_per_recommendation: int = 10,
        max_recommendations: int = 50,
    ):
        if min_snapshot_stations < 2:
            raise ValueError("min_snapshot_stations must be at least 2")
        if min_flow_pressure <= 0:
            raise ValueError("min_flow_pressure must be positive")
        if max_distance_km <= 0:
            raise ValueError("max_distance_km must be positive")
        if min_bikes_to_move < 1:
            raise ValueError("min_bikes_to_move must be at least 1")
        if max_bikes_per_recommendation < min_bikes_to_move:
            raise ValueError(
                "max_bikes_per_recommendation must be >= min_bikes_to_move"
            )
        if max_recommendations < 1:
            raise ValueError("max_recommendations must be at least 1")

        self.time_zone = time_zone
        self.baseline_method = baseline_method
        self.min_snapshot_stations = min_snapshot_stations
        self.min_flow_pressure = float(min_flow_pressure)
        self.max_distance_km = float(max_distance_km)
        self.min_bikes_to_move = int(min_bikes_to_move)
        self.max_bikes_per_recommendation = int(max_bikes_per_recommendation)
        self.max_recommendations = int(max_recommendations)

    @staticmethod
    def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """Return great-circle distance between two station coordinates."""
        earth_radius_km = 6371.0088
        phi1, phi2 = math.radians(lat1), math.radians(lat2)
        delta_phi = math.radians(lat2 - lat1)
        delta_lambda = math.radians(lon2 - lon1)
        a = (
            math.sin(delta_phi / 2) ** 2
            + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
        )
        return 2 * earth_radius_km * math.asin(min(1.0, math.sqrt(a)))

    @staticmethod
    def _priority(score: float) -> str:
        # Keep the values to the common low/medium/high set used by the schema.
        if score >= 75:
            return "high"
        if score >= 50:
            return "medium"
        return "low"

    def _validate_recommendation_schema(self, cur) -> None:
        required_columns = {
            "source_station_id",
            "target_station_id",
            "source_metric_id",
            "target_metric_id",
            "priority_score",
            "priority",
            "suggested_bike_count",
            "explanation",
            "evidence",
            "status",
            "agent_run_id",
        }
        cur.execute("""
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name = 'recommendations'
            """)
        actual_columns = {row[0] for row in cur.fetchall()}
        missing = sorted(required_columns - actual_columns)
        if missing:
            raise RuntimeError(
                "The recommendations table is missing required columns: "
                + ", ".join(missing)
                + ". Compare its definition with database/schema.sql before running this agent."
            )

    def _load_latest_anomaly_run(self, cur):
        cur.execute("""
            SELECT agent_run_id
            FROM agent_runs
            WHERE agent_name = 'anomaly'
              AND status = 'completed'
            ORDER BY completed_at DESC NULLS LAST, started_at DESC
            LIMIT 1
            """)
        row = cur.fetchone()
        if not row:
            raise ValueError(
                "No completed Anomaly Agent run exists. Run anomaly detection first."
            )
        return row[0]

    def _validate_anomaly_run(self, cur, anomaly_run_id):
        cur.execute(
            """
            SELECT agent_run_id
            FROM agent_runs
            WHERE agent_run_id = %s
              AND agent_name = 'anomaly'
              AND status = 'completed'
            """,
            (anomaly_run_id,),
        )
        row = cur.fetchone()
        if not row:
            raise ValueError(
                "The supplied Anomaly Agent run does not exist or is not completed."
            )
        return row[0]

    def _load_snapshot(self, cur):
        """Find a recent hour represented by enough stations for comparison."""
        cur.execute(
            """
            SELECT bucket_start
            FROM station_hourly_metrics
            WHERE forecast_method = %s
              AND expected_pickups IS NOT NULL
              AND expected_returns IS NOT NULL
            GROUP BY bucket_start
            HAVING COUNT(*) >= %s
            ORDER BY bucket_start DESC
            LIMIT 1
            """,
            (self.baseline_method, self.min_snapshot_stations),
        )
        row = cur.fetchone()
        if row:
            return row[0]

        # Small/partial datasets may not meet the default station threshold.
        cur.execute(
            """
            SELECT bucket_start
            FROM station_hourly_metrics
            WHERE forecast_method = %s
              AND expected_pickups IS NOT NULL
              AND expected_returns IS NOT NULL
            GROUP BY bucket_start
            HAVING COUNT(*) >= 2
            ORDER BY bucket_start DESC
            LIMIT 1
            """,
            (self.baseline_method,),
        )
        row = cur.fetchone()
        if not row:
            raise ValueError(
                "No common timestamp has at least two stations with demand baselines. "
                "Run the Demand Agent and verify forecast coverage."
            )
        return row[0]

    def _load_station_snapshot(self, cur, snapshot_time, anomaly_run_id):
        cur.execute(
            """
            SELECT
                m.metric_id,
                m.station_id,
                m.bucket_start,
                m.pickup_count,
                m.return_count,
                m.net_flow,
                m.expected_pickups,
                m.expected_returns,
                s.latitude,
                s.longitude,

                COALESCE(a.source_signal_count, 0) AS source_signal_count,
                COALESCE(a.target_signal_count, 0) AS target_signal_count,
                COALESCE(a.source_severity_weight, 0) AS source_severity_weight,
                COALESCE(a.target_severity_weight, 0) AS target_severity_weight

            FROM station_hourly_metrics AS m
            JOIN stations AS s
              ON s.station_id = m.station_id

            LEFT JOIN (
                SELECT
                    metric_id,
                    COUNT(*) FILTER (
                        WHERE severity IN ('medium', 'high', 'critical')
                          AND anomaly_type IN ('return_spike', 'pickup_drop')
                    )::INTEGER AS source_signal_count,
                    COUNT(*) FILTER (
                        WHERE severity IN ('medium', 'high', 'critical')
                          AND anomaly_type IN ('pickup_spike', 'return_drop')
                    )::INTEGER AS target_signal_count,
                    COALESCE(MAX(
                        CASE
                            WHEN severity IN ('medium', 'high', 'critical')
                             AND anomaly_type IN ('return_spike', 'pickup_drop')
                            THEN CASE severity
                                WHEN 'critical' THEN 4
                                WHEN 'high' THEN 3
                                WHEN 'medium' THEN 2
                                ELSE 0
                            END
                            ELSE 0
                        END
                    ), 0)::INTEGER AS source_severity_weight,
                    COALESCE(MAX(
                        CASE
                            WHEN severity IN ('medium', 'high', 'critical')
                             AND anomaly_type IN ('pickup_spike', 'return_drop')
                            THEN CASE severity
                                WHEN 'critical' THEN 4
                                WHEN 'high' THEN 3
                                WHEN 'medium' THEN 2
                                ELSE 0
                            END
                            ELSE 0
                        END
                    ), 0)::INTEGER AS target_severity_weight
                FROM station_anomalies
                WHERE agent_run_id = %s
                GROUP BY metric_id
            ) AS a
              ON a.metric_id = m.metric_id

            WHERE m.bucket_start = %s
              AND m.forecast_method = %s
              AND m.expected_pickups IS NOT NULL
              AND m.expected_returns IS NOT NULL
              AND s.latitude IS NOT NULL
              AND s.longitude IS NOT NULL
            """,
            (anomaly_run_id, snapshot_time, self.baseline_method),
        )

        columns = [description[0] for description in cur.description]
        return [dict(zip(columns, row)) for row in cur.fetchall()]

    def _find_candidates(self, station_rows):
        sources: list[dict[str, Any]] = []
        targets: list[dict[str, Any]] = []

        for row in station_rows:
            actual_net_flow = float(
                row["net_flow"]
                if row["net_flow"] is not None
                else (row["return_count"] - row["pickup_count"])
            )
            expected_net_flow = float(row["expected_returns"] - row["expected_pickups"])
            flow_deviation = actual_net_flow - expected_net_flow

            common = {
                **row,
                "latitude": float(row["latitude"]),
                "longitude": float(row["longitude"]),
                "flow_deviation": flow_deviation,
            }

            if (
                flow_deviation >= self.min_flow_pressure
                and row["source_signal_count"] > 0
            ):
                sources.append(
                    {
                        **common,
                        "available_bikes": flow_deviation,
                        "severity_weight": int(row["source_severity_weight"]),
                    }
                )

            elif (
                flow_deviation <= -self.min_flow_pressure
                and row["target_signal_count"] > 0
            ):
                targets.append(
                    {
                        **common,
                        "needed_bikes": abs(flow_deviation),
                        "severity_weight": int(row["target_severity_weight"]),
                    }
                )

        return sources, targets

    def _rank_pairs(self, sources, targets):
        pairs = []
        for source in sources:
            for target in targets:
                if source["station_id"] == target["station_id"]:
                    continue

                distance_km = self._haversine_km(
                    source["latitude"],
                    source["longitude"],
                    target["latitude"],
                    target["longitude"],
                )
                if distance_km > self.max_distance_km:
                    continue

                transferable = min(source["available_bikes"], target["needed_bikes"])
                suggested_bikes = min(
                    int(math.floor(transferable)),
                    self.max_bikes_per_recommendation,
                )
                if suggested_bikes < self.min_bikes_to_move:
                    continue

                pressure_component = min(transferable / 10.0, 1.0)
                severity_component = (
                    source["severity_weight"] + target["severity_weight"]
                ) / 8.0
                proximity_component = max(0.0, 1.0 - distance_km / self.max_distance_km)
                score = round(
                    35 * pressure_component
                    + 40 * severity_component
                    + 25 * proximity_component,
                    2,
                )

                pairs.append(
                    {
                        "source": source,
                        "target": target,
                        "distance_km": round(distance_km, 3),
                        "suggested_bike_count": suggested_bikes,
                        "priority_score": score,
                        "priority": self._priority(score),
                    }
                )

        # Highest-scoring transfer first; only one transfer per station in
        # each snapshot so the same observed surplus/deficit is not allocated
        # multiple times by this first version of the agent.
        pairs.sort(
            key=lambda pair: (
                -pair["priority_score"],
                -pair["suggested_bike_count"],
                pair["distance_km"],
            )
        )
        selected = []
        used_sources = set()
        used_targets = set()

        for pair in pairs:
            source_id = pair["source"]["station_id"]
            target_id = pair["target"]["station_id"]
            if source_id in used_sources or target_id in used_targets:
                continue
            selected.append(pair)
            used_sources.add(source_id)
            used_targets.add(target_id)
            if len(selected) >= self.max_recommendations:
                break

        return pairs, selected

    def run(self, conn, agent_run_id, anomaly_run_id=None) -> dict[str, Any]:
        """Create pending redistribution recommendations in the caller's transaction."""
        if agent_run_id is None:
            raise ValueError("agent_run_id is required")

        with conn.cursor() as cur:
            # Prevent two concurrent recommendation runs from inserting the
            # same pending metric pair at the same time.
            cur.execute("SELECT pg_advisory_xact_lock(721021, 1)")
            self._validate_recommendation_schema(cur)

            total_metrics_query = "SELECT COUNT(*) FROM station_hourly_metrics"
            cur.execute(total_metrics_query)
            total_metrics = cur.fetchone()[0]
            if total_metrics == 0:
                raise ValueError("station_hourly_metrics contains no records")

            if anomaly_run_id is None:
                anomaly_run_id = self._load_latest_anomaly_run(cur)
            else:
                anomaly_run_id = self._validate_anomaly_run(cur, anomaly_run_id)
            snapshot_time = self._load_snapshot(cur)
            station_rows = self._load_station_snapshot(
                cur, snapshot_time, anomaly_run_id
            )
            sources, targets = self._find_candidates(station_rows)
            all_pairs, selected_pairs = self._rank_pairs(sources, targets)

            created = 0
            skipped_existing_pair = 0
            priority_counts = {"low": 0, "medium": 0, "high": 0}
            generated_recommendations = []

            for pair in selected_pairs:
                source = pair["source"]
                target = pair["target"]

                cur.execute(
                    """
                    SELECT 1
                    FROM recommendations
                    WHERE source_metric_id = %s
                      AND target_metric_id = %s
                    LIMIT 1
                    """,
                    (source["metric_id"], target["metric_id"]),
                )
                if cur.fetchone():
                    skipped_existing_pair += 1
                    continue

                evidence = {
                    "snapshot_time_utc": snapshot_time.isoformat(),
                    "time_zone": self.time_zone,
                    "baseline_method": self.baseline_method,
                    "source": {
                        "station_id": source["station_id"],
                        "metric_id": source["metric_id"],
                        "flow_deviation_bikes": round(source["flow_deviation"], 3),
                        "high_or_above_anomaly_count": source["source_signal_count"],
                        "max_anomaly_severity_weight": source["severity_weight"],
                    },
                    "target": {
                        "station_id": target["station_id"],
                        "metric_id": target["metric_id"],
                        "flow_deviation_bikes": round(target["flow_deviation"], 3),
                        "high_or_above_anomaly_count": target["target_signal_count"],
                        "max_anomaly_severity_weight": target["severity_weight"],
                    },
                    "distance_km": pair["distance_km"],
                    "scoring": {
                        "pressure_weight": 0.35,
                        "severity_weight": 0.40,
                        "proximity_weight": 0.25,
                        "priority_score": pair["priority_score"],
                    },
                }
                explanation = (
                    f"Move approximately {pair['suggested_bike_count']} bikes "
                    f"from surplus station {source['station_id']} to deficit "
                    f"station {target['station_id']} ({pair['distance_km']:.2f} km). "
                    "The source and target both have medium-or-higher anomaly "
                    "signals, and their observed net flows differ from historical expectations."
                )

                cur.execute(
                    """
                    INSERT INTO recommendations (
                        source_station_id,
                        target_station_id,
                        source_metric_id,
                        target_metric_id,
                        priority_score,
                        priority,
                        suggested_bike_count,
                        explanation,
                        evidence,
                        status,
                        agent_run_id
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending', %s)
                    RETURNING recommendation_id
                    """,
                    (
                        source["station_id"],
                        target["station_id"],
                        source["metric_id"],
                        target["metric_id"],
                        pair["priority_score"],
                        pair["priority"],
                        pair["suggested_bike_count"],
                        explanation,
                        Json(evidence),
                        agent_run_id,
                    ),
                )
                recommendation_id = cur.fetchone()[0]
                created += 1
                priority_counts[pair["priority"]] += 1

                generated_recommendations.append(
                    {
                        "recommendation_id": recommendation_id,
                        "source_station_id": source["station_id"],
                        "target_station_id": target["station_id"],
                        "suggested_bike_count": pair["suggested_bike_count"],
                        "priority": pair["priority"],
                        "priority_score": pair["priority_score"],
                        "distance_km": pair["distance_km"],
                        "explanation": explanation,
                        "evidence": evidence,
                        "status": "pending",
                    }
                )

        return {
            "agent_name": "recommendation",
            "total_metrics": total_metrics,
            "snapshot_time": snapshot_time,
            "input_window_start": snapshot_time,
            "input_window_end": snapshot_time,
            "time_zone": self.time_zone,
            "baseline_method": self.baseline_method,
            "anomaly_run_id": str(anomaly_run_id),
            "stations_in_snapshot": len(station_rows),
            "source_candidates": len(sources),
            "target_candidates": len(targets),
            "geographic_candidate_pairs": len(all_pairs),
            "recommendations_created": created,
            "recommendations_skipped_existing_pending": skipped_existing_pair,
            "priority_counts": priority_counts,
            "max_distance_km": self.max_distance_km,
            "min_bikes_to_move": self.min_bikes_to_move,
            "max_bikes_per_recommendation": self.max_bikes_per_recommendation,
            "generated_recommendations": generated_recommendations,
        }
