from __future__ import annotations

from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DOCUMENTATION_ROOT = REPOSITORY_ROOT / "docs"


def test_documentation_system_has_required_navigation_and_governance_documents() -> None:
    required_documents = {
        "README.md",
        "DOCUMENTATION_GOVERNANCE_v1.0.md",
        "architecture/README.md",
        "api/README.md",
        "contracts/README.md",
        "contracts/market-provider-v1.md",
        "contracts/ranking-contract-v1.md",
        "contracts/exchange-adapter-v1.md",
        "adr/README.md",
        "adr/TEMPLATE.md",
        "adr/0001-event-driven-server-authority.md",
        "adr/0002-postgresql-truth-redis-cache-projections.md",
        "adr/0003-score-engine-ranking-separation.md",
        "adr/0004-simulation-live-execution-separation.md",
        "runbooks/README.md",
        "runbooks/developer-workflow.md",
    }

    missing = sorted(path for path in required_documents if not (DOCUMENTATION_ROOT / path).is_file())

    assert missing == []


def test_documentation_governance_covers_required_change_boundaries() -> None:
    governance = (DOCUMENTATION_ROOT / "DOCUMENTATION_GOVERNANCE_v1.0.md").read_text()
    architecture_index = (DOCUMENTATION_ROOT / "architecture/README.md").read_text()
    contract_registry = (DOCUMENTATION_ROOT / "contracts/README.md").read_text()

    for required_term in ("API changes", "Immutable event changes", "Database changes"):
        assert required_term in governance

    for required_domain in ("Game Domain", "Market Domain", "Ranking Domain", "Trading Domain"):
        assert required_domain in architecture_index

    for required_contract in ("Market Provider", "Ranking Contract", "Exchange Adapter"):
        assert required_contract in contract_registry
