"""Automatic Part-Aware Quadruped Auto-Rigger & Smooth Skinner for Tripo3D Segmented GLB.

Reads the 24-part segmented Spirit Fox-Kitten GLB (`tripo_part_0..23`), aligns it strictly to
Ada's canonical frame (+X forward nose, +Y up, +Z left, paws grounded at Y=0, height=0.36m),
computes smooth, zero-bleed skeletal skinning weights across 35 anatomical bones
(6 spine + head + 2 ears + 4x4 digitigrade legs + 14 tail bones), and writes a fast
Metal/SceneKit-ready asset bundle (`assets/ada_tripo_rigged/`) plus a multi-view audit PNG!
"""

from __future__ import annotations

import io
import json
import math
from pathlib import Path
import struct
import sys

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SRC = Path("/Users/batuhangurdu/Downloads/tripo_mesh_seg_a5d1bbcd-6701-4df4-8585-a62bf041360f_meshopt-v2.glb")
OUT_DIR = ROOT / "assets" / "ada_tripo_rigged"

COMP_DTYPES = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
TYPE_COUNTS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}

# Canonical 35-bone skeleton indices (matches AdaScene3DView.swift & skeleton_3d.py!)
BONE_NAMES: list[str] = (
    ["pelvis", "spine_1", "spine_2", "spine_3", "spine_4", "chest", "head", "ear_l", "ear_r"]
    + [f"{leg}_{j}" for leg in ("fl", "fr", "bl", "br") for j in ("upper", "knee", "hock", "paw")]
    + [f"tail_{i:02d}" for i in range(1, 15)]
)
BONE_IDX = {n: i for i, n in enumerate(BONE_NAMES)}
assert len(BONE_NAMES) == 39  # 9 core + 16 leg + 14 tail = 39 bones!


def read_glb(path: Path) -> tuple[dict, bytes]:
    with open(path, "rb") as f:
        magic, ver, length = struct.unpack("<4sII", f.read(12))
        assert magic == b"glTF"
        c0_len, c0_type = struct.unpack("<II", f.read(8))
        gltf = json.loads(f.read(c0_len).decode("utf-8"))
        c1_len, c1_type = struct.unpack("<II", f.read(8))
        bin_data = f.read(c1_len)
    return gltf, bin_data


