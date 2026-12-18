"""Unit tests for strict Avito keyword matching in MarketScanner."""

from brph.agents.market_scanner import _matches_keywords


def test_matches_keywords_rejects_unrelated_recommendations() -> None:
    kws = ["майка Nike Aeroswift"]
    assert _matches_keywords("Майка Nike AeroSwift фиолетовая", kws) is True
    assert _matches_keywords("Майки беговые Nike AeroSwift черные", kws) is True
    assert _matches_keywords("Nike Dunk Low Chicago Bulls 42EU оригинал", kws) is False
    assert _matches_keywords("Штаны Nike aeroswift спортивные", kws) is False
    assert _matches_keywords("Шорты-разлетайки беговые Nike AeroSwift", kws) is False
