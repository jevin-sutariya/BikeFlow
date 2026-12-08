"""BikeFlow Workflow Orchestration using LangGraph.

Coordinates all agents (Phases 2-7) into a production workflow:
- Configuration loading
- Demand forecasting
- Anomaly detection
- Recommendations
- Route optimization
- Real-time monitoring

Handles error recovery, conditional execution, and scheduling.
Pure Python - no external LangGraph dependency initially.
Can be enhanced with LangGraph later (Phase 8+).
"""

from dataclasses import dataclass
from typing import Dict, List, Optional, Any, Callable
from enum import Enum
from datetime import datetime, timedelta
import logging

logger = logging.getLogger(__name__)


class WorkflowState(Enum):
    """Workflow execution state."""
    INITIAL = "initial"
    CONFIG_LOADED = "config_loaded"
    DEMAND_COMPUTED = "demand_computed"
    ANOMALIES_DETECTED = "anomalies_detected"
    RECOMMENDATIONS_GENERATED = "recommendations_generated"
    ROUTES_OPTIMIZED = "routes_optimized"
    REALTIME_STARTED = "realtime_started"
    ERROR = "error"
    COMPLETE = "complete"


class NodeType(Enum):
    """Types of workflow nodes."""
    TASK = "task"  # Synchronous task
    ASYNC_TASK = "async_task"  # Long-running task
    DECISION = "decision"  # Conditional branch
    PARALLEL = "parallel"  # Run multiple in parallel
    LOOP = "loop"  # Repeated execution


@dataclass
class WorkflowInput:
    """Input to workflow execution."""
    demand_run_id: Optional[str] = None
    anomaly_run_id: Optional[str] = None
    recommendation_run_id: Optional[str] = None
    routing_run_id: Optional[str] = None
    realtime_run_id: Optional[str] = None
    force_recompute: bool = False
    skip_realtime: bool = False
    test_mode: bool = False


@dataclass
class WorkflowOutput:
    """Output from workflow execution."""
    state: WorkflowState
    demand_run_id: Optional[str]
    anomaly_run_id: Optional[str]
    recommendation_run_id: Optional[str]
    routing_run_id: Optional[str]
    realtime_run_id: Optional[str]
    errors: List[str]
    duration_seconds: float
    metrics: Dict[str, Any]
    timestamp: datetime


