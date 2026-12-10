"""경로 — Agent 가 읽어도 되는 곳만 여기서 정한다. 정답(simulator/eval, simulator/generator)은 넣지 않는다."""
from pathlib import Path

AGENT_DIR = Path(__file__).resolve().parents[1]
ROOT = AGENT_DIR.parent
SIM = ROOT / "simulator"

CODE_DIR = SIM / "sample_system"
DOCS_DIR = SIM / "docs_ops"
DB_PATH = SIM / "data" / "db" / "photo_ops.sqlite"
SPLUNK_DIR = SIM / "data" / "splunk"
ALARM_MASTER = SIM / "data" / "alarm_master.csv"
SKILLS_DIR = AGENT_DIR / "skills"
PROMPTS_DIR = AGENT_DIR / "pht_agent" / "prompts"

# 파일 Tool 이 읽을 수 있는 폴더 (이 밖은 거부)
READABLE_DIRS = (CODE_DIR, DOCS_DIR)


def is_readable(p: Path) -> bool:
    p = p.resolve()
    return any(p == d or d in p.parents for d in READABLE_DIRS)


def rel(p: Path) -> str:
    """사람이 읽는 경로 (simulator 기준)."""
    try:
        return p.resolve().relative_to(SIM).as_posix()
    except ValueError:
        return p.name
