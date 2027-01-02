"""Version 1 research records and deterministic, in-memory event validation."""

import copy
import hashlib
import json

VERSION = 1
KINDS = {
    "proposal": (
        "target",
        "parent_ids",
        "hypothesis",
        "changes",
        "rationale",
        "control",
        "algorithm_version",
        "expected_effect",
        "falsifier",
        "resource_cap",
    ),
    "trial": (
        "proposal_id",
        "commit",
        "config_digest",
        "lock_digest",
        "hardware",
        "seed",
        "split_ids",
        "attempt_id",
        "approval_ref",
        "started_at",
        "ended_at",
        "stop_reason",
    ),
    "attempt": ("trial_id", "parent_attempt_id", "status", "started_at", "ended_at", "stop_reason"),
    "snapshot": (
        "trial_id",
        "attempt_id",
        "iteration",
        "weights_digest",
        "observation_schema",
        "action_schema",
        "preprocessing",
        "optimizer_policy",
        "champion_ancestry",
        "checkpoint_format",
        "restart_history",
    ),
    "evaluation": (
        "snapshot_id",
        "evaluator_digest",
        "benchmark_version",
        "scenario",
        "opponent",
        "seat",
        "episode_id",
        "outcomes",
        "costs",
        "intervals",
        "flags",
        "verdict",
    ),
    "release": (
        "bundle_digest",
        "account_mode",
        "instruments",
        "risk_profile",
        "evidence_ids",
        "approver",
        "expires_at",
        "rollback_target",
    ),
    "comparison": (
        "target",
        "reference_id",
        "metric_version",
        "components",
        "streams",
        "purpose",
        "split_id",
        "approval_ref",
        "reservation_id",
        "receipt_id",
        "input_digest",
        "evaluator_digest",
        "available_at",
        "instrument",
        "units",
        "seed",
        "population",
        "episode_id",
        "trader_id",
        "adaptation_rule",
        "checkpoint_id",
        "eligibility",
    ),
    "rollback": ("component", "version_id", "reason"),
}
COMPONENTS = ("policy", "encoder", "world_model", "simulator", "controller", "benchmark", "data")
TARGETS = ("policy", "simulator", "controller")


def encode(record):
    """Return canonical JSON; reject unknown versions, kinds and incomplete envelopes."""
    validate(record)
    return json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False)


def comparison_digest(comparison):
    """Digest the canonical comparison payload for an internal event binding."""
    if not isinstance(comparison, dict) or comparison.get("kind") != "comparison":
        raise ValueError("comparison required")
    return hashlib.sha256(encode(comparison).encode("utf-8")).hexdigest()


def _validate_evidence_binding(event, comparisons):
    """Check a fixture evaluation against its previously recorded comparison."""
    outcomes = event.get("outcomes")
    binding = event.get("comparison_binding")
    is_bound = (
        binding is not None
        or event["id"].startswith("fixture-evidence:")
        or (isinstance(outcomes, dict) and "comparison_id" in outcomes)
    )
    if not is_bound:
        return
    if not isinstance(binding, dict) or set(binding) != {"id", "digest"}:
        raise ValueError("comparison binding required")
    comparison_id = binding["id"]
    if not isinstance(comparison_id, str) or comparison_id not in comparisons:
        raise ValueError("comparison dependency missing")
    comparison = comparisons[comparison_id]
    if binding["digest"] != comparison_digest(comparison):
        raise ValueError("comparison binding mismatch")
    components = {name: comparison["components"][name]["digest"] for name in TARGETS}
    benchmark = comparison["components"]["benchmark"]
    if (
        event["id"] != "fixture-evidence:" + comparison_id
        or event.get("synthetic") is not True
        or comparison["synthetic"] is not True
        or comparison["purpose"] != "development"
        or any(stream["sealed"] for stream in comparison["streams"])
        or event.get("evidence_ids") != [comparison_id]
        or not isinstance(outcomes, dict)
        or set(outcomes)
        != {
            "comparison_id",
            "independent",
            "fidelity_limit",
            "minimum_coverage",
            "split_id",
            "streams",
            "component_digests",
            "simulator",
            "trading",
            "eligible",
        }
        or outcomes.get("eligible") is not False
        or outcomes.get("comparison_id") != comparison_id
        or outcomes.get("component_digests") != components
        or outcomes.get("split_id") != comparison["split_id"]
        or outcomes.get("streams") != [stream["id"] for stream in comparison["streams"]]
        or event.get("evaluator_digest") != comparison["evaluator_digest"]
        or event.get("benchmark_version") != (benchmark["id"] if benchmark else None)
        or event.get("snapshot_id") != comparison["checkpoint_id"]
        or event.get("episode_id") != comparison["episode_id"]
    ):
        raise ValueError("comparison evidence mismatch")


def decode(payload):
    record = json.loads(payload)
    validate(record)
    return record


