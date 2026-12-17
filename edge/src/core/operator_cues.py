"""Plain operator instructions, independent of Tk and firmware terminology."""


def cycle_cue(status):
    state = status["state"]
    reason = status.get("reason", "")
    if state == "PAUSING":
        return "Pausing sorting", "Wait for the stopped boundary. Scans and counts are kept.", "wait"
    if state == "PAUSED":
        return "Sorting paused", "Scans saved. Keep eggs in place; press Resume to continue this session.", "ready"
    if state == "RESUMING":
        return "Resuming sorting", "Checking the held position before continuing.", "wait"
    if state == "SEARCHING":
        return "Feed next egg", "Place one egg on the conveyor.", "ready"
    if state in {"LIGHTING", "STABILIZING", "CLASSIFYING", "SAVING"}:
        return "Inspecting egg", "Wait while the egg is held under the camera.", "wait"
    if state == "ROUTING":
        return "Positioning gate", "Wait. The conveyor stays stopped during the servo stroke.", "wait"
    if state == "DISPLAYING":
        return "Egg classified", reason or "The gate is ready. Wait for the egg to pass.", "wait"
    if state == "INDEXING":
        return "Egg moving to gate", reason or "Conveyor will pause automatically at the chamber for the next egg.", "wait"
    if state == "MANUAL_REVIEW":
        return "Inspect this egg", reason or "Choose a review decision below.", "review"
    if state == "RECOVERY_REQUIRED":
        return "Sorting stopped", reason or "Inspect the conveyor before starting again.", "error"
    if state == "COMPLETE":
        return "Batch complete", "Saving final totals locally.", "ready"
    return "Wait", "The station is preparing for sorting.", "wait"
