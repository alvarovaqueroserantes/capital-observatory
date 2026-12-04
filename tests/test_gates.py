import pytest

from observatory import gates

REGISTRY_ROW = (
    "F28", "GLEIF LEI", "research", "https://www.gleif.org", "Official API",
    "open data storage", "display with attribution", "open data redistribution",
    "no schedule", "legal-entity identity only", {},
    0, 0, 0,
)


class FakeResult:
    def __init__(self, rows=(), row=None):
        self._rows = rows
        self._row = row

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._row


class FakeConnection:
    def __init__(self, registry=REGISTRY_ROW, decisions=(), summary=(), insert_row=(9,)):
        self.registry = registry
        self.decisions = list(decisions)
        self.summary = list(summary)
        self.insert_row = insert_row
        self.executed = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, params=None):
        self.executed.append((query, params))
        text = query.strip()
        if text.startswith("SELECT r.source_id, r.name"):
            return FakeResult(row=self.registry)
        if text.startswith("SELECT DISTINCT ON (gate)"):
            return FakeResult(rows=self.decisions)
        if text.startswith("INSERT INTO source_gate_decision"):
            return FakeResult(row=self.insert_row)
        if text.startswith("SELECT r.source_id, r.state"):
            return FakeResult(rows=self.summary)
        return FakeResult()


def test_source_readiness_reports_open_gates_and_not_ready(monkeypatch):
    decisions = [("G1", "pass", "https://terms", "operator", "2026-10-05T00:00:00Z")]
    conn = FakeConnection(decisions=decisions)
    monkeypatch.setattr(gates, "connect", lambda: conn)
    view = gates.source_readiness("F28")

    assert view["gates"]["G1"]["status"] == "pass"
    assert view["gates"]["G1"]["evidence"] == "https://terms"
    assert view["gates"]["G2"]["status"] == "pending"
    assert set(view["open_gates"]) == {"G2", "G3", "G4", "G5", "G6"}
    assert view["ready_for_activation"] is False
    assert view["rights_redistribution"] == "open data redistribution"


def test_source_readiness_is_ready_when_all_gates_pass(monkeypatch):
    decisions = [(gate, "pass", "ev", "operator", "2026-10-05T00:00:00Z") for gate in gates.GATES]
    monkeypatch.setattr(gates, "connect", lambda: FakeConnection(decisions=decisions))
    view = gates.source_readiness("F28")
    assert view["open_gates"] == []
    assert view["ready_for_activation"] is True


def test_source_readiness_rejects_unknown_shape():
    with pytest.raises(gates.GateError, match="source_id"):
        gates.source_readiness("F3")


def test_record_gate_decision_validates_and_inserts(monkeypatch):
    conn = FakeConnection()
    monkeypatch.setattr(gates, "connect", lambda: conn)
    assert gates.record_gate_decision("F28", "G1", "pass", "https://terms", "operator") == 9
    query, params = conn.executed[0]
    assert "INSERT INTO source_gate_decision" in query
    assert params == ("F28", "G1", "pass", "https://terms", "operator")

    with pytest.raises(gates.GateError, match="gate"):
        gates.record_gate_decision("F28", "G7", "pass", "e", "r")
    with pytest.raises(gates.GateError, match="status"):
        gates.record_gate_decision("F28", "G1", "maybe", "e", "r")
    with pytest.raises(gates.GateError, match="evidence"):
        gates.record_gate_decision("F28", "G1", "pass", "  ", "r")
    with pytest.raises(gates.GateError, match="reviewer"):
        gates.record_gate_decision("F28", "G1", "pass", "e", " ")


def test_activate_source_requires_all_gates_pass(monkeypatch):
    decisions = [("G1", "pass", "e", "operator", "t")]
    monkeypatch.setattr(gates, "connect", lambda: FakeConnection(decisions=decisions))
    with pytest.raises(gates.GateError, match="open gates"):
        gates.activate_source("F28", "operator")


def test_activate_source_enables_when_all_gates_pass(monkeypatch):
    decisions = [(gate, "pass", "e", "operator", "t") for gate in gates.GATES]
    conn = FakeConnection(decisions=decisions)
    monkeypatch.setattr(gates, "connect", lambda: conn)
    result = gates.activate_source("F28", "operator")
    assert result["state"] == "enabled"
    assert all(result["gates"].values())
    assert any("UPDATE source_registry" in query for query, _ in conn.executed)


def test_activate_source_requires_reviewer():
    with pytest.raises(gates.GateError, match="reviewer"):
        gates.activate_source("F28", "  ")


def test_gate_summary_derives_open_gates(monkeypatch):
    summary_rows = [
        ("F01", "research", {"G1": "pass", "G2": "pass"}),
        ("F28", "research", {}),
    ]
    monkeypatch.setattr(gates, "connect", lambda: FakeConnection(summary=summary_rows))
    result = gates.gate_summary()
    by_id = {item["source_id"]: item for item in result["sources"]}
    assert by_id["F01"]["gates"]["G1"] == "pass"
    assert by_id["F01"]["gates"]["G6"] == "pending"
    assert by_id["F01"]["open_gates"] == ["G3", "G4", "G5", "G6"]
    assert by_id["F01"]["ready_for_activation"] is False
    assert by_id["F28"]["open_gates"] == list(gates.GATES)