def validate(record):
    # A canonical JSON serialization validates nested values, including overflowed floats.
    json.dumps(record, allow_nan=False)
    if not isinstance(record, dict) or type(record.get("version")) is not int:
        raise ValueError("record requires integer version")
    if record["version"] != VERSION:
        raise ValueError("unknown version")
    kind = record.get("kind")
    if kind not in KINDS:
        raise ValueError("unknown kind")
    for key in ("id", "synthetic", *KINDS[kind]):
        if key not in record:
            raise ValueError(f"missing {key}")
    if not isinstance(record["id"], str) or not record["id"]:
        raise ValueError("invalid id")
    if type(record["synthetic"]) is not bool:
        raise ValueError("invalid synthetic flag")
    if kind == "proposal" and record["target"] not in TARGETS:
        raise ValueError("invalid target")
    if kind == "comparison":
        if record["target"] not in TARGETS:
            raise ValueError("invalid target")
        components = record["components"]
        if not isinstance(components, dict) or set(components) != set(COMPONENTS):
            raise ValueError("component versions required")
        for name, component in components.items():
            if component is None:
                if name in TARGETS:
                    raise ValueError("required component absent")
                continue
            if not isinstance(component, dict) or set(component) != {"id", "digest", "parent_id"}:
                raise ValueError("invalid component")
            if not all(isinstance(component[k], str) and component[k] for k in ("id", "digest")):
                raise ValueError("missing component identity")
        for key in (
            "metric_version",
            "purpose",
            "split_id",
            "approval_ref",
            "reservation_id",
            "receipt_id",
            "input_digest",
            "evaluator_digest",
            "available_at",
            "instrument",
        ):
            if not isinstance(record[key], str) or not record[key]:
                raise ValueError(f"invalid {key}")
        if not isinstance(record["units"], dict) or not record["units"]:
            raise ValueError("invalid units")
        if not isinstance(record["streams"], list) or not record["streams"]:
            raise ValueError("streams required")
        for stream in record["streams"]:
            if not isinstance(stream, dict) or set(stream) != {"id", "sealed"}:
                raise ValueError("invalid stream")
            if (
                not isinstance(stream["id"], str)
                or not stream["id"]
                or type(stream["sealed"]) is not bool
            ):
                raise ValueError("invalid stream")
        if len({stream["id"] for stream in record["streams"]}) != len(record["streams"]):
            raise ValueError("duplicate stream")
        if type(record["eligibility"]) is not bool:
            raise ValueError("invalid eligibility")
        if record["synthetic"] and record["eligibility"] is not False:
            raise ValueError("synthetic evidence cannot qualify")
    return record


def legacy_import(source, record_id):
    """Preserve all legacy fields and explicitly mark unavailable evidence."""
    return {
        "version": VERSION,
        "kind": "evaluation",
        "id": record_id,
        "synthetic": True,
        "snapshot_id": None,
        "evaluator_digest": None,
        "benchmark_version": None,
        "scenario": None,
        "opponent": None,
        "seat": None,
        "episode_id": None,
        "outcomes": copy.deepcopy(source),
        "costs": None,
        "intervals": None,
        "flags": ["legacy", "ineligible"],
        "verdict": None,
    }


def replay(events):
    """Validate a fixture event sequence without changing the observations."""
    records, sealed, receipts, reservations, comparisons, invalid = {}, {}, {}, {}, {}, set()
    used_streams, rolled_back = set(), set()
    versions = {}
    for event in events:
        validate(event)
        event = copy.deepcopy(event)
        event_id = event["id"]
        if event_id in records:
            if encode(records[event_id]) != encode(event):
                raise ValueError("conflicting event id")
            continue
        if event["kind"] == "evaluation":
            _validate_evidence_binding(event, comparisons)
        if event["kind"] == "comparison":
            target = event["target"]
            for name, component in event["components"].items():
                if component is None:
                    continue
                key = (name, component["id"])
                identity = (component["digest"], component["parent_id"])
                if key in versions and versions[key] != identity:
                    raise ValueError("component version identity changed")
                versions[key] = identity
            reference_id = event.get("reference_id")
            if reference_id is not None:
                if reference_id not in comparisons:
                    raise ValueError("missing reference")
                reference = comparisons[reference_id]
                mutable = {target}
                if target == "policy":
                    mutable.update(("encoder", "world_model"))
                for component in COMPONENTS:
                    if (
                        component not in mutable
                        and event["components"][component] != reference["components"][component]
                    ):
                        raise ValueError("frozen counterpart changed")
                for field in ("metric_version", "evaluator_digest"):
                    if event[field] != reference[field]:
                        raise ValueError("comparison basis changed")
            for stream in event["streams"]:
                if stream["id"] in sealed or (stream["sealed"] and stream["id"] in used_streams):
                    raise ValueError("sealed stream reused")
            for key, table in (("receipt_id", receipts), ("reservation_id", reservations)):
                if event[key] in table:
                    raise ValueError(f"duplicate {key}")
            for stream in event["streams"]:
                used_streams.add(stream["id"])
                if stream["sealed"]:
                    sealed[stream["id"]] = event_id
            receipts[event["receipt_id"]] = event_id
            reservations[event["reservation_id"]] = event_id
            comparisons[event_id] = event
            if any(
                component and (name, component["id"]) in rolled_back
                for name, component in event["components"].items()
            ):
                invalid.add(event_id)
        if event["kind"] == "rollback":
            if event["component"] not in COMPONENTS:
                raise ValueError("invalid rollback component")
            rolled_back.add((event["component"], event["version_id"]))
            for comparison_id, comparison in comparisons.items():
                component = comparison["components"][event["component"]]
                if component and component["id"] == event["version_id"]:
                    invalid.add(comparison_id)
        records[event_id] = event
    # Claims can depend on invalidated comparisons or other claims.
    changed = True
    while changed:
        changed = False
        for event_id, event in records.items():
            dependencies = list(event.get("evidence_ids", []) or [])
            if event.get("reference_id") is not None:
                dependencies.append(event["reference_id"])
            if event_id not in invalid and any(item in invalid for item in dependencies):
                invalid.add(event_id)
                changed = True
    return {"records": records, "invalidated": sorted(invalid)}
