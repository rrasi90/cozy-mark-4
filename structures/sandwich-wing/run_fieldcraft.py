#!/usr/bin/env python3
"""S1: sandwich-wing bending case in FieldCraft (skin/core/skin solid layers).

Same BCs and 3.8g spanload as the solid pilot, but the section is layered:
orthotropic-ready isotropic GFRP skins (every outer element band) over a foam
core.  Adds a buckling attempt after the static solve (best effort).
Writes fieldcraft_script.json / fieldcraft_results.json next to this file.

Usage: python run_fieldcraft.py [--fieldcraft path/to/fieldcraft-cli(.exe)]
"""
import argparse, json, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fieldcraft", default="fieldcraft-cli")
    args = ap.parse_args()

    side = json.loads((HERE / "wing_sandwich_sets.json").read_text(encoding="utf-8"))
    steps = [
        {"command": "model.units", "params": {"system": "m-kg-s-N-Pa"}},
        {"command": "mesh.import.orphan", "params": {"path": "wing_sandwich.msh", "unmatched": "refuse"}},
        {"command": "model.material.create", "params": {
            "name": "Skin-GFRP",
            "elastic": {"type": "isotropic", "young": 25e9, "poisson": 0.3},
            "density": 1600.0}},
        {"command": "model.material.create", "params": {
            "name": "FoamCore",
            "elastic": {"type": "isotropic", "young": 0.10e9, "poisson": 0.3},
            "density": 80.0}},
        {"command": "model.set.create", "params": {"name": "wing-skin", "elements": side["skin_elements"]}},
        {"command": "model.set.create", "params": {"name": "wing-core", "elements": side["core_elements"]}},
        {"command": "model.section.create", "params": {
            "name": "skins", "set": "wing-skin", "material": "Skin-GFRP",
            "kind": {"type": "solid"}, "formulation": {"incompatible_modes": True}}},
        {"command": "model.section.create", "params": {
            "name": "core", "set": "wing-core", "material": "FoamCore",
            "kind": {"type": "solid"}}},
        {"command": "model.set.create", "params": {"name": "root", "nodes": side["root_nodes"]}},
        {"command": "model.boundary_condition.create", "params": {
            "name": "clamp", "type": "fixed", "target": {"set": "root"}}},
    ]
    for b in side["band_loads"]:
        steps.append({"command": "model.set.create",
                      "params": {"name": b["set"], "nodes": b["nodes"]}})
        steps.append({"command": "model.load.create", "params": {
            "name": "L_" + b["set"], "type": "force", "target": {"set": b["set"]},
            "vector": [0.0, 0.0, b["force_z_N"]], "distribution": "total"}})
    steps += [
        {"command": "model.step.create", "params": {
            "name": "Bend", "procedure": {"type": "static"}}},
        {"command": "model.step.activate", "params": {
            "step": "Bend", "boundary_conditions": ["clamp"],
            "loads": ["L_" + b["set"] for b in side["band_loads"]], "active": True}},
        {"command": "model.check", "params": {}},
        {"command": "solve.static", "params": {"step": "Bend"}},
        {"command": "solve.probe", "params": {"step": "Bend", "nodes": side["tip_qc_nodes"]}},
        {"command": "solve.probe", "params": {"step": "Bend", "nodes": side["root_top_nodes"]}},
        {"command": "results.reactions", "params": {
            "step": "Bend", "sets": ["root"], "about": [2.232, 0.518, 1.149]}},
        {"command": "model.step.create", "params": {
            "name": "Buckle", "procedure": {"type": "buckle", "modes": 5}}},
        {"command": "model.step.activate", "params": {
            "step": "Buckle", "boundary_conditions": ["clamp"],
            "loads": ["L_" + b["set"] for b in side["band_loads"]], "active": True}},
        {"command": "solve.buckle", "params": {"step": "Buckle"}},
    ]

    script_path = HERE / "fieldcraft_script.json"
    script_path.write_text(json.dumps(steps, indent=1), encoding="utf-8")
    print(f"script: {len(steps)} commands -> {script_path}")

    out = subprocess.run([args.fieldcraft, "run", str(script_path), "--results"],
                         capture_output=True, timeout=1200, cwd=str(HERE))
    stdout = out.stdout.decode("utf-8", "replace")
    stderr = out.stderr.decode("utf-8", "replace")
    (HERE / "fieldcraft_stdout.txt").write_text(stdout, encoding="utf-8")
    (HERE / "fieldcraft_stderr.txt").write_text(stderr, encoding="utf-8")
    print("returncode:", out.returncode)
    try:
        data = json.loads(stdout)
    except Exception:
        print("STDOUT (not JSON):", stdout[:3000]); print("STDERR:", stderr[:2000]); sys.exit(1)
    (HERE / "fieldcraft_results.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
    replies = data.get("results", data) if isinstance(data, dict) else data
    for i, (cmd, rep) in enumerate(zip([s["command"] for s in steps], replies)):
        if isinstance(rep, dict) and rep.get("ok") is False:
            print(f"[{i}] {cmd}: FAIL {json.dumps(rep)[:500]}")
        elif isinstance(rep, dict) and "errors" in rep and rep.get("errors"):
            print(f"[{i}] {cmd}: diag {json.dumps(rep)[:300]}")
        else:
            print(f"[{i}] {cmd}: OK {list(rep.keys())[:8] if isinstance(rep, dict) else type(rep).__name__}")
    if isinstance(data, dict) and "error" in data:
        print("TOP-LEVEL ERROR:", json.dumps(data["error"])[:800])


if __name__ == "__main__":
    main()