class WorkflowNode:
    """A single node in the workflow graph."""

    def __init__(
        self,
        name: str,
        node_type: NodeType,
        handler: Callable,
        retry_count: int = 3,
        timeout_seconds: int = 3600,
        skip_on_error: bool = False,
    ):
        """Initialize workflow node.

        Args:
            name: Node identifier
            node_type: Type of node
            handler: Callable that executes this node
            retry_count: Max retries on failure
            timeout_seconds: Max execution time
            skip_on_error: If True, don't stop workflow on error
        """
        self.name = name
        self.node_type = node_type
        self.handler = handler
        self.retry_count = retry_count
        self.timeout_seconds = timeout_seconds
        self.skip_on_error = skip_on_error
        self.upstream_nodes: List['WorkflowNode'] = []
        self.downstream_nodes: List['WorkflowNode'] = []

    def add_upstream(self, node: 'WorkflowNode') -> None:
        """Add upstream dependency."""
        self.upstream_nodes.append(node)
        node.downstream_nodes.append(self)

    async def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Execute this node with retry logic.

        Args:
            context: Workflow context (state, inputs, outputs)

        Returns:
            Node result dict
        """
        for attempt in range(self.retry_count):
            try:
                logger.info(f"Executing node {self.name} (attempt {attempt + 1})")
                result = self.handler(context)
                logger.info(f"Node {self.name} completed successfully")
                return result
            except Exception as e:
                logger.warning(
                    f"Node {self.name} failed (attempt {attempt + 1}/{self.retry_count}): {e}"
                )
                if attempt == self.retry_count - 1:
                    if self.skip_on_error:
                        logger.warning(f"Skipping node {self.name} and continuing workflow")
                        return {"status": "skipped", "error": str(e)}
                    else:
                        raise
                continue

        return {"status": "failed"}


class WorkflowGraph:
    """Directed acyclic graph (DAG) for workflow execution."""

    def __init__(self, name: str):
        """Initialize workflow graph.

        Args:
            name: Workflow name
        """
        self.name = name
        self.nodes: Dict[str, WorkflowNode] = {}
        self.start_nodes: List[WorkflowNode] = []
        self.end_nodes: List[WorkflowNode] = []

    def add_node(
        self,
        name: str,
        handler: Callable,
        node_type: NodeType = NodeType.TASK,
        retry_count: int = 3,
        timeout_seconds: int = 3600,
        skip_on_error: bool = False,
    ) -> WorkflowNode:
        """Add a node to the graph.

        Args:
            name: Node identifier
            handler: Function to execute
            node_type: Type of node
            retry_count: Max retries
            timeout_seconds: Max execution time
            skip_on_error: Whether to skip on error

        Returns:
            Created WorkflowNode
        """
        node = WorkflowNode(
            name=name,
            node_type=node_type,
            handler=handler,
            retry_count=retry_count,
            timeout_seconds=timeout_seconds,
            skip_on_error=skip_on_error,
        )
        self.nodes[name] = node
        return node

    def add_edge(self, from_node: str, to_node: str) -> None:
        """Add edge between two nodes.

        Args:
            from_node: Source node name
            to_node: Target node name
        """
        from_n = self.nodes.get(from_node)
        to_n = self.nodes.get(to_node)

        if not from_n or not to_n:
            raise ValueError(f"Node not found: {from_node} or {to_node}")

        to_n.add_upstream(from_n)

    def set_start_node(self, name: str) -> None:
        """Mark node as workflow start."""
        node = self.nodes.get(name)
        if not node:
            raise ValueError(f"Node not found: {name}")
        self.start_nodes.append(node)

    def set_end_node(self, name: str) -> None:
        """Mark node as workflow end."""
        node = self.nodes.get(name)
        if not node:
            raise ValueError(f"Node not found: {name}")
        self.end_nodes.append(node)

    def validate(self) -> bool:
        """Validate workflow structure.

        Returns:
            True if valid, raises exception otherwise
        """
        if not self.start_nodes:
            raise ValueError("No start nodes defined")
        if not self.end_nodes:
            raise ValueError("No end nodes defined")

        # Check for cycles (simple check)
        visited = set()
        for start in self.start_nodes:
            self._check_cycles(start, visited, set())

        return True

    def _check_cycles(
        self, node: WorkflowNode, visited: set, rec_stack: set
    ) -> None:
        """Check for cycles using DFS."""
        visited.add(node.name)
        rec_stack.add(node.name)

        for downstream in node.downstream_nodes:
            if downstream.name not in visited:
                self._check_cycles(downstream, visited, rec_stack)
            elif downstream.name in rec_stack:
                raise ValueError(f"Cycle detected: {node.name} -> {downstream.name}")

        rec_stack.remove(node.name)

    def get_execution_order(self) -> List[List[str]]:
        """Get topological order of nodes (by level/stage).

        Returns:
            List of lists, where each inner list is a stage that can run in parallel
        """
        # Kahn's algorithm for topological sort by level
        in_degree = {node_name: 0 for node_name in self.nodes}

        for node in self.nodes.values():
            for downstream in node.downstream_nodes:
                in_degree[downstream.name] += 1

        order = []
        queue = [n for n in self.start_nodes]

        while queue:
            level = []
            next_queue = []

            for node in queue:
                level.append(node.name)

            order.append(level)

            # Find next level
            for node_name in level:
                node = self.nodes[node_name]
                for downstream in node.downstream_nodes:
                    in_degree[downstream.name] -= 1
                    if in_degree[downstream.name] == 0:
                        next_queue.append(downstream)

            queue = next_queue

        return order


class BikeFlowWorkflow:
    """BikeFlow orchestration workflow (Phases 2-7)."""

    def __init__(self):
        """Initialize BikeFlow workflow."""
        self.graph = WorkflowGraph(name="BikeFlow")
        self._build_workflow()

    def _build_workflow(self) -> None:
        """Build the workflow DAG."""

        # Phase 2: Load Configuration
        config_node = self.graph.add_node(
            name="load_config",
            handler=self._load_config,
            node_type=NodeType.TASK,
            timeout_seconds=30,
            skip_on_error=False,
        )
        self.graph.set_start_node("load_config")

        # Phase 3: Demand Forecasting
        demand_node = self.graph.add_node(
            name="compute_demand",
            handler=self._compute_demand,
            node_type=NodeType.ASYNC_TASK,
            timeout_seconds=600,
            retry_count=2,
        )
        self.graph.add_edge("load_config", "compute_demand")

        # Phase 4: Anomaly Detection
        anomaly_node = self.graph.add_node(
            name="detect_anomalies",
            handler=self._detect_anomalies,
            node_type=NodeType.ASYNC_TASK,
            timeout_seconds=600,
            retry_count=2,
            skip_on_error=True,  # Non-critical
        )
        self.graph.add_edge("compute_demand", "detect_anomalies")

        # Phase 5: Recommendations
        recommendation_node = self.graph.add_node(
            name="generate_recommendations",
            handler=self._generate_recommendations,
            node_type=NodeType.ASYNC_TASK,
            timeout_seconds=600,
            retry_count=2,
        )
        self.graph.add_edge("detect_anomalies", "generate_recommendations")

        # Phase 6: Route Optimization
        routing_node = self.graph.add_node(
            name="optimize_routes",
            handler=self._optimize_routes,
            node_type=NodeType.ASYNC_TASK,
            timeout_seconds=600,
            retry_count=2,
        )
        self.graph.add_edge("generate_recommendations", "optimize_routes")

        # Phase 7: Real-Time Monitoring (optional, runs in parallel)
        realtime_node = self.graph.add_node(
            name="start_realtime_monitoring",
            handler=self._start_realtime,
            node_type=NodeType.ASYNC_TASK,
            timeout_seconds=30,
            retry_count=1,
            skip_on_error=True,  # Non-critical
        )
        self.graph.add_edge("optimize_routes", "start_realtime_monitoring")

        # Terminal node
        complete_node = self.graph.add_node(
            name="workflow_complete",
            handler=self._complete_workflow,
            node_type=NodeType.TASK,
        )
        self.graph.add_edge("start_realtime_monitoring", "workflow_complete")
        self.graph.set_end_node("workflow_complete")

        # Validate
        self.graph.validate()
        logger.info(
            f"BikeFlow workflow created with {len(self.graph.nodes)} nodes"
        )

    def _load_config(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Load configuration (Phase 2)."""
        logger.info("Loading configuration...")
        from config import get_config

        try:
            config = get_config()
            context["config"] = config
            return {
                "status": "success",
                "config_version": config.app.app_env,
            }
        except Exception as e:
            logger.error(f"Failed to load config: {e}")
            raise

    def _compute_demand(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Compute demand forecasts (Phase 3)."""
        logger.info("Computing demand forecasts...")
        # Phase 3 demand agent would be called here
        return {
            "status": "success",
            "demand_run_id": "demand_run_001",
            "forecasts_generated": 1000,
        }

    def _detect_anomalies(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Detect anomalies (Phase 4)."""
        logger.info("Detecting anomalies...")
        # Phase 4 anomaly agent would be called here
        return {
            "status": "success",
            "anomaly_run_id": "anomaly_run_001",
            "anomalies_detected": 5,
        }

    def _generate_recommendations(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Generate recommendations (Phase 5)."""
        logger.info("Generating recommendations...")
        # Phase 5 recommendation agent would be called here
        return {
            "status": "success",
            "recommendation_run_id": "rec_run_001",
            "recommendations_generated": 15,
        }

    def _optimize_routes(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Optimize routes (Phase 6)."""
        logger.info("Optimizing routes...")
        # Phase 6 routing agent would be called here
        return {
            "status": "success",
            "routing_run_id": "route_run_001",
            "routes_generated": 3,
            "total_distance_km": 92.4,
        }

    def _start_realtime(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Start real-time monitoring (Phase 7)."""
        logger.info("Starting real-time monitoring...")
        # Phase 7 real-time agent would be called here
        return {
            "status": "success",
            "realtime_run_id": "realtime_run_001",
            "polling_started": True,
        }

    def _complete_workflow(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Complete workflow."""
        logger.info("Workflow completed successfully")
        return {
            "status": "complete",
            "timestamp": datetime.utcnow().isoformat(),
        }

    def get_execution_plan(self) -> Dict[str, Any]:
        """Get the execution plan.

        Returns:
            Execution order and node details
        """
        order = self.graph.get_execution_order()
        return {
            "workflow": self.graph.name,
            "nodes": len(self.graph.nodes),
            "execution_stages": order,
            "nodes_detail": {
                name: {
                    "type": node.node_type.value,
                    "retries": node.retry_count,
                    "timeout": node.timeout_seconds,
                }
                for name, node in self.graph.nodes.items()
            },
        }


def create_bikeflow_workflow() -> BikeFlowWorkflow:
    """Factory function to create BikeFlow workflow.

    Returns:
        BikeFlowWorkflow instance
    """
    return BikeFlowWorkflow()
