from app.agents.compliance import Compliance


def test_compliance_ok():
    c = Compliance({})
    r = c.run({"scriptwriter": {"script": {"full_text": "decouvre la tech"}}, "seo": {"seo": {"title": "t", "description": "d"}}})
    assert r["passed"] is True


def test_compliance_usurpation():
    c = Compliance({})
    r = c.run({"scriptwriter": {"script": {"full_text": "interview exclusive elon musk"}}, "seo": {"seo": {"title": "t", "description": "d"}}})
    assert r["passed"] is False
