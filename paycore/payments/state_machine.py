from paycore.models.entities import PaymentStatus

TRANSITIONS: dict[str, set[str]] = {
    PaymentStatus.CREATED.value: {PaymentStatus.REQUIRES_CONFIRMATION.value, PaymentStatus.CANCELED.value},
    PaymentStatus.REQUIRES_CONFIRMATION.value: {
        PaymentStatus.AUTHORIZED.value, PaymentStatus.CAPTURED.value,
        PaymentStatus.FAILED.value, PaymentStatus.CANCELED.value,
    },
    PaymentStatus.AUTHORIZED.value: {
        PaymentStatus.CAPTURED.value, PaymentStatus.CANCELED.value,
    },
    PaymentStatus.CAPTURED.value: {
        PaymentStatus.PARTIALLY_REFUNDED.value, PaymentStatus.REFUNDED.value,
    },
    PaymentStatus.PARTIALLY_REFUNDED.value: {
        PaymentStatus.PARTIALLY_REFUNDED.value, PaymentStatus.REFUNDED.value,
    },
    PaymentStatus.REFUNDED.value: set(),
    PaymentStatus.FAILED.value: set(),
    PaymentStatus.CANCELED.value: set(),
}

class InvalidPaymentTransition(Exception):
    pass

def transition(payment, target: str) -> None:
    current = payment.status.value if hasattr(payment.status, "value") else payment.status
    if target not in TRANSITIONS.get(current, set()):
        raise InvalidPaymentTransition(f"Cannot transition payment from {current} to {target}")
    payment.status = target
    payment.version += 1
