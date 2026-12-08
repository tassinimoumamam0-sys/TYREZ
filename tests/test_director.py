from app.agents.base import Agent
from app.agents.director import Director


class GoodAgent(Agent):
    name = "good"
    def run(self, payload):
        return {"value": 42}


class BadAgent(Agent):
    name = "bad"
    def run(self, payload):
        return {"value": 0}
    def validate(self, result):
        return False, "toujours faux"


def test_director_success():
    d = Director({})
    d.register("step1", GoodAgent({}))
    out = d.run_pipeline({"x": 1})
    assert out["step1"]["value"] == 42


def test_director_fail_after_2():
    d = Director({})
    d.register("stepbad", BadAgent({}))
    try:
        d.run_pipeline({"x": 1})
        assert False, "should raise"
    except RuntimeError as e:
        assert "2 itérations" in str(e)
