"""Unit tests for strict Avito keyword matching in MarketScanner."""

from brph.agents.market_scanner import _matches_keywords


def test_matches_keywords_rejects_unrelated_recommendations() -> None:
    kws = ["майка Nike Aeroswift"]
    assert _matches_keywords("Майка Nike AeroSwift фиолетовая", kws) is True
    assert _matches_keywords("Майки беговые Nike AeroSwift черные", kws) is True
    assert _matches_keywords("Nike Dunk Low Chicago Bulls 42EU оригинал", kws) is False
    assert _matches_keywords("Штаны Nike aeroswift спортивные", kws) is False
    assert _matches_keywords("Шорты-разлетайки беговые Nike AeroSwift", kws) is False


def test_matches_garment_type_filters_wrong_categories() -> None:
    from brph.agents.china_finder import _matches_garment_type

    assert _matches_garment_type("Майка Nike AeroSwift фиолетовая", "Nike耐克AeroSwift 跑步背心") is True
    assert _matches_garment_type("Майка Nike AeroSwift фиолетовая", "春秋休闲运动长裤男子") is False
    assert _matches_garment_type("Майка Nike AeroSwift фиолетовая", "防晒衣外套连帽男") is False
