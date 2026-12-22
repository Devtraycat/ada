//! Exact 1-to-1 Rust port of `AdaScene3DView.swift`'s 45-bone seamless Tripo3D rig solver.
//! Produces 45 local-space LBS skinning matrices, the root world transform, shadow transform,
//! dynamic camera-relative near/far limb depth tints, and AN34 Spirit-Fox glow colors.

use std::collections::HashMap;

use crate::math3d::{shortest_arc_quat, Mat4, Quat, Vec3};
use crate::protocol::{AdaPose, AdaRig3D, TripoRigManifest};

pub const MAX_BONES: usize = 48;

#[derive(Debug, Clone)]
pub struct SolvedRigFrame {
    pub model_matrix: Mat4,
    pub skin_matrices: [Mat4; MAX_BONES],
    pub bone_count: usize,
    pub shadow_visible: bool,
    pub shadow_x: f32,
    pub shadow_y: f32,
    pub shadow_scale: f32,
    pub shadow_opacity: f32,
    pub right_is_near: bool,
    pub side_strength: f32,
    pub spirit_glow: f32,
    pub hit_center_x: f32,
    pub hit_center_y: f32,
    pub hit_radius: f32,
}

impl Default for SolvedRigFrame {
    fn default() -> Self {
        Self {
            model_matrix: Mat4::IDENTITY,
            skin_matrices: [Mat4::IDENTITY; MAX_BONES],
            bone_count: 0,
            shadow_visible: false,
            shadow_x: 0.0,
            shadow_y: 0.0,
            shadow_scale: 1.0,
            shadow_opacity: 0.0,
            right_is_near: true,
            side_strength: 0.0,
            spirit_glow: 0.85,
            hit_center_x: 0.0,
            hit_center_y: 0.0,
            hit_radius: 72.0,
        }
    }
}

pub struct TripoRigSolver {
    bone_index: HashMap<String, usize>,
    rest_pos: Vec<Vec3>,
    inv_bind: Vec<Mat4>,
}

impl TripoRigSolver {
    pub fn from_manifest(manifest: &TripoRigManifest) -> Self {
        let mut bone_index = HashMap::with_capacity(manifest.bones.len());
        let mut rest_pos = vec![Vec3::ZERO; manifest.bones.len()];
        let mut inv_bind = vec![Mat4::IDENTITY; manifest.bones.len()];

        for b in &manifest.bones {
            if b.index < manifest.bones.len() {
                let rp = Vec3::new(b.rest_pos[0] as f32, b.rest_pos[1] as f32, b.rest_pos[2] as f32);
                bone_index.insert(b.name.clone(), b.index);
                rest_pos[b.index] = rp;
                inv_bind[b.index] = Mat4::from_translation(-rp);
            }
        }

        Self {
            bone_index,
            rest_pos,
            inv_bind,
        }
    }

    #[inline]
    fn rest_pos(&self, name: &str) -> Vec3 {
        self.bone_index
            .get(name)
            .and_then(|&i| self.rest_pos.get(i))
            .copied()
            .unwrap_or(Vec3::ZERO)
    }

    #[inline]
    fn v3(arr: &[f64], fallback: Vec3) -> Vec3 {
        if arr.len() >= 3 {
            Vec3::new(arr[0] as f32, arr[1] as f32, arr[2] as f32)
        } else {
            fallback
        }
    }

    #[inline]
    fn set_bone(
        &self,
        skin_matrices: &mut [Mat4; MAX_BONES],
        name: &str,
        pos: Vec3,
        rot: Quat,
        scale: Vec3,
    ) {
        if let Some(&idx) = self.bone_index.get(name) {
            if idx < MAX_BONES && idx < self.inv_bind.len() {
                skin_matrices[idx] = Mat4::from_trs(pos, rot, scale) * self.inv_bind[idx];
            }
        }
    }

