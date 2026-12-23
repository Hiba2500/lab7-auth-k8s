"""Publication d'evenements Kafka pour le service Auth.

Regles du contrat de l'equipe : l'evenement est publie APRES l'enregistrement
en base, et une panne de Kafka ne fait jamais echouer l'operation metier.
"""
import json
import logging
import os
import uuid
from datetime import datetime, timezone

log = logging.getLogger("auth.events")

ENABLED = os.getenv("KAFKA_ENABLED", "false").lower() == "true"
BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP", "localhost:9092")
TOPIC = os.getenv("KAFKA_TOPIC_AUTH", "auth.events")

_producer = None


def _get_producer():
    global _producer
    if _producer is None:
        from confluent_kafka import Producer
        _producer = Producer({
            "bootstrap.servers": BOOTSTRAP,
            "socket.timeout.ms": 2000,
            "message.timeout.ms": 3000,
        })
    return _producer


def build_envelope(event_type, data):
    return {
        "eventId": str(uuid.uuid4()),
        "eventType": event_type,
        "version": 1,
        "occurredAt": datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z"),
        "source": "auth",
        "data": data,
    }


def _report(err, msg):
    if err is not None:
        log.warning("Kafka: evenement non livre: %s", err)
    else:
        log.info("Kafka: evenement livre (%s, partition %s, offset %s)",
                 msg.topic(), msg.partition(), msg.offset())


def publish_user_registered(user):
    """Publie UserRegistered ; ne leve jamais d'exception."""
    if not ENABLED:
        return
    try:
        envelope = build_envelope("UserRegistered", {
            "userId": user.id,
            "email": user.email,
            "name": user.name,
            "role": user.role,
        })
        producer = _get_producer()
        producer.produce(
            TOPIC,
            key=user.id.encode(),
            value=json.dumps(envelope).encode(),
            on_delivery=_report,
        )
        producer.flush(2)
    except Exception as exc:
        log.warning("Kafka indisponible, evenement ignore: %s", exc)