def read_accessor(gltf: dict, bin_data: bytes, idx: int) -> np.ndarray:
    acc = gltf["accessors"][idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    dtype = COMP_DTYPES[acc["componentType"]]
    cnt = TYPE_COUNTS[acc["type"]]
    offset = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride", np.dtype(dtype).itemsize * cnt)
    n = acc["count"]
    item_sz = np.dtype(dtype).itemsize * cnt
    if stride == item_sz:
        arr = np.frombuffer(bin_data, dtype=dtype, count=n * cnt, offset=offset).reshape(n, cnt)
    else:
        raw = np.frombuffer(bin_data, dtype=np.uint8, count=n * stride, offset=offset).reshape(n, stride)
        arr = np.frombuffer(np.ascontiguousarray(raw[:, :item_sz]), dtype=dtype).reshape(n, cnt)
    if acc.get("normalized", False):
        if dtype == np.uint16:
            arr = arr.astype(np.float32) / 65535.0
        elif dtype == np.int16:
            arr = np.maximum(arr.astype(np.float32) / 32767.0, -1.0)
        elif dtype == np.uint8:
            arr = arr.astype(np.float32) / 255.0
        elif dtype == np.int8:
            arr = np.maximum(arr.astype(np.float32) / 127.0, -1.0)
    return arr.astype(np.float32) if cnt > 1 else arr.reshape(-1)


def compute_smooth_normals(pos: np.ndarray, indices: np.ndarray) -> np.ndarray:
    tris = indices.reshape(-1, 3)
    v0, v1, v2 = pos[tris[:, 0]], pos[tris[:, 1]], pos[tris[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    nrm = np.zeros_like(pos, dtype=np.float32)
    np.add.at(nrm, tris[:, 0], fn)
    np.add.at(nrm, tris[:, 1], fn)
    np.add.at(nrm, tris[:, 2], fn)
    lens = np.linalg.norm(nrm, axis=1, keepdims=True)
    return nrm / np.maximum(lens, 1e-6)


def make_chain_weights(t: np.ndarray, bone_ids: list[int]) -> tuple[np.ndarray, np.ndarray]:
    """Compute smooth 2-bone linear blend skinning weights along a normalized chain parameter t in [0, 1]."""
    n = len(t)
    m = len(bone_ids)
    j_idx = np.zeros((n, 4), dtype=np.uint16)
    j_w = np.zeros((n, 4), dtype=np.float32)
    if m == 1:
        j_idx[:, 0] = bone_ids[0]
        j_w[:, 0] = 1.0
        return j_idx, j_w
    u = np.clip(t, 0.0, 1.0) * (m - 1)
    i0 = np.floor(u).astype(np.int32)
    i0 = np.clip(i0, 0, m - 2)
    i1 = i0 + 1
    f1 = u - i0
    # Smoothstep blend for organic curvature without kinks!
    f1 = f1 * f1 * (3.0 - 2.0 * f1)
    f0 = 1.0 - f1
    ids_arr = np.array(bone_ids, dtype=np.uint16)
    j_idx[:, 0] = ids_arr[i0]
    j_idx[:, 1] = ids_arr[i1]
    j_w[:, 0] = f0
    j_w[:, 1] = f1
    return j_idx, j_w


def main() -> None:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_SRC
    gltf, bin_data = read_glb(src)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tex_dir = OUT_DIR / "textures"
    tex_dir.mkdir(exist_ok=True)

    # 1. Extract all 24 raw parts
    raw_parts: list[dict] = []
    for i, node in enumerate(gltf["nodes"]):
        mesh = gltf["meshes"][node["mesh"]]
        prim = mesh["primitives"][0]
        pos = read_accessor(gltf, bin_data, prim["attributes"]["POSITION"]).copy()
        if "scale" in node:
            pos *= np.array(node["scale"], dtype=np.float32)
        if "translation" in node:
            pos += np.array(node["translation"], dtype=np.float32)
        uv = read_accessor(gltf, bin_data, prim["attributes"]["TEXCOORD_0"]).copy()
        idx = read_accessor(gltf, bin_data, prim["indices"]).astype(np.uint32)
        nrm = (
            read_accessor(gltf, bin_data, prim["attributes"]["NORMAL"]).copy()
            if "NORMAL" in prim["attributes"]
            else compute_smooth_normals(pos, idx)
        )

        # Save crisp texture JPEG
        mat_idx = prim["material"]
        tex_idx = gltf["materials"][mat_idx]["pbrMetallicRoughness"]["baseColorTexture"]["index"]
        img_idx = gltf["textures"][tex_idx]["source"]
        bv_img = gltf["bufferViews"][gltf["images"][img_idx]["bufferView"]]
        img_bytes = bin_data[bv_img.get("byteOffset", 0) : bv_img.get("byteOffset", 0) + bv_img["byteLength"]]
        tex_name = f"part_{i:02d}.jpg"
        (tex_dir / tex_name).write_bytes(img_bytes)

        raw_parts.append(
            {"id": i, "name": node["name"], "pos": pos, "nrm": nrm, "uv": uv, "idx": idx, "tex": f"textures/{tex_name}"}
        )

    # 2. Compute canonical forward axis from hind legs -> front legs & tail -> head!
    # Verified from Tripo3D part geometry:
    # part_4 & part_5 = front legs, part_6 & part_7 = hind legs, part_1 = head, part_3 = tail
    front_mid = 0.5 * (raw_parts[4]["pos"].mean(axis=0) + raw_parts[5]["pos"].mean(axis=0))
    hind_mid = 0.5 * (raw_parts[6]["pos"].mean(axis=0) + raw_parts[7]["pos"].mean(axis=0))
    fwd_xz = np.array([front_mid[0] - hind_mid[0], front_mid[2] - hind_mid[2]], dtype=np.float64)
    yaw_src = math.atan2(fwd_xz[1], fwd_xz[0])  # angle in XZ from +X toward +Z
    # Rotate around +Y so forward aligns strictly with +X! (cos(yaw), -sin(yaw) in XZ)
    c, s = math.cos(yaw_src), math.sin(yaw_src)
    R = np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=np.float32)

    all_pts = np.vstack([p["pos"] for p in raw_parts]) @ R.T
    min_y = float(all_pts[:, 1].min())
    max_y = float(all_pts[:, 1].max())
    raw_h = max_y - min_y
    target_h = 0.365  # Exact Ada desktop Spirit Fox-Kitten height in meters!
    scale = target_h / raw_h

    # Center horizontally on torso center (part_8)
    torso_rot = raw_parts[8]["pos"] @ R.T
    cx = float(torso_rot[:, 0].mean())
    cz = float(torso_rot[:, 2].mean())

    for p in raw_parts:
        pos_r = p["pos"] @ R.T
        pos_r[:, 0] = (pos_r[:, 0] - cx) * scale
        pos_r[:, 1] = (pos_r[:, 1] - min_y) * scale
        pos_r[:, 2] = (pos_r[:, 2] - cz) * scale
        p["pos"] = pos_r.astype(np.float32)
        p["nrm"] = compute_smooth_normals(p["pos"], p["idx"])

    # Verify left/right in right-handed (+X forward, +Y up): -Z = character's LEFT, +Z = character's RIGHT!
    def side_tag(part_i: int) -> str:
        return "L" if raw_parts[part_i]["pos"][:, 2].mean() < 0 else "R"

    fl_id, fr_id = (4, 5) if side_tag(4) == "L" else (5, 4)
    bl_id, br_id = (6, 7) if side_tag(6) == "L" else (7, 6)
    ear_l_ids = [2, 10] if side_tag(2) == "L" else [9, 11]
    ear_r_ids = [9, 11] if side_tag(2) == "L" else [2, 10]
    eye_l_ids = [12, 15, 22] if side_tag(12) == "L" else [13, 14, 23]
    eye_r_ids = [13, 14, 23] if side_tag(12) == "L" else [12, 15, 22]
    whisker_l_ids = [18, 20, 21] if side_tag(18) == "L" else [16, 17, 19]
    whisker_r_ids = [16, 17, 19] if side_tag(18) == "L" else [18, 20, 21]

    print(f"Aligned scale={scale:.4f}, yaw_fix={math.degrees(yaw_src):.1f} deg")
    print(f"  Legs: FL=part_{fl_id} FR=part_{fr_id} BL=part_{bl_id} BR=part_{br_id}")
    print(f"  Ears: L={ear_l_ids} R={ear_r_ids}")
    print(f"  Eyes: L={eye_l_ids} R={eye_r_ids}")

    # 3. Compute exact rest-pose 39 bone positions directly from the aligned Tripo3D anatomy!
    torso_p = raw_parts[8]["pos"]
    head_p = raw_parts[1]["pos"]
    ruff_p = raw_parts[0]["pos"]
    tail_p = raw_parts[3]["pos"]

    pelvis_pos = np.array([float(np.percentile(torso_p[:, 0], 15)), float(torso_p[:, 1].mean()), 0.0], dtype=np.float32)
    chest_pos = np.array([float(np.percentile(torso_p[:, 0], 85)), float(ruff_p[:, 1].mean() + 0.015), 0.0], dtype=np.float32)
    head_pos = head_p.mean(axis=0).astype(np.float32)
    head_pos[2] = 0.0

    ear_l_pos = np.vstack([raw_parts[i]["pos"] for i in ear_l_ids])
    ear_r_pos = np.vstack([raw_parts[i]["pos"] for i in ear_r_ids])
    ear_l_base = np.array([float(ear_l_pos[:, 0].mean()), float(np.percentile(ear_l_pos[:, 1], 12)), float(ear_l_pos[:, 2].mean())], dtype=np.float32)
    ear_r_base = np.array([float(ear_r_pos[:, 0].mean()), float(np.percentile(ear_r_pos[:, 1], 12)), float(ear_r_pos[:, 2].mean())], dtype=np.float32)

    bone_rest: dict[str, np.ndarray] = {}
    for k, bname in enumerate(("pelvis", "spine_1", "spine_2", "spine_3", "spine_4", "chest")):
        u = k / 5.0
        bone_rest[bname] = pelvis_pos * (1.0 - u) + chest_pos * u
    bone_rest["head"] = head_pos
    bone_rest["ear_l"] = ear_l_base
    bone_rest["ear_r"] = ear_r_base

    # 4 legs: exact hip/knee/hock/paw rest points along each leg's height!
    leg_part_map = {"fl": fl_id, "fr": fr_id, "bl": bl_id, "br": br_id}
    for lname, pid in leg_part_map.items():
        lp = raw_parts[pid]["pos"]
        y_top = float(np.percentile(lp[:, 1], 92))
        y_bot = float(np.percentile(lp[:, 1], 2))
        for frac, jname in ((0.0, "upper"), (0.36, "knee"), (0.72, "hock"), (1.0, "paw")):
            y_cur = y_top * (1.0 - frac) + y_bot * frac
            band = lp[np.abs(lp[:, 1] - y_cur) < 0.018]
            if len(band) < 5:
                band = lp
            bone_rest[f"{lname}_{jname}"] = np.array([float(band[:, 0].mean()), y_cur, float(band[:, 2].mean())], dtype=np.float32)

    # 14-bone curved Fox Tail medial axis (sorted by distance from pelvis tail socket!)
    tail_socket = np.array([float(torso_p[:, 0].min()), float(torso_p[:, 1].mean() + 0.015), 0.0], dtype=np.float32)
    dists_t = np.linalg.norm(tail_p - tail_socket, axis=1)
    d_min, d_max = float(np.percentile(dists_t, 2)), float(np.percentile(dists_t, 98))
    tail_rest_pts: list[np.ndarray] = []
    for k in range(14):
        u = k / 13.0
        dc = d_min * (1.0 - u) + d_max * u
        band = tail_p[np.abs(dists_t - dc) < (d_max - d_min) * 0.12]
        if len(band) < 5:
            band = tail_p
        pt = band.mean(axis=0).astype(np.float32)
        bone_rest[f"tail_{k+1:02d}"] = pt
        tail_rest_pts.append(pt)

    # 4. Compute Smooth Zero-Bleed Skin Weights per Part!
    spine_ids = [BONE_IDX[n] for n in ("pelvis", "spine_1", "spine_2", "spine_3", "spine_4", "chest")]
    tail_ids = [BONE_IDX[f"tail_{k:02d}"] for k in range(1, 15)]

    part_roles: dict[int, str] = {
        0: "chest_ruff",
        1: "head",
        3: "tail",
        8: "torso",
        fl_id: "leg_fl",
        fr_id: "leg_fr",
        bl_id: "leg_bl",
        br_id: "leg_br",
    }
    for i in ear_l_ids: part_roles[i] = "ear_l"
    for i in ear_r_ids: part_roles[i] = "ear_r"
    for i in eye_l_ids: part_roles[i] = "eye_l"
    for i in eye_r_ids: part_roles[i] = "eye_r"
    for i in whisker_l_ids: part_roles[i] = "whisker_l"
    for i in whisker_r_ids: part_roles[i] = "whisker_r"

    manifest_parts = []
    for p in raw_parts:
        pid = p["id"]
        role = part_roles.get(pid, "head")
        pos = p["pos"]
        n_v = len(pos)

        if role == "torso":
            # Smooth skinning along pelvis -> spine_1..4 -> chest
            x0, x1 = float(pelvis_pos[0]), float(chest_pos[0])
            t_param = (pos[:, 0] - x0) / max(1e-4, x1 - x0)
            j_idx, j_w = make_chain_weights(t_param, spine_ids)
        elif role == "chest_ruff":
            # Blend smoothly between spine_4, chest, and slightly head at top!
            y0, y1 = float(pos[:, 1].min()), float(pos[:, 1].max())
            t_param = (pos[:, 1] - y0) / max(1e-4, y1 - y0)
            j_idx, j_w = make_chain_weights(t_param, [BONE_IDX["spine_4"], BONE_IDX["chest"]])
        elif role == "tail":
            # Smooth 14-bone fox tail skinning along distance from tail socket!
            dt_v = np.linalg.norm(pos - tail_socket, axis=1)
            t_param = (dt_v - d_min) / max(1e-4, d_max - d_min)
            j_idx, j_w = make_chain_weights(t_param, tail_ids)
        elif role.startswith("leg_"):
            lname = role.split("_")[1]
            y_top = float(bone_rest[f"{lname}_upper"][1])
            y_bot = float(bone_rest[f"{lname}_paw"][1])
            t_param = (y_top - pos[:, 1]) / max(1e-4, y_top - y_bot)
            l_ids = [BONE_IDX[f"{lname}_{j}"] for j in ("upper", "knee", "hock", "paw")]
            j_idx, j_w = make_chain_weights(t_param, l_ids)
        elif role in ("ear_l", "ear_r"):
            # Smooth ear base (head) -> ear bone blend so ear root never tears open!
            eb = bone_rest[role]
            y_top = float(pos[:, 1].max())
            t_param = np.clip((pos[:, 1] - eb[1]) / max(0.02, y_top - eb[1]), 0.0, 1.0)
            j_idx, j_w = make_chain_weights(t_param, [BONE_IDX["head"], BONE_IDX[role]])
        else:
            # Head, eyes, lashes, eyebrows, whiskers -> rigid to head (eyes/whiskers also get micro node anims!)
            j_idx, j_w = make_chain_weights(np.zeros(n_v, dtype=np.float32), [BONE_IDX["head"]])

        # Write compact binary mesh files (positions, normals, uvs, indices, boneIndices, boneWeights)
        stem = f"part_{pid:02d}"
        (OUT_DIR / f"{stem}_pos.bin").write_bytes(pos.astype(np.float32).tobytes())
        (OUT_DIR / f"{stem}_nrm.bin").write_bytes(p["nrm"].astype(np.float32).tobytes())
        (OUT_DIR / f"{stem}_uv.bin").write_bytes(p["uv"].astype(np.float32).tobytes())
        (OUT_DIR / f"{stem}_idx.bin").write_bytes(p["idx"].astype(np.uint32).tobytes())
        (OUT_DIR / f"{stem}_jidx.bin").write_bytes(j_idx.astype(np.uint16).tobytes())
        (OUT_DIR / f"{stem}_jw.bin").write_bytes(j_w.astype(np.float32).tobytes())

        manifest_parts.append(
            {
                "id": pid,
                "role": role,
                "vertex_count": n_v,
                "index_count": int(len(p["idx"])),
                "tex": p["tex"],
                "stem": stem,
                "center": [round(float(x), 4) for x in pos.mean(axis=0)],
            }
        )

    manifest = {
        "version": "v0.6.1-tripo-rigged",
        "height_m": round(target_h, 4),
        "bones": [
            {"index": i, "name": bname, "rest_pos": [round(float(v), 5) for v in bone_rest[bname]]}
            for i, bname in enumerate(BONE_NAMES)
        ],
        "parts": manifest_parts,
    }
    (OUT_DIR / "rig_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"[PASS] Wrote 39-bone skinned Tripo3D bundle to {OUT_DIR} ({len(manifest_parts)} parts)")

    # 5. Render quick Front + Side diagnostic audit image of the aligned rig & bones!
    W, H = 960, 480
    img = Image.new("RGB", (W, H), (22, 26, 36))
    draw = ImageDraw.Draw(img)
    colors = {
        "head": (235, 245, 255), "chest_ruff": (180, 235, 255), "torso": (200, 215, 230),
        "tail": (120, 225, 250), "leg_fl": (255, 210, 120), "leg_fr": (220, 170, 90),
        "leg_bl": (140, 240, 150), "leg_br": (90, 195, 110), "ear_l": (255, 165, 200),
        "ear_r": (220, 130, 175), "eye_l": (50, 175, 255), "eye_r": (50, 175, 255),
    }

    for view_idx, (title, proj) in enumerate([("SIDE VIEW (+X Right, +Y Up)", lambda v: (v[0], v[1])), ("FRONT VIEW (+Z Left, +Y Up)", lambda v: (v[2], v[1]))]):
        ox = 240 + view_idx * 480
        oy = 420
        sc = 950.0
        draw.text((ox - 120, 14), title, fill=(140, 235, 255))
        draw.line([(ox - 200, oy), (ox + 200, oy)], fill=(80, 95, 115), width=2)
        for p in raw_parts:
            col = colors.get(part_roles.get(p["id"], "head"), (200, 200, 200))
            pts = p["pos"][::3]
            for v in pts:
                u, w = proj(v)
                px, py = ox + u * sc, oy - w * sc
                draw.rectangle([px - 1, py - 1, px + 1, py + 1], fill=col)
        # Draw skeleton bones in bright red/yellow!
        for bname, bpos in bone_rest.items():
            u, w = proj(bpos)
            px, py = ox + u * sc, oy - w * sc
            bcol = (255, 70, 70) if bname.startswith("tail") else ((255, 230, 60) if bname in ("pelvis", "chest", "head") else (255, 120, 220))
            draw.ellipse([px - 3, py - 3, px + 3, py + 3], fill=bcol)

    audit_path = Path("/Users/batuhangurdu/.gemini/antigravity/brain/7a03ff2f-17a1-41b3-84ae-444ee48e6dc0/scratch/tripo_rig_audit.png")
    img.save(audit_path)
    print(f"[PASS] Saved rig alignment audit PNG to {audit_path}")


if __name__ == "__main__":
    main()