    pub fn solve(&self, pose: &AdaPose) -> SolvedRigFrame {
        let mut out = SolvedRigFrame::default();
        out.bone_count = self.rest_pos.len().min(MAX_BONES);

        let ppm = pose.ppm as f32;
        if let (Some(pel), Some(head)) = (pose.bodies.get("pelvis"), pose.sites.get("head")) {
            if pel.len() >= 2 && head.len() >= 2 {
                out.hit_center_x = (pel[0] as f32) * ppm;
                out.hit_center_y = 0.5 * ((pel[1] + head[1]) as f32) * ppm;
                out.hit_radius = 0.26 * ppm;
            }
        }

        let Some(rig) = pose.rig3d.as_ref() else {
            return out;
        };

        let root_x = rig.root.first().copied().unwrap_or(2.5) as f32;
        let root_base_y = (rig.root.get(2).copied().unwrap_or(0.142) - 0.142) as f32;
        let surf_y = pose.surface_z.unwrap_or(0.0) as f32;
        let h_above = pose.h_above.unwrap_or(0.0) as f32;
        let fade = if pose.grabbed { 0.0 } else { (-3.2 * h_above).exp() };

        out.shadow_visible = fade >= 0.04;
        out.shadow_x = root_x;
        out.shadow_y = surf_y + 0.002;
        out.shadow_scale = 0.65 + 0.35 * fade;
        out.shadow_opacity = fade;

        self.solve_tripo_45bone(rig, pose, root_x, root_base_y, &mut out);
        out
    }

