#!/usr/bin/env python3
"""S1 iter2 runner: thin-skin sandwich bending + buckling in FieldCraft.

Skin material axes (determined EMPIRICALLY with a single-hex probe,
young=[100,10,1] GPa: pullX/Y/Z each recovered its own modulus):
  local 1 = global X (chordwise), 2 = global Y (spanwise), 3 = global Z
  (thickness), i.e. material axes are global-aligned for this mesh.
Run both skin modes on the coarse mesh to verify the axis mapping:
  --skin-mode iso   : isotropic E=25 GPa (control)
  --skin-mode ortho : engineering constants, E_span=28 GPa on local axis 2
Deflection ratio ortho/iso ~0.9 confirms the mapping; ~1.8 would refute it.

Usage: python run_thin.py --tag coarse --skin-mode ortho --fieldcraft <cli>
"""
import argparse, json, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--skin-mode", choices=["iso", "ortho"], required=True)
    ap.add_argument("--fieldcraft", default="fieldcraft-cli")
    args = ap.parse_args()

    side = json.loads((HERE / f"wing_thin_{args.tag}_sets.json").read_text(encoding="utf-8"))
    if args.skin_mode == "iso":
        skin_mat = {"type": "isotropic", "young": 25e9, "poisson": 0.3}
    else:
        # axes (1=X chord, 2=Y span, 3=Z thickness) -- verified by hex probe
        skin_mat = {"type": "engineering_constants",
                    "young": [14e9, 28e9, 8e9],
                    "poisson": [0.28, 0.25, 0.25],
                    "shear": [5.0e9, 3.0e9, 3.5e9]}
    steps = [
        {"command": "model.units", "params": {"system": "m-kg-s-N-Pa"}},
        {"command": "mesh.import.orphan", "params": {"path": f"wing_thin_{args.tag}.msh", "unmatched": "refuse"}},
        {"command": "model.material.create", "params": {
            "name": "Skin-GFRP", "elastic": skin_mat, "density": 1600.0}},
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
        {"command": "model.step.create", "params": {"name": "Bend", "procedure": {"type": "static"}}},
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

    tagname = f"thin_{args.tag}_{args.skin_mode}"
    script_path = HERE / f"fieldcraft_script_{tagname}.json"
    script_path.write_text(json.dumps(steps, indent=1), encoding="utf-8")
    out = subprocess.run([args.fieldcraft, "run", str(script_path), "--results"],
                         capture_output=True, timeout=1800, cwd=str(HERE))
    stdout = out.stdout.decode("utf-8", "replace")
    try:
        data = json.loads(stdout)
    except Exception:
        print(tagname, "FAIL rc", out.returncode, stdout[:1200], out.stderr.decode("utf-8", "replace")[:500])
        sys.exit(1)
    (HERE / f"fieldcraft_results_{tagname}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
    replies = data.get("results", data) if isinstance(data, dict) else data
    err = data.get("error") if isinstance(data, dict) else None
    solve = replies[-8] if len(replies) > 8 else {}
    print(f"{tagname}: rc={out.returncode} err={json.dumps(err)[:220] if err else None}")
    print("  max_disp:", solve.get("max_displacement"), " max_vm_MPa:",
          (solve.get("max_von_mises") or {}).get("value", 0) / 1e6)
    try:
        buck = replies[-1]
        print("  buckle lambdas:", [round(m["load_factor"], 1) for m in buck.get("modes", [])])
    except Exception as e:
        print("  buckle parse:", e)


if __name__ == "__main__":
    main()
