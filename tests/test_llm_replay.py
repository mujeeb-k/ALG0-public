"""Step 6: the committed first LLM desk run replays byte-identically offline (no API, cache rebuilt from meta)."""
from pathlib import Path

from lab.desk import run_desk
from lab.harness import LLMPolicy, seed_cache_from_meta
from .conftest import needs_tapes

pytestmark = needs_tapes

TRAJ = Path(__file__).parent.parent / "trajectories"


class NoNetwork:
    @property
    def messages(self):
        raise AssertionError("network used during replay")


def test_first_llm_run_replays_byte_identically(tmp_path):
    metas = sorted(TRAJ.glob("O*__llm__run0.meta.jsonl"))
    assert len(metas) == 3
    cache = tmp_path / "cache"
    assert seed_cache_from_meta(metas, cache) == 64
    rows = run_desk(lambda: LLMPolicy(cache_dir=cache, replay=True, client=NoNetwork()), tmp_path / "out")
    for r in rows:
        assert r["supervisor_error"] is None
        a = (TRAJ / r["trajectory"]).read_bytes().split(b"\n", 1)[1]
        b = (tmp_path / "out" / r["trajectory"]).read_bytes().split(b"\n", 1)[1]
        assert a == b, r["trajectory"]