    fn solve_tripo_45bone(
        &self,
        rig: &AdaRig3D,
        pose: &AdaPose,
        root_x: f32,
        root_base_y: f32,
        out: &mut SolvedRigFrame,
    ) {
        let f: f32 = if pose.facing >= 0.0 { 1.0 } else { -1.0 };
        let bs = &rig.blendshapes;
        let micro = pose.micro_anim.as_deref().unwrap_or("none");
        let mph = pose.micro_phase.unwrap_or(0.0) as f32;
        let b_pitch = rig.body_rot.first().copied().unwrap_or(0.0) as f32;
        let b_yaw = rig.body_rot.get(1).copied().unwrap_or(0.0) as f32;
        let b_roll = rig.body_rot.get(2).copied().unwrap_or(0.0) as f32;

        let front_bias: f32 = if (b_yaw - std::f32::consts::FRAC_PI_2).abs() < 0.30 {
            f * 0.30
        } else {
            0.0
        };
        let sc_yaw = -b_yaw + front_bias;
        let puff_body = bs.get("fur_puff_body").copied().unwrap_or(0.0) as f32;
        let breath = bs.get("breath_expand").copied().unwrap_or(0.0) as f32;
        let belly_sag = bs.get("belly_sag").copied().unwrap_or(0.0) as f32;
        let vz = pose.vz.unwrap_or(0.0) as f32;
        let impact = pose.land_impact.unwrap_or(0.0) as f32;
        let clamped_root_pitch = b_pitch.clamp(-1.35, 0.70);

        let base_scale: f32 = 1.15;
        let mut sq_x = base_scale;
        let mut sq_y = base_scale;
        if pose.pounce_stage.unwrap_or(0) == 1 || micro == "wiggle" {
            sq_x = base_scale * 1.05;
            sq_y = base_scale * 0.93;
        } else if impact > 0.14 {
            sq_x = base_scale * (1.0 + 0.09 * impact);
            sq_y = base_scale * (1.0 - 0.09 * impact);
        } else if !pose.grabbed && vz.abs() > 0.90 {
            let st = (vz.abs() * 0.030).min(0.09);
            sq_x = base_scale * (1.0 + st * 0.5);
            sq_y = base_scale * (1.0 - st * 0.35);
        }

        let roll_pivot_y = rig.roll_pivot_y.unwrap_or(0.095) as f32;
        let roll_sink_fix = b_roll.sin().abs() * 0.014;

        let world_root = Mat4::from_trs(
            Vec3::new(root_x, root_base_y - roll_sink_fix, 0.0),
            Quat::from_axis_angle(Vec3::Y, sc_yaw),
            Vec3::new(sq_x, sq_y, base_scale * (1.0 + 0.035 * breath)),
        );
        let roll_pivot = Mat4::from_trs(
            Vec3::new(0.0, roll_pivot_y, 0.0),
            Quat::from_axis_angle(Vec3::Z, -clamped_root_pitch)
                * Quat::from_axis_angle(Vec3::X, b_roll),
            Vec3::ONE,
        );
        let tripo_root = Mat4::from_translation(Vec3::new(0.0, -roll_pivot_y, 0.0));
        out.model_matrix = world_root * roll_pivot * tripo_root;

        // Dynamic Camera-Relative Near-vs-Far Limb Depth Tinting + AN34 Spirit-Fox Glow
        let cam_local_z = sc_yaw.cos();
        out.right_is_near = cam_local_z >= 0.0;
        out.side_strength = (cam_local_z.abs() * 1.35).min(1.0);
        out.spirit_glow = bs.get("spirit_glow").copied().unwrap_or(0.85) as f32;

        // 1. 6-Bone Curved 3D Spine (`pelvis`, `spine_1..4`, `chest`)
        let spine_names = ["pelvis", "spine_1", "spine_2", "spine_3", "spine_4", "chest"];
        let mut live_spine = [Vec3::ZERO; 6];
        for i in 0..6 {
            let rpos = self.rest_pos(spine_names[i]);
            live_spine[i] = rig
                .spine
                .get(i)
                .map(|a| Self::v3(a, rpos))
                .unwrap_or(rpos);
        }

        let mut spine_quats = [Quat::IDENTITY; 6];
        for i in 0..6 {
            let bname = spine_names[i];
            let r_cur = self.rest_pos(bname);
            let r_next = if i < 5 { self.rest_pos(spine_names[i + 1]) } else { r_cur };
            let r_prev = if i > 0 { self.rest_pos(spine_names[i - 1]) } else { r_cur };
            let r_vec = if i < 5 { r_next - r_cur } else { r_cur - r_prev };
            let l_vec = if i < 5 {
                live_spine[i + 1] - live_spine[i]
            } else {
                live_spine[i] - live_spine[i - 1]
            };

            let sp_roll = rig.spine_rolls.get(i).copied().unwrap_or(0.0) as f32;
            let tang_q = shortest_arc_quat(r_vec, l_vec);
            let roll_q = Quat::from_axis_angle(Vec3::X, sp_roll);
            let q = tang_q * roll_q;
            spine_quats[i] = q;

            let mid_w: f32 = if (1..=4).contains(&i) {
                ((i as f32) / 5.0 * std::f32::consts::PI).sin()
            } else {
                0.0
            };
            let sc_y = 1.0 + 0.12 * puff_body + 0.03 * breath * mid_w + 0.06 * belly_sag * mid_w;
            let sc_z = 1.0 + 0.14 * puff_body + 0.035 * breath * mid_w + 0.09 * belly_sag * mid_w;
            let sc_x = 1.0 + 0.04 * puff_body;
            self.set_bone(
                &mut out.skin_matrices,
                bname,
                live_spine[i],
                q,
                Vec3::new(sc_x, sc_y, sc_z),
            );
        }

        // 2. Real 2-Bone S-Curved Neck (`neck_1`, `neck_2`) + Head + Ears + Whiskers + Eyes
        let r_chest = self.rest_pos("chest");
        let r_n1 = self.rest_pos("neck_1");
        let r_n2 = self.rest_pos("neck_2");
        let r_head = self.rest_pos("head");

        let l_chest = live_spine[5];
        let l_n1 = rig.neck.first().map(|a| Self::v3(a, r_n1)).unwrap_or(r_n1);
        let l_n2 = rig.neck.get(1).map(|a| Self::v3(a, r_n2)).unwrap_or(r_n2);
        let l_head = rig.neck.get(2).map(|a| Self::v3(a, r_head)).unwrap_or(r_head);

        let h_pitch = rig.head_rot.first().copied().unwrap_or(0.0) as f32;
        let h_yaw = rig.head_rot.get(1).copied().unwrap_or(0.0) as f32;
        let h_roll = rig.head_rot.get(2).copied().unwrap_or(0.0) as f32;
        let shake = if micro == "shake" {
            (mph * std::f32::consts::PI * 6.0).sin() * 0.24 * (1.0 - mph)
        } else {
            0.0
        };
        let purr_bob = if micro == "purr" {
            (mph * std::f32::consts::PI * 4.0).sin() * 0.0025
        } else {
            0.0
        };

        let n1_tang_q = shortest_arc_quat(r_n2 - r_chest, l_n2 - l_chest);
        let n1_yaw_q = Quat::from_axis_angle(Vec3::Y, h_yaw * 0.28)
            * Quat::from_axis_angle(Vec3::Z, -h_pitch * 0.20)
            * Quat::from_axis_angle(Vec3::X, (h_roll + shake) * 0.24);
        self.set_bone(&mut out.skin_matrices, "neck_1", l_n1, n1_tang_q * n1_yaw_q, Vec3::ONE);

        let n2_tang_q = shortest_arc_quat(r_head - r_n1, l_head - l_n1);
        let n2_yaw_q = Quat::from_axis_angle(Vec3::Y, h_yaw * 0.58)
            * Quat::from_axis_angle(Vec3::Z, -h_pitch * 0.45)
            * Quat::from_axis_angle(Vec3::X, (h_roll + shake) * 0.52);
        self.set_bone(&mut out.skin_matrices, "neck_2", l_n2, n2_tang_q * n2_yaw_q, Vec3::ONE);

        let head_pos = Vec3::new(l_head.x, l_head.y + purr_bob, l_head.z);
        let head_rot = Quat::from_axis_angle(Vec3::Y, h_yaw * 0.90)
            * Quat::from_axis_angle(Vec3::Z, -h_pitch * 0.85)
            * Quat::from_axis_angle(Vec3::X, h_roll + shake);
        self.set_bone(&mut out.skin_matrices, "head", head_pos, head_rot, Vec3::ONE);

        // Ears (`ear_l`, `ear_r`)
        for (ename, arr, side_sign) in [
            ("ear_l", &rig.ear_l, -1.0f32),
            ("ear_r", &rig.ear_r, 1.0f32),
        ] {
            let r_ear = self.rest_pos(ename);
            let ep = arr.first().copied().unwrap_or(0.0) as f32;
            let ey = arr.last().copied().unwrap_or(0.0) as f32;
            let ear_pos = head_pos + head_rot.act(r_ear - r_head);
            let ear_local_rot = Quat::from_axis_angle(Vec3::Y, ey * 0.42)
                * Quat::from_axis_angle(Vec3::X, side_sign * ep * 0.45)
                * Quat::from_axis_angle(Vec3::Z, ep * 0.32);
            self.set_bone(&mut out.skin_matrices, ename, ear_pos, head_rot * ear_local_rot, Vec3::ONE);
        }

        // Animated Whiskers (`whisker_l`, `whisker_r`)
        let default_w = bs.get("whiskers_forward").copied().unwrap_or(0.15) as f32;
        let w_fwd_l = rig
            .whisker_l
            .as_ref()
            .and_then(|v| v.first().copied())
            .map(|v| v as f32)
            .unwrap_or(default_w);
        let w_fwd_r = rig
            .whisker_r
            .as_ref()
            .and_then(|v| v.first().copied())
            .map(|v| v as f32)
            .unwrap_or(default_w);
        for (wname, w_amt, side_sign) in [
            ("whisker_l", w_fwd_l, -1.0f32),
            ("whisker_r", w_fwd_r, 1.0f32),
        ] {
            let r_w = self.rest_pos(wname);
            let w_pos = head_pos + head_rot.act(r_w - r_head);
            let w_rot = Quat::from_axis_angle(Vec3::Y, side_sign * w_amt * 0.38);
            self.set_bone(&mut out.skin_matrices, wname, w_pos, head_rot * w_rot, Vec3::ONE);
        }

        // Hardware-Skinned Eyes (`eye_l`, `eye_r`) — Section 10 Eyelid Blending Rule
        let blink_l = bs.get("eye_blink_l").copied().unwrap_or(0.0) as f32;
        let blink_r = bs.get("eye_blink_r").copied().unwrap_or(0.0) as f32;
        let squint = bs.get("eye_squint").copied().unwrap_or(0.0) as f32;
        let happy = bs.get("eye_happy_l").copied().unwrap_or(0.0) as f32;
        let wide = bs.get("eye_wide").copied().unwrap_or(0.0) as f32;
        let eye_pitch = rig.eye_rot.first().copied().unwrap_or(0.0) as f32;
        let eye_yaw = rig.eye_rot.get(1).copied().unwrap_or(0.0) as f32;
        let eye_look_q = Quat::from_axis_angle(Vec3::Y, eye_yaw * 0.14)
            * Quat::from_axis_angle(Vec3::Z, -eye_pitch * 0.12);

        for (ename, b_val) in [("eye_l", blink_l), ("eye_r", blink_r)] {
            let r_eye = self.rest_pos(ename);
            let eff_wide = if b_val > 0.10 { 0.0 } else { wide };
            let close_amt = (b_val + 0.50 * happy + 0.50 * squint).clamp(0.0, 0.94);
            let eye_scale_y = ((1.0 - close_amt * 0.88) * (1.0 + eff_wide * 0.08)).clamp(0.10, 1.10);
            let eye_pos = head_pos + head_rot.act(r_eye - r_head);
            self.set_bone(
                &mut out.skin_matrices,
                ename,
                eye_pos,
                head_rot * eye_look_q,
                Vec3::new(1.0, eye_scale_y, 1.0),
            );
        }

        // 3. All 4 True Digitigrade IK Legs (`fl`, `fr`, `bl`, `br`)
        let default_contacts = [true, true, true, true];
        let paw_contacts = pose.contacts.as_deref().unwrap_or(&default_contacts);

        for (lname, pts) in &rig.legs {
            if pts.len() != 4 {
                continue;
            }
            let j_names = [
                format!("{lname}_upper"),
                format!("{lname}_knee"),
                format!("{lname}_hock"),
                format!("{lname}_paw"),
            ];
            let rest_pts = [
                self.rest_pos(&j_names[0]),
                self.rest_pos(&j_names[1]),
                self.rest_pos(&j_names[2]),
                self.rest_pos(&j_names[3]),
            ];
            let live_j = [
                Self::v3(&pts[0], rest_pts[0]),
                Self::v3(&pts[1], rest_pts[1]),
                Self::v3(&pts[2], rest_pts[2]),
                Self::v3(&pts[3], rest_pts[3]),
            ];
            let is_front = lname.starts_with('f');
            let anchor_q = if is_front { spine_quats[5] } else { spine_quats[0] };
            let contact_idx = match lname.as_str() {
                "fl" => 0,
                "fr" => 1,
                "bl" => 2,
                "br" => 3,
                _ => 0,
            };
            let is_grounded_paw = paw_contacts.get(contact_idx).copied().unwrap_or(false);

            let mut prev_q = Quat::IDENTITY;
            for k in 0..4 {
                let r_vec = if k < 3 {
                    rest_pts[k + 1] - rest_pts[k]
                } else {
                    rest_pts[3] - rest_pts[2]
                };
                let l_vec = if k < 3 {
                    live_j[k + 1] - live_j[k]
                } else {
                    live_j[3] - live_j[2]
                };
                let seg_q = if k == 0 {
                    let q = shortest_arc_quat(r_vec, l_vec);
                    prev_q = q;
                    q
                } else if k < 3 {
                    let prev_rest_dir = prev_q.act(r_vec);
                    let q = shortest_arc_quat(prev_rest_dir, l_vec) * prev_q;
                    prev_q = q;
                    q
                } else {
                    let raw_paw_q = shortest_arc_quat(prev_q.act(r_vec), l_vec) * prev_q;
                    if is_grounded_paw {
                        raw_paw_q.slerp(Quat::IDENTITY, 0.72)
                    } else {
                        raw_paw_q
                    }
                };
                let q = if k == 0 {
                    seg_q.slerp(anchor_q, 0.22)
                } else {
                    seg_q
                };
                self.set_bone(&mut out.skin_matrices, &j_names[k], live_j[k], q, Vec3::ONE);
            }
        }

        // 4. Lush 14-Bone Parallel-Transport Twist-Free Fox Tail (`tail_01..14`)
        let puff_tail = bs.get("fur_puff_tail").copied().unwrap_or(0.25) as f32;
        let n_tail = rig.tail.len().min(14);
        if n_tail >= 2 {
            let mut live_tail = Vec::with_capacity(n_tail);
            for i in 0..n_tail {
                let bname = format!("tail_{:02}", i + 1);
                live_tail.push(Self::v3(&rig.tail[i], self.rest_pos(&bname)));
            }

            let t_scale = 1.0 + 0.18 * (puff_tail - 0.25).max(0.0);
            let mut cur_q = spine_quats[0];
            for i in 0..n_tail {
                let bname = format!("tail_{:02}", i + 1);
                let next_name = format!("tail_{:02}", (i + 2).min(14));
                let prev_name = format!("tail_{:02}", i.max(1));
                let r_cur = self.rest_pos(&bname);
                let r_next = self.rest_pos(&next_name);
                let r_prev = self.rest_pos(&prev_name);
                let r_vec = if i < n_tail - 1 { r_next - r_cur } else { r_cur - r_prev };
                let l_vec = if i < n_tail - 1 {
                    live_tail[i + 1] - live_tail[i]
                } else {
                    live_tail[i] - live_tail[i.saturating_sub(1)]
                };
                let pred_vec = cur_q.act(r_vec);
                let step_q = shortest_arc_quat(pred_vec, l_vec);
                cur_q = (step_q * cur_q).normalize();
                let tip_frac = (i as f32) / ((n_tail - 1).max(1) as f32);
                let sc = 1.0 + (t_scale - 1.0) * tip_frac;
                self.set_bone(
                    &mut out.skin_matrices,
                    &bname,
                    live_tail[i],
                    cur_q,
                    Vec3::new(sc, sc, sc),
                );
            }
        }
    }
}

