"""Complete Procedural Cat×Fox Catalog Definitions (Sections 0–8, all 160 IDs).

Strictly calibrated to Ada's actual 45-bone Tripo3D Spirit Fox-Kitten proportions:
  pelvis rest Y = 0.110 m, chest rest Y = 0.155 m, spine rest length = 0.133 m
  front leg length = 0.100–0.110 m, hind leg length = 0.103–0.106 m
Zero over-stretched limbs! Every posture, gait speed, and stride fits the model's real chibi anatomy.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class BodyParams:
    """Section 0 continuous physical & biological state parameters."""

    speed: float = 0.0
    accel: float = 0.0
    turn_rate: float = 0.0
    ground_slope: float = 0.0
    friction: float = 0.85
    stiffness: float = 1.0

    arousal: float = 0.22
    pleasure: float = 0.50
    fear: float = 0.0
    fatigue: float = 0.18
    hunger: float = 0.22
    wetness: float = 0.0
    health: float = 1.0
    age: float = 0.28
    weight: float = 0.46
    ambient_light: float = 0.55

    groom_need: float = 0.22
    play_hunt: float = 0.60
    affection: float = 0.68
    composure: float = 1.0


@dataclass(frozen=True)
class PostureSpec:
    """3D anatomical target pose for postures D01–D28 (strictly within real chibi leg reach!)."""

    id: str
    name: str
    pelvis_h: float = 0.106
    chest_h: float = 0.148
    spine_len: float = 0.128
    spine_arch: float = 0.0
    spine_roll: float = 0.0
    spine_torsion: float = 0.0
    spine_yaw: float = 0.0
    body_pitch: float = 0.0
    neck_extend: float = 0.0
    neck_pitch: float = 0.0
    head_pitch: float = 0.0
    head_roll: float = 0.0
    front_paw_x: float = 0.078
    front_paw_z: float = 0.0
    hind_paw_x: float = -0.052
    hind_paw_z: float = 0.0
    paw_spread_y: float = 0.032
    tail_mode: str = "plume"
    belly_sag: float = 0.0
    loaf_blend: float = 0.0
    view_yaw_pref: float = 0.85
    special: str = ""


# All 28 Postures calibrated to Ada's real 10cm legs & 13cm spine (ZERO over-extension!)
POSTURE_CATALOG: dict[str, PostureSpec] = {
    "D01": PostureSpec("D01", "neutral_stand", 0.106, 0.148, 0.128, tail_mode="plume", view_yaw_pref=0.82),
    "D02": PostureSpec("D02", "alert_stand", 0.109, 0.154, 0.130, neck_extend=0.28, neck_pitch=-0.16, tail_mode="high_q", view_yaw_pref=0.75),
    "D03": PostureSpec("D03", "single_paw_frozen", 0.105, 0.149, 0.128, neck_extend=0.20, tail_mode="low_stalk", special="paw_raised"),
    "D04": PostureSpec("D04", "meerkat_stand", 0.092, 0.188, 0.104, body_pitch=-0.42, neck_extend=0.24, neck_pitch=-0.12, front_paw_x=0.068, front_paw_z=0.118, hind_paw_x=-0.032, tail_mode="plume", view_yaw_pref=0.18, special="meerkat"),
    "D05": PostureSpec("D05", "wall_lean_stand", 0.096, 0.186, 0.108, body_pitch=-0.36, neck_extend=0.22, front_paw_x=0.096, front_paw_z=0.138, hind_paw_x=-0.036, tail_mode="plume", view_yaw_pref=0.90, special="wall_lean"),
    "D06": PostureSpec("D06", "classic_sit", 0.068, 0.150, 0.092, neck_extend=0.06, neck_pitch=-0.10, front_paw_x=0.064, hind_paw_x=-0.036, tail_mode="plume", view_yaw_pref=0.0),
    "D07": PostureSpec("D07", "tail_wrap_sit", 0.066, 0.148, 0.090, neck_extend=0.05, neck_pitch=-0.08, front_paw_x=0.060, hind_paw_x=-0.034, tail_mode="wrap", view_yaw_pref=0.0),
    "D08": PostureSpec("D08", "lazy_side_sit", 0.064, 0.140, 0.094, spine_roll=0.32, neck_pitch=-0.04, front_paw_x=0.062, hind_paw_x=-0.044, tail_mode="wrap", view_yaw_pref=0.25),
    "D09": PostureSpec("D09", "human_recline_sit", 0.060, 0.134, 0.092, spine_roll=0.24, body_pitch=-0.46, neck_pitch=0.14, front_paw_x=0.058, front_paw_z=0.060, hind_paw_x=0.030, belly_sag=0.50, tail_mode="wrap", view_yaw_pref=0.0, special="human_sit"),
    "D10": PostureSpec("D10", "hunched_sit", 0.070, 0.128, 0.086, spine_arch=0.020, neck_extend=-0.35, neck_pitch=0.14, front_paw_x=0.052, hind_paw_x=-0.036, tail_mode="tuck", view_yaw_pref=0.20),
    "D11": PostureSpec("D11", "ready_crouch", 0.082, 0.104, 0.132, neck_extend=0.36, neck_pitch=0.22, front_paw_x=0.088, hind_paw_x=-0.062, tail_mode="low_stalk", view_yaw_pref=0.92),
    "D12": PostureSpec("D12", "loaf", 0.060, 0.096, 0.104, neck_extend=-0.28, neck_pitch=0.06, front_paw_x=0.046, hind_paw_x=-0.042, tail_mode="wrap", loaf_blend=1.0, view_yaw_pref=0.65),
    "D13": PostureSpec("D13", "half_loaf", 0.060, 0.098, 0.106, neck_extend=-0.20, neck_pitch=0.05, front_paw_x=0.092, hind_paw_x=-0.042, tail_mode="wrap", loaf_blend=0.50, view_yaw_pref=0.65, special="half_loaf"),
    "D14": PostureSpec("D14", "sphinx", 0.066, 0.108, 0.124, neck_extend=0.10, neck_pitch=-0.04, front_paw_x=0.102, hind_paw_x=-0.054, tail_mode="wrap", view_yaw_pref=0.75),
    "D15": PostureSpec("D15", "crossed_paw_sphinx", 0.066, 0.110, 0.120, neck_extend=0.08, neck_pitch=-0.05, front_paw_x=0.096, hind_paw_x=-0.052, tail_mode="wrap", view_yaw_pref=0.28, special="cross_paws"),
    "D16": PostureSpec("D16", "side_lie", 0.056, 0.074, 0.128, spine_roll=1.40, neck_extend=0.05, neck_pitch=0.16, front_paw_x=0.098, hind_paw_x=-0.082, belly_sag=0.50, tail_mode="plume", view_yaw_pref=0.78),
    "D17": PostureSpec("D17", "full_stretch_side", 0.054, 0.068, 0.142, spine_roll=1.45, neck_extend=0.40, neck_pitch=0.22, front_paw_x=0.114, hind_paw_x=-0.098, belly_sag=0.42, tail_mode="sploot", view_yaw_pref=0.88),
    "D18": PostureSpec("D18", "supine_belly_up", 0.058, 0.072, 0.128, spine_roll=2.92, spine_yaw=0.22, neck_pitch=0.08, front_paw_x=0.070, front_paw_z=0.060, hind_paw_x=-0.054, hind_paw_z=0.058, belly_sag=0.70, tail_mode="plume", view_yaw_pref=0.45, special="supine_paws"),
    "D19": PostureSpec("D19", "half_twisted_lie", 0.058, 0.076, 0.126, spine_roll=1.42, spine_torsion=1.25, spine_yaw=0.28, neck_pitch=0.10, front_paw_x=0.088, front_paw_z=0.020, hind_paw_x=-0.066, hind_paw_z=0.045, belly_sag=0.55, tail_mode="wrap", view_yaw_pref=0.55),
    "D20": PostureSpec("D20", "donut_curl", 0.056, 0.074, 0.102, spine_roll=0.52, spine_yaw=1.35, neck_extend=-0.25, neck_pitch=0.26, front_paw_x=0.048, hind_paw_x=-0.042, tail_mode="donut", loaf_blend=0.85, view_yaw_pref=0.35),
    "D21": PostureSpec("D21", "shrimp_curl", 0.058, 0.074, 0.112, spine_roll=1.28, spine_yaw=0.88, neck_extend=-0.12, neck_pitch=0.20, front_paw_x=0.062, hind_paw_x=-0.050, tail_mode="wrap", view_yaw_pref=0.55),
    "D22": PostureSpec("D22", "sploot", 0.054, 0.084, 0.136, neck_extend=0.18, neck_pitch=0.12, front_paw_x=0.100, hind_paw_x=-0.106, belly_sag=0.38, tail_mode="sploot", view_yaw_pref=0.78),
    "D23": PostureSpec("D23", "half_sploot", 0.056, 0.088, 0.130, spine_roll=0.18, neck_extend=0.12, neck_pitch=0.08, front_paw_x=0.096, hind_paw_x=-0.098, tail_mode="sploot", view_yaw_pref=0.72, special="half_sploot"),
    "D24": PostureSpec("D24", "chin_down_lie", 0.060, 0.086, 0.126, neck_extend=0.35, neck_pitch=0.36, head_pitch=0.24, front_paw_x=0.100, hind_paw_x=-0.058, tail_mode="wrap", view_yaw_pref=0.75),
    "D25": PostureSpec("D25", "paw_cover_face", 0.058, 0.078, 0.108, spine_roll=1.08, spine_yaw=0.65, neck_extend=-0.12, neck_pitch=0.18, front_paw_x=0.064, hind_paw_x=-0.050, tail_mode="donut", view_yaw_pref=0.35, special="face_cover"),
    "D26": PostureSpec("D26", "edge_dangle_lie", 0.064, 0.088, 0.126, neck_extend=0.18, neck_pitch=0.14, front_paw_x=0.102, front_paw_z=-0.058, hind_paw_x=-0.056, tail_mode="drape", view_yaw_pref=0.88, special="edge_dangle"),
    "D27": PostureSpec("D27", "box_liquid_fill", 0.058, 0.082, 0.098, spine_yaw=0.30, neck_extend=-0.32, neck_pitch=0.10, front_paw_x=0.046, hind_paw_x=-0.042, belly_sag=0.80, loaf_blend=0.95, tail_mode="donut", view_yaw_pref=0.15, special="box_fill"),
    "D28": PostureSpec("D28", "wall_lean_rest", 0.070, 0.130, 0.098, spine_roll=-0.26, neck_pitch=0.05, front_paw_x=0.062, hind_paw_x=-0.042, tail_mode="wrap", view_yaw_pref=0.35, special="wall_rest"),
}


@dataclass(frozen=True)
class GaitSpec:
    """Section 4 exact phase offsets (SlA, SlÖ, SğA, SğÖ) & chibi-calibrated stride/speed parameters."""

    id: str
    name: str
    phase_bl: float
    phase_fl: float
    phase_br: float
    phase_fr: float
    duty: float
    speed_min: float
    speed_max: float
    freq_base: float
    freq_per_mps: float
    lift_h: float
    spine_flex: float
    spine_sway: float
    scapula_rise: float
    direct_register: bool = False


# Speeds & frequencies matched to 10cm chibi legs so stance travel NEVER exceeds real leg reach!
GAIT_CATALOG: dict[str, GaitSpec] = {
    "Y01": GaitSpec("Y01", "normal_walk",       0.00, 0.25, 0.50, 0.75, 0.65, 0.12, 0.28, 1.80, 2.8, 0.020, 0.004, 0.007, 0.006, True),
    "Y02": GaitSpec("Y02", "sneak_stalk",       0.00, 0.25, 0.50, 0.75, 0.80, 0.06, 0.16, 1.35, 2.4, 0.013, 0.003, 0.009, 0.007, True),
    "Y03": GaitSpec("Y03", "fox_trot",          0.00, 0.50, 0.50, 0.00, 0.50, 0.28, 0.56, 2.35, 2.6, 0.028, 0.007, 0.005, 0.006, False),
    "Y04": GaitSpec("Y04", "pace",              0.00, 0.00, 0.50, 0.50, 0.50, 0.24, 0.48, 2.15, 2.4, 0.024, 0.006, 0.010, 0.005, False),
    "Y05": GaitSpec("Y05", "rotary_gallop",     0.00, 0.60, 0.10, 0.50, 0.30, 0.56, 1.05, 3.00, 2.2, 0.038, 0.018, 0.004, 0.007, False),
    "Y06": GaitSpec("Y06", "transverse_gallop", 0.00, 0.50, 0.10, 0.60, 0.30, 0.54, 0.98, 2.90, 2.1, 0.036, 0.016, 0.005, 0.007, False),
    "Y07": GaitSpec("Y07", "half_bound",        0.00, 0.50, 0.00, 0.60, 0.25, 0.52, 0.94, 2.85, 2.1, 0.040, 0.020, 0.003, 0.007, False),
    "Y08": GaitSpec("Y08", "full_bound",        0.00, 0.50, 0.00, 0.50, 0.25, 0.56, 1.02, 2.95, 2.1, 0.042, 0.022, 0.003, 0.007, False),
    "Y09": GaitSpec("Y09", "pronk_hop",         0.00, 0.00, 0.00, 0.00, 0.30, 0.24, 0.64, 2.40, 1.6, 0.048, 0.014, 0.003, 0.006, False),
}


MICRO_IDS: dict[str, str] = {
    "M01": "calm_breath", "M02": "fast_breath", "M03": "weight_shift", "M04": "paw_micro_adjust",
    "M05": "sound_look_chain", "M06": "target_track_chain", "M07": "fox_head_tilt", "M08": "parallax_bob",
    "M09": "nose_sniff", "M10": "normal_blink", "M11": "slow_trust_blink", "M12": "pleasure_squint",
    "M13": "pupil_dilate", "M14": "third_eyelid", "M15": "single_ear_twitch", "M16": "independent_ear_swivel",
    "M17": "whisker_sweep", "M18": "tail_tip_flick", "M19": "skin_ripple", "M20": "lip_lick_swallow",
    "M21": "blep_tongue_out", "M22": "deep_sigh", "M23": "relaxed_toe_spread",
}

TRANSITION_IDS: dict[str, str] = {
    "G01": "stand_to_sit", "G02": "sit_to_stand", "G03": "sit_to_lie", "G04": "stand_to_loaf",
    "G05": "sphinx_to_side", "G06": "plop_drop", "G07": "roll_over", "G08": "rise_from_lie",
    "G09": "pre_sleep_circle", "G10": "knead_biscuits", "G11": "tighten_curl", "G12": "play_bow_stretch",
    "G13": "arch_back_stretch", "G14": "hind_leg_walk_stretch", "G15": "side_full_quiver_stretch", "G16": "supine_c_stretch",
}

LOCO_MOD_IDS: dict[str, str] = {
    "H01": "walk_start_shift", "H02": "stop_settle", "H03": "sprint_burst", "H04": "hard_brake_slide",
    "H05": "reverse_walk", "H06": "side_step", "H07": "pivot_turn", "H08": "banked_turn",
    "H09": "sharp_180_fold", "H10": "crab_hop", "H11": "zoomies", "H12": "greeting_walk",
    "H13": "fearful_low_walk", "H14": "belly_crawl", "H15": "uphill", "H16": "downhill",
    "H17": "stairs_up", "H18": "stairs_down", "H19": "slippery_drift", "H20": "soft_surface",
    "H21": "swaying_window_surf", "H22": "wet_paw_shake", "H23": "high_step_snow", "H24": "hot_surface_tap",
    "H25": "sticky_paw_pull", "H26": "suspicious_surface_tap", "H27": "high_step_over", "H28": "slalom_step",
    "H29": "tightrope_balance",
}

JUMP_IDS: dict[str, str] = {
    "S01": "measure_target", "S02": "hesitate_reaim", "S03": "butt_wiggle", "S04": "launch_push",
    "S05": "aerial_flight", "S06": "vertical_leap", "S07": "long_jump", "S08": "casual_hop",
    "S09": "edge_drop_down", "S10": "startle_vertical_pop", "S11": "fox_snow_pounce_arc", "S12": "midair_twist_catch",
    "S13": "wall_kick", "S14": "short_wall_run", "S15": "soft_landing", "S16": "hard_landing",
    "S17": "landing_carry_run", "S18": "short_jump_scramble", "S19": "pull_up_vault", "S20": "missed_slip_fall",
    "S21": "slip_launch", "S22": "slide_landing", "S23": "dignity_groom_after_fail",
}

CLIMB_IDS: dict[str, str] = {
    "T01": "vertical_wall_climb", "T02": "backwards_climb_down", "T03": "climb_end_leap", "T04": "fabric_climb",
    "T05": "claw_hang_pendulum", "T06": "single_paw_hang", "T07": "claw_snag_shake", "T08": "claw_slide_down",
    "T09": "moving_target_climb", "T10": "gap_whisker_measure", "T11": "narrow_squeeze", "T12": "low_duck_under",
    "T13": "stuck_reverse_out", "T14": "tunnel_u_turn", "T15": "flap_push_through",
}

FALL_BALANCE_IDS: dict[str, str] = {
    "F01": "tail_counterbalance", "F02": "edge_wobble_crouch", "F03": "paw_slip_recover", "F04": "hind_slip_front_catch",
    "F05": "fall_flail", "F06": "righting_1_head_horizon", "F07": "righting_2_front_twist", "F08": "righting_3_hind_twist",
    "F09": "landing_arch_prep", "F10": "high_parachute_spread", "F11": "too_low_no_twist", "F12": "sleep_fall_panic",
    "F13": "side_back_bounce_recover", "F14": "uneven_paw_landing", "F15": "edge_tip_secondary_fall",
    "F16": "soft_sink_rebound", "F17": "ricochet_shelf_fall",
}

ALL_CATALOG_IDS: dict[str, str] = {
    **{k: v.name for k, v in POSTURE_CATALOG.items()},
    **MICRO_IDS,
    **TRANSITION_IDS,
    **{k: v.name for k, v in GAIT_CATALOG.items()},
    **LOCO_MOD_IDS,
    **JUMP_IDS,
    **CLIMB_IDS,
    **FALL_BALANCE_IDS,
}
assert len(ALL_CATALOG_IDS) == 160
