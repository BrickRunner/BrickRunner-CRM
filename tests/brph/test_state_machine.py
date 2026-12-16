"""Unit tests for BRPH ProductStatus state machine."""

import pytest

from brph.core.state_machine import (
    InvalidStateTransitionError,
    ProductStatus,
    can_transition,
    transition_status,
)


def test_happy_path_lifecycle() -> None:
    path = [
        ProductStatus.DISCOVERED,
        ProductStatus.NORMALIZED,
        ProductStatus.DUPLICATE_CHECKED,
        ProductStatus.SUPPLIER_SEARCH,
        ProductStatus.SUPPLIER_FOUND,
        ProductStatus.MATCHING,
        ProductStatus.MATCHED,
        ProductStatus.SUPPLIER_VERIFICATION,
        ProductStatus.COST_CALCULATION,
        ProductStatus.EVALUATION,
        ProductStatus.APPROVED,
        ProductStatus.COMPLIANCE_CHECK,
        ProductStatus.CREATIVE_PROCESSING,
        ProductStatus.LISTING_READY,
        ProductStatus.PUBLISHING,
        ProductStatus.PUBLISHED,
        ProductStatus.ARCHIVED,
    ]
    current = path[0]
    for nxt in path[1:]:
        current = transition_status(current, nxt)
    assert current == ProductStatus.ARCHIVED


def test_cannot_publish_without_compliance() -> None:
    assert not can_transition(ProductStatus.APPROVED, ProductStatus.PUBLISHING)
    assert not can_transition(
        ProductStatus.COMPLIANCE_FAILED, ProductStatus.PUBLISHING
    )
    with pytest.raises(InvalidStateTransitionError):
        transition_status(ProductStatus.DISCOVERED, ProductStatus.PUBLISHED)