/// Compute per-role `(multiply_tint_rgb, emission_rgb)` matching `AdaScene3DView.swift`.
pub fn role_tint_and_emission(
    role: &str,
    right_is_near: bool,
    side_strength: f32,
    spirit_glow: f32,
) -> ([f32; 4], [f32; 4]) {
    let near_tint = [1.0, 1.0, 1.0, 1.0];
    let far_tint = [
        1.0 - 0.21 * side_strength,
        1.0 - 0.14 * side_strength,
        1.0 - 0.05 * side_strength,
        1.0,
    ];
    let torso_tint = [0.94, 0.965, 0.995, 1.0];

    let tint = match role {
        "leg_fr" | "leg_br" | "ear_r" => {
            if right_is_near { near_tint } else { far_tint }
        }
        "leg_fl" | "leg_bl" | "ear_l" => {
            if right_is_near { far_tint } else { near_tint }
        }
        "torso" => torso_tint,
        _ => near_tint,
    };

    let glow_intensity = ((spirit_glow - 0.32) * 0.12).clamp(0.008, 0.16);
    let is_spirit_part = matches!(role, "tail" | "chest_ruff" | "ear_l" | "ear_r" | "head");
    let emission = if is_spirit_part {
        [
            0.24 * glow_intensity,
            0.86 * glow_intensity,
            1.00 * glow_intensity,
            0.0,
        ]
    } else {
        [
            0.18 * glow_intensity * 0.45,
            0.72 * glow_intensity * 0.45,
            0.92 * glow_intensity * 0.45,
            0.0,
        ]
    };

    (tint, emission)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;

    #[test]
    fn test_load_real_manifest_and_solve() {
        let manifest_path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("../../assets/ada_tripo_rigged/rig_manifest.json");
        if !manifest_path.exists() {
            return;
        }
        let raw = std::fs::read_to_string(&manifest_path).unwrap();
        let manifest: TripoRigManifest = serde_json::from_str(&raw).unwrap();
        assert_eq!(manifest.bones.len(), 45);
        assert_eq!(manifest.parts.len(), 24);
        let solver = TripoRigSolver::from_manifest(&manifest);
        assert_eq!(solver.rest_pos.len(), 45);
        assert!((solver.rest_pos("head").y - 0.21524).abs() < 1e-4);
    }
}
