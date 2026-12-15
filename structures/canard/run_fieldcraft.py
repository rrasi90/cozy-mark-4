#!/usr/bin/env python3
"""S2: canard panel bending in FieldCraft -- case A (3.8g spanload) and
case B (elevator 15 deg TE-down increment at Va).  Solid-section pilot
material (GFRP isotropic E=25 GPa); sandwich layup is the next iteration.
Usage: python run_fieldcraft.py --fieldcraft <path-to-fieldcraft-cli>
"""
import argparse, json, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fieldcraft", default="fieldcraft-cli")
    args = ap.parse_args()
    side = json.loads((HERE / "canard_sets.json").read_text(encoding="utf-8"))

    steps = [
        {"command": "model.units", "params": {"system": "m-kg-s-N-Pa"}},
        {"command": "mesh.import.orphan", "params": {"path": "canard_panel.msh", "unmatched": "refuse"}},
        {"command": "model.material.create", "params": {
            "name": "GFRP-solid", "elastic": {"type": "isotropic", "young": 25e9, "poisson": 0.3},
            "density": 1600.0}},
        {"command": "model.set.create", "params": {"name": "canard", "elements": list(range(1, side["element_count"] + 1))}},
        {"command": "model.section.create", "params": {
            "name": "canard", "set": "canard", "material": "GFRP-solid",
            "kind": {"type": "solid"}, "formulation": {"incompatible_modes": True}}},
        {"command": "model.set.create", "params": {"name": "root", "nodes": side["root_nodes"]}},
        {"command": "model.boundary_condition.create", "params": {
            "name": "clamp", "type": "fixed", "target": {"set": "root"}}},
    ]
    for b in side["caseA_lift"]:
        steps.append({"command": "model.set.create", "params": {"name": b["set"], "nodes": b["nodes"]}})
        steps.append({"command": "model.load.create", "params": {
            "name": "A_" + b["set"], "type": "force", "target": {"set": b["set"]},
            "vector": [0.0, 0.0, b["force_z_N"]], "distribution": "total"}})
    for b in side["caseB_elevator"]:
        steps.append({"command": "model.set.create", "params": {"name": b["set"], "nodes": b["nodes"]}})
        steps.append({"command": "model.load.create", "params": {
            "name": "B_" + b["set"], "type": "force", "target": {"set": b["set"]},
            "vector": [0.0, 0.0, b["force_z_N"]], "distribution": "total"}})
    steps += [
        {"command": "model.step.create", "params": {"name": "Lift38", "procedure": {"type": "static"}}},
        {"command": "model.step.activate", "params": {
            "step": "Lift38", "boundary_conditions": ["clamp"],
            "loads": ["A_" + b["set"] for b in side["caseA_lift"]], "active": True}},
        {"command": "model.step.create", "params": {"name": "Elev15", "procedure": {"type": "static"}}},
        {"command": "model.step.activate", "params": {
            "step": "Elev15", "boundary_conditions": ["clamp"],
            "loads": ["B_" + b["set"] for b in side["caseB_elevator"]], "active": True}},
        {"command": "solve.static", "params": {"step": "Lift38"}},
        {"command": "solve.probe", "params": {"step": "Lift38", "nodes": side["tip_qc_nodes"]}},
        {"command": "solve.probe", "params": {"step": "Lift38", "nodes": side["root_top_nodes"]}},
        {"command": "solve.static", "params": {"step": "Elev15"}},
        {"command": "solve.probe", "params": {"step": "Elev15", "nodes": side["tip_qc_nodes"]}},
        {"command": "results.reactions", "params": {
            "step": "Lift38", "sets": ["root"], "about": [0.728, 0.35, 1.201]}},
        {"command": "results.reactions", "params": {
            "step": "Elev15", "sets": ["root"], "about": [0.728, 0.35, 1.201]}},
    ]

    script = HERE / "fieldcraft_script.json"
    script.write_text(json.dumps(steps, indent=1), encoding="utf-8")
    print(f"script: {len(steps)} commands")
    out = subprocess.run([args.fieldcraft, "run", str(script), "--results"],
                         capture_output=True, timeout=1200, cwd=str(HERE))
    stdout = out.stdout.decode("utf-8", "replace")
    try:
        data = json.loads(stdout)
    except Exception:
        print("FAIL", out.returncode, stdout[:1500], out.stderr.decode("utf-8", "replace")[:500]); sys.exit(1)
    (HERE / "fieldcraft_results.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
    reps = data["results"] if isinstance(data, dict) else data
    err = data.get("error") if isinstance(data, dict) else None
    print("rc", out.returncode, "err:", json.dumps(err)[:300] if err else None)
    sols = [r for r in reps if isinstance(r, dict) and "max_displacement" in r]
    for i, s in enumerate(sols):
        print(f"step{i}: maxdisp={s['max_displacement']['value']*1000:.2f}mm maxVM={s['max_von_mises']['value']/1e6:.1f}MPa reaction={s.get('reaction_total')}")
    probes = [r for r in reps if isinstance(r, dict) and isinstance(r.get("nodes"), list) and r["nodes"] and isinstance(r["nodes"][0], dict)]
    for i, p in enumerate(probes):
        uz = [n["displacement"][2] * 1000 for n in p["nodes"]]
        vm = max(n.get("von_mises", 0) for n in p["nodes"]) / 1e6
        print(f"probe{i}: uz {min(uz):.2f}..{max(uz):.2f} mm, maxVM {vm:.2f} MPa")


if __name__ == "__main__":
    main()
