from kafka_integration.events import create_event
from kafka_integration.producer import BikeFlowProducer


def publish_agent_result(topic, event_type, result):
    # Creates an event from the agent execution result
    event = create_event(
        event_type=event_type,
        agent_name=result["agent_name"],
        agent_run_id=result["agent_run_id"],
        payload=result
    )

    # Establishes the producer connection
    producer = BikeFlowProducer()

    try:
        # Publishes the agent execution result
        metadata = producer.publish(
            topic=topic,
            message=event,
            key=result["agent_run_id"]
        )

        return metadata

    finally:
        # Closes the producer connection
        producer.close()