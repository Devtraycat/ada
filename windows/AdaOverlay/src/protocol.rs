//! Wire protocol structs for newline-delimited JSON over 127.0.0.1:47291.
//! 100% compatible with `src/ada/runtime/server.py` and macOS `BridgeClient.swift`.

use serde::{Deserialize, Serialize};
use std::collections::HashMap;

#[derive(Debug, Clone, Serialize)]
pub struct DesktopLedgePayload {
    pub id: i64,
    pub x: f64,
    /// Top surface Y in bottom-left logical coordinates (px, +Y up)
    pub y: f64,
    pub w: f64,
    #[allow(dead_code)]
    pub vx: f64,
    #[allow(dead_code)]
    pub vz: f64,
    /// "dock" | "win_top" | "win_bottom" | "ax_input" | "ui_card" | "ax_bar" | "widget"
    pub kind: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct DesktopWallPayload {
    pub id: i64,
    pub x: f64,
    /// Bottom Y in bottom-left logical coordinates (px, +Y up)
    pub y1: f64,
    /// Top Y in bottom-left logical coordinates (px, +Y up)
    pub y2: f64,
    /// "ui_divider" | "win_edge"
    pub kind: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct TelemetryPacket {
    pub screen: [f64; 2],
    pub cursor: [f64; 2],
    pub grab: bool,
    pub sck_active: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub call_target: Option<[f64; 2]>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub click_pos: Option<[f64; 2]>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub tap_ada: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub scroll_y: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub space_enter: Option<f64>,
    pub ledges: Vec<DesktopLedgePayload>,
    pub walls: Vec<DesktopWallPayload>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct SimLedgeDebug {
    #[allow(dead_code)]
    pub id: i64,
    pub x1: f64,
    pub x2: f64,
    pub z: f64,
    #[allow(dead_code)]
    pub vx: f64,
    #[allow(dead_code)]
    pub vz: f64,
    pub kind: String,
    pub solid: bool,
}

#[derive(Debug, Clone, Deserialize)]
pub struct SimWallDebug {
    #[allow(dead_code)]
    pub id: i64,
    pub x: f64,
    pub z1: f64,
    pub z2: f64,
    pub kind: String,
}

#[derive(Debug, Clone, Deserialize)]
pub struct AdaDebugState {
    pub sim_ledges: Vec<SimLedgeDebug>,
    pub sim_walls: Option<Vec<SimWallDebug>>,
    pub down_pts: Vec<Vec<f64>>,
    pub up_pts: Vec<Vec<f64>>,
    pub corner_pts: Vec<Vec<f64>>,
    pub plan_pts: Option<Vec<Vec<f64>>>,
    pub goal: Vec<f64>,
    pub final_target: Vec<f64>,
    pub min_paw_z: f64,
    pub min_all_z: f64,
    pub px: f64,
    pub pz: f64,
    #[allow(dead_code)]
    pub pitch: f64,
    #[allow(dead_code)]
    pub vx: f64,
    #[allow(dead_code)]
    pub vz: f64,
    #[allow(dead_code)]
    pub cmd_vx: f64,
    pub drop_through: bool,
    pub skill_name: String,
    pub obs_min: f64,
    pub obs_max: f64,
    pub act_norm: f64,
    pub act_max: f64,
    pub sck_active: Option<bool>,
    pub version: Option<String>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct AdaRig3D {
    #[allow(dead_code)]
    pub coord_space: Option<String>,
    pub root: Vec<f64>,
    pub body_rot: Vec<f64>,
    pub roll_pivot_y: Option<f64>,
    pub spine: Vec<Vec<f64>>,
    pub spine_rolls: Vec<f64>,
    pub neck: Vec<Vec<f64>>,
    pub head_rot: Vec<f64>,
    pub eye_rot: Vec<f64>,
    pub ear_l: Vec<f64>,
    pub ear_r: Vec<f64>,
    pub whisker_l: Option<Vec<f64>>,
    pub whisker_r: Option<Vec<f64>>,
    #[allow(dead_code)]
    pub jaw: f64,
    #[allow(dead_code)]
    pub tongue: f64,
    pub legs: HashMap<String, Vec<Vec<f64>>>,
    pub tail: Vec<Vec<f64>>,
    pub blendshapes: HashMap<String, f64>,
    #[allow(dead_code)]
    pub loaf: f64,
    #[allow(dead_code)]
    pub posture_id: String,
}

#[derive(Debug, Clone, Deserialize)]
pub struct AdaSfxEvent {
    pub name: String,
    pub vol: f64,
}

#[derive(Debug, Clone, Deserialize)]
pub struct AdaPose {
    pub bodies: HashMap<String, Vec<f64>>,
    pub sites: HashMap<String, Vec<f64>>,
    pub rig3d: Option<AdaRig3D>,
    pub facing: f64,
    #[allow(dead_code)]
    pub view_yaw: Option<f64>,
    #[allow(dead_code)]
    pub head_tilt: Option<f64>,
    #[allow(dead_code)]
    pub skill_id: Option<i32>,
    pub pounce_stage: Option<i32>,
    pub clamber: Option<bool>,
    pub wall_kick: Option<bool>,
    pub wall_kick_side: Option<f64>,
    pub surface_z: Option<f64>,
    pub h_above: Option<f64>,
    pub vz: Option<f64>,
    #[allow(dead_code)]
    pub vx: Option<f64>,
    pub land_impact: Option<f64>,
    #[allow(dead_code)]
    pub look: Vec<f64>,
    pub ppm: f64,
    pub expression: String,
    #[allow(dead_code)]
    pub ear_mode: Option<String>,
    pub micro_anim: Option<String>,
    pub micro_phase: Option<f64>,
    #[allow(dead_code)]
    pub blink: f64,
    pub state: String,
    pub grabbed: bool,
    #[allow(dead_code)]
    pub affection: Option<f64>,
    pub contacts: Option<Vec<bool>>,
    pub sfx: Option<Vec<AdaSfxEvent>>,
    pub debug: Option<AdaDebugState>,
}

/// Manifest for our 45-bone seamless auto-rigged Tripo3D Spirit Fox-Kitten bundle.
#[derive(Debug, Clone, Deserialize)]
pub struct TripoBoneDef {
    pub index: usize,
    pub name: String,
    pub rest_pos: [f64; 3],
}

#[derive(Debug, Clone, Deserialize)]
pub struct TripoPartDef {
    #[allow(dead_code)]
    pub id: usize,
    pub role: String,
    pub vertex_count: usize,
    pub index_count: usize,
    pub tex: String,
    pub stem: String,
    #[allow(dead_code)]
    pub center: [f64; 3],
}

#[derive(Debug, Clone, Deserialize)]
pub struct TripoRigManifest {
    #[allow(dead_code)]
    pub version: String,
    #[allow(dead_code)]
    pub height_m: f64,
    pub bones: Vec<TripoBoneDef>,
    pub parts: Vec<TripoPartDef>,
}
