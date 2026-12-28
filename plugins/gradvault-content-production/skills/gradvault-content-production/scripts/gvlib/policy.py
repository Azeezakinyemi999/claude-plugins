"""What each workflow phase lets the tools do with lesson content.

- development: skill development. Only synthetic material (`"synthetic": true`
  in the curriculum and lessons) may become lessons or deliverables, so no
  real curriculum content is produced while the system is being built.
- onboarding, gathering: curriculum and resource analysis only. No lessons,
  no deliverables: onboarding must never trigger production.
- readiness: master lessons and every local deliverable (documents, slides,
  assessments, storyboards, local video composition). No paid calls.
- production: the same, plus paid provider calls, each with its own approval.

Standard library only.
"""
from __future__ import annotations

from typing import Optional

from .manifest import StateError, Workspace

CONTENT_PHASES = ("readiness", "production")


def require_content_phase(ws: Workspace, what: str, synthetic: Optional[bool]) -> str:
    """Refuse lesson or deliverable work the current phase does not allow.
    Returns the phase."""
    phase = ws.phase()
    if phase in CONTENT_PHASES:
        cur = ws.load().get("curriculum") or {}
        if cur.get("status") != "approved" and not synthetic:
            raise StateError(f"{what} needs an approved curriculum (now {cur.get('status', 'not imported')}); "
                             "the user approves it with `gv.py curriculum approve --note \"<their words>\"`")
        return phase
    if phase == "development":
        if synthetic:
            return phase
        raise StateError(
            f"{what} with real material is not allowed in the development phase; only synthetic test "
            "material (\"synthetic\": true) is. Real lessons start in the readiness phase, which the user "
            "chooses (`gv.py phase set ... --note \"<their words>\"`).")
    raise StateError(
        f"{what} is not part of the {phase} phase (curriculum and resource analysis only; it must not "
        "start production). Lessons and deliverables start in the readiness phase, when the user says so.")


def require_synthetic_in_development(ws: Workspace, what: str, synthetic: Optional[bool]) -> None:
    if ws.phase() == "development" and not synthetic:
        raise StateError(f"{what}: in the development phase only synthetic material (\"synthetic\": true) is "
                         "accepted. Move to onboarding (`gv.py phase set onboarding --note ...`) for a real one.")
