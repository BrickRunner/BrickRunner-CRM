"""Product lifecycle state machine for BRPH (Section 6.1)."""

from __future__ import annotations

from enum import Enum


class ProductStatus(str, Enum):
    """Strict product pipeline states."""

    DISCOVERED = "DISCOVERED"
    NORMALIZED = "NORMALIZED"
    DUPLICATE_CHECKED = "DUPLICATE_CHECKED"
    SUPPLIER_SEARCH = "SUPPLIER_SEARCH"
    SUPPLIER_FOUND = "SUPPLIER_FOUND"
    MATCHING = "MATCHING"
    MATCHED = "MATCHED"
    SUPPLIER_VERIFICATION = "SUPPLIER_VERIFICATION"
    COST_CALCULATION = "COST_CALCULATION"
    EVALUATION = "EVALUATION"
    APPROVED = "APPROVED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    REJECTED = "REJECTED"
    COMPLIANCE_CHECK = "COMPLIANCE_CHECK"
    COMPLIANCE_FAILED = "COMPLIANCE_FAILED"
    CREATIVE_PROCESSING = "CREATIVE_PROCESSING"
    LISTING_READY = "LISTING_READY"
    PUBLISHING = "PUBLISHING"
    PUBLISHED = "PUBLISHED"
    PUBLICATION_FAILED = "PUBLICATION_FAILED"
    ARCHIVED = "ARCHIVED"


class InvalidStateTransitionError(ValueError):
    """Raised when attempting an illegal product state transition."""


ALLOWED_TRANSITIONS: dict[ProductStatus, frozenset[ProductStatus]] = {
    ProductStatus.DISCOVERED: frozenset(
        {ProductStatus.NORMALIZED, ProductStatus.REJECTED, ProductStatus.ARCHIVED}
    ),
    ProductStatus.NORMALIZED: frozenset(
        {ProductStatus.DUPLICATE_CHECKED, ProductStatus.REJECTED, ProductStatus.ARCHIVED}
    ),
    ProductStatus.DUPLICATE_CHECKED: frozenset(
        {ProductStatus.SUPPLIER_SEARCH, ProductStatus.REJECTED, ProductStatus.ARCHIVED}
    ),
    ProductStatus.SUPPLIER_SEARCH: frozenset(
        {ProductStatus.SUPPLIER_FOUND, ProductStatus.REJECTED, ProductStatus.ARCHIVED}
    ),
    ProductStatus.SUPPLIER_FOUND: frozenset(
        {ProductStatus.MATCHING, ProductStatus.REJECTED, ProductStatus.ARCHIVED}
    ),
    ProductStatus.MATCHING: frozenset(
        {ProductStatus.MATCHED, ProductStatus.REVIEW_REQUIRED, ProductStatus.REJECTED}
    ),
    ProductStatus.MATCHED: frozenset(
        {ProductStatus.SUPPLIER_VERIFICATION, ProductStatus.REJECTED}
    ),
    ProductStatus.SUPPLIER_VERIFICATION: frozenset(
        {
            ProductStatus.COST_CALCULATION,
            ProductStatus.REVIEW_REQUIRED,
            ProductStatus.REJECTED,
        }
    ),
    ProductStatus.COST_CALCULATION: frozenset(
        {ProductStatus.EVALUATION, ProductStatus.REJECTED}
    ),
    ProductStatus.EVALUATION: frozenset(
        {
            ProductStatus.APPROVED,
            ProductStatus.REVIEW_REQUIRED,
            ProductStatus.REJECTED,
        }
    ),
    ProductStatus.REVIEW_REQUIRED: frozenset(
        {
            ProductStatus.APPROVED,
            ProductStatus.COMPLIANCE_CHECK,
            ProductStatus.REJECTED,
            ProductStatus.ARCHIVED,
        }
    ),
    ProductStatus.APPROVED: frozenset(
        {ProductStatus.COMPLIANCE_CHECK, ProductStatus.ARCHIVED}
    ),
    ProductStatus.COMPLIANCE_CHECK: frozenset(
        {
            ProductStatus.CREATIVE_PROCESSING,
            ProductStatus.COMPLIANCE_FAILED,
            ProductStatus.REVIEW_REQUIRED,
        }
    ),
    ProductStatus.COMPLIANCE_FAILED: frozenset(
        {ProductStatus.REVIEW_REQUIRED, ProductStatus.REJECTED, ProductStatus.ARCHIVED}
    ),
    ProductStatus.CREATIVE_PROCESSING: frozenset(
        {ProductStatus.LISTING_READY, ProductStatus.REVIEW_REQUIRED}
    ),
    ProductStatus.LISTING_READY: frozenset(
        {ProductStatus.PUBLISHING, ProductStatus.ARCHIVED}
    ),
    ProductStatus.PUBLISHING: frozenset(
        {ProductStatus.PUBLISHED, ProductStatus.PUBLICATION_FAILED}
    ),
    ProductStatus.PUBLICATION_FAILED: frozenset(
        {ProductStatus.PUBLISHING, ProductStatus.REVIEW_REQUIRED, ProductStatus.ARCHIVED}
    ),
    ProductStatus.PUBLISHED: frozenset({ProductStatus.ARCHIVED}),
    ProductStatus.REJECTED: frozenset({ProductStatus.ARCHIVED}),
    ProductStatus.ARCHIVED: frozenset(),
}


def can_transition(current: ProductStatus, target: ProductStatus) -> bool:
    """Return True if transitioning from current to target is permitted."""
    return target in ALLOWED_TRANSITIONS.get(current, frozenset())


def transition_status(current: ProductStatus, target: ProductStatus) -> ProductStatus:
    """Validate and perform a state transition, raising on illegal jumps."""
    if not can_transition(current, target):
        raise InvalidStateTransitionError(
            f"Transition {current.value} -> {target.value} is not allowed"
        )
    return target
