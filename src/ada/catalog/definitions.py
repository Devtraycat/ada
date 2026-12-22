"""Complete Procedural Fox-Kitten Catalog Definitions (Sections 0–8).

Encodes every single posture (D01–D28), micro-movement (M01–M23), transition (G01–G16),
gait phase/duty table (Y01–Y09), locomotion/surface modifier (H01–H29), jump/landing phase (S01–S23),
climbing/hanging/narrow behavior (T01–T15), and balance/fall righting reflex (F01–F17) —
tuned specifically for Ada's agile Chibi Spirit Fox-Kitten anatomy!
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class BodyParams:
    """Section 0 continuous physical & biological state parameters."""

    speed: float = 0.0
    accel: float = 0.0
    turn_rate: float = 0.0
    ground_slope: float = 0.0
    friction: float = 0.85
    stiffness: float = 1.0

    # Emotional / Biological Homeostatic Parameters (0..1 or -1..1)
    arousal: float = 0.25        # 0..1 (drives pupil dilation, breathing speed, zoomies)
    pleasure: float = 0.45       # -1..1 (drives purr, slow blinks, greeting tail)
    fear: float = 0.0            # 0..1 (drives low walk H13, fur puff, airplane ears)
    fatigue: float = 0.20        # 0..1 (drives drowsy, yawn, loaf/donut/sploot sleep)
    hunger: float = 0.20         # 0..1 (subtle curiosity & sniffing M09)
    wetness: float = 0.0         # 0..1 (drives paw shake H22 & shake-off)
    health: float = 1.0          # 0..1 (healthy energetic fox-kitten)
    age: float = 0.25            # 0=kitten, 1=adult (0.25 = playful young fox-kitten)
    weight: float = 0.45         # light nimble build

    # Additional organic drives for natural living rhythm
    groom_need: float = 0.22     # 0..1
    play_hunt: float = 0.65      # 0..1
    affection: float = 0.68      # 0..1
    composure: float = 1.0       # 0..1


@dataclass(frozen=True)
class PostureSpec:
    """3D anatomical target pose specification for postures D01–D28."""

    id: str
    name: str
    pelvis_h: float = 0.142
    chest_h: float = 0.152
    spine_len: float = 0.120
    spine_arch: float = 0.0      # + = cat arch up, - = sway/bow down
    spine_roll: float = 0.0      # rad: 0=upright, pi/2=side lie, pi=supine belly-up!
    spine_yaw: float = 0.0       # rad: horizontal C-curl (donut D20, shrimp D21)
    body_pitch: float = 0.0      # rad: nose up (-), nose down (+)
    head_dx: float = 0.044
    head_dz: float = 0.090
    head_pitch: float = 0.0
    head_roll: float = 0.0
    front_paw_x: float = 0.068
    front_paw_z: float = 0.0     # offset above surface_z
    hind_paw_x: float = -0.068
    hind_paw_z: float = 0.0
    paw_spread_y: float = 0.036  # lateral 3D width
    tail_mode: str = "plume"     # plume | wrap | donut | high_q | low_stalk | drape | sploot | tuck | puff
    belly_sag: float = 0.0
    loaf_blend: float = 0.0
    view_yaw_pref: float = 0.85  # preferred 3D turn angle (-1 left, 0 front, +1 right)
    special: str = ""            # paw_raised | meerkat | wall_lean | cross_paws | face_cover | edge_dangle | box_fill


# Complete D01–D28 Posture Catalog!
POSTURE_CATALOG: dict[str, PostureSpec] = {
    "D01": PostureSpec("D01", "neutral_stand", 0.142, 0.152, 0.120, tail_mode="plume", view_yaw_pref=0.82),
    "D02": PostureSpec("D02", "alert_stand", 0.150, 0.166, 0.124, head_dz=0.104, tail_mode="high_q", view_yaw_pref=0.75),
    "D03": PostureSpec("D03", "single_paw_frozen", 0.142, 0.156, 0.120, tail_mode="low_stalk", special="paw_raised"),
    "D04": PostureSpec("D04", "meerkat_stand", 0.112, 0.228, 0.088, body_pitch=-0.38, head_dx=0.015, head_dz=0.085, front_paw_x=0.045, front_paw_z=0.145, hind_paw_x=-0.015, tail_mode="plume", view_yaw_pref=0.15, special="meerkat"),
    "D05": PostureSpec("D05", "wall_lean_stand", 0.122, 0.224, 0.095, body_pitch=-0.32, head_dx=0.024, head_dz=0.088, front_paw_x=0.095, front_paw_z=0.195, hind_paw_x=-0.025, tail_mode="plume", view_yaw_pref=0.90, special="wall_lean"),
    "D06": PostureSpec("D06", "classic_sit", 0.082, 0.168, 0.064, head_dx=0.020, head_dz=0.088, front_paw_x=0.052, hind_paw_x=-0.024, tail_mode="plume", view_yaw_pref=0.0),
    "D07": PostureSpec("D07", "tail_wrap_sit", 0.080, 0.166, 0.062, head_dx=0.018, head_dz=0.088, front_paw_x=0.046, hind_paw_x=-0.022, tail_mode="wrap", view_yaw_pref=0.0),
    "D08": PostureSpec("D08", "lazy_side_sit", 0.076, 0.156, 0.068, spine_roll=0.38, head_dx=0.022, head_dz=0.084, front_paw_x=0.050, hind_paw_x=-0.036, tail_mode="wrap", view_yaw_pref=0.25),
    "D09": PostureSpec("D09", "human_recline_sit", 0.070, 0.146, 0.070, spine_roll=0.55, body_pitch=-0.62, head_dx=0.012, head_dz=0.084, front_paw_x=0.040, front_paw_z=0.075, hind_paw_x=0.062, belly_sag=0.45, tail_mode="wrap", view_yaw_pref=0.0),
    "D10": PostureSpec("D10", "hunched_sit", 0.084, 0.136, 0.060, spine_arch=0.028, head_dx=0.014, head_dz=0.064, front_paw_x=0.040, hind_paw_x=-0.025, tail_mode="tuck", view_yaw_pref=0.20),
    "D11": PostureSpec("D11", "ready_crouch", 0.104, 0.098, 0.126, head_dx=0.052, head_dz=0.072, front_paw_x=0.078, hind_paw_x=-0.074, tail_mode="low_stalk", view_yaw_pref=0.92),
    "D12": PostureSpec("D12", "loaf", 0.068, 0.084, 0.082, head_dx=0.028, head_dz=0.074, front_paw_x=0.028, hind_paw_x=-0.028, tail_mode="wrap", loaf_blend=1.0, view_yaw_pref=0.65),
    "D13": PostureSpec("D13", "half_loaf", 0.068, 0.086, 0.086, head_dx=0.030, head_dz=0.076, front_paw_x=0.086, hind_paw_x=-0.028, tail_mode="wrap", loaf_blend=0.72, view_yaw_pref=0.65),
    "D14": PostureSpec("D14", "sphinx", 0.074, 0.098, 0.118, head_dx=0.044, head_dz=0.090, front_paw_x=0.116, hind_paw_x=-0.058, tail_mode="wrap", view_yaw_pref=0.75),
    "D15": PostureSpec("D15", "crossed_paw_sphinx", 0.074, 0.100, 0.114, head_dx=0.040, head_dz=0.092, front_paw_x=0.105, hind_paw_x=-0.056, tail_mode="wrap", view_yaw_pref=0.28, special="cross_paws"),
    "D16": PostureSpec("D16", "side_lie", 0.058, 0.062, 0.128, spine_roll=1.42, head_dx=0.046, head_dz=0.056, front_paw_x=0.112, hind_paw_x=-0.104, belly_sag=0.55, tail_mode="plume", view_yaw_pref=0.78),
    "D17": PostureSpec("D17", "full_stretch_side", 0.054, 0.056, 0.156, spine_roll=1.48, head_dx=0.060, head_dz=0.046, front_paw_x=0.152, hind_paw_x=-0.142, belly_sag=0.45, tail_mode="sploot", view_yaw_pref=0.88),
    "D18": PostureSpec("D18", "supine_belly_up", 0.060, 0.064, 0.132, spine_roll=2.95, spine_yaw=0.25, head_dx=0.042, head_dz=0.054, front_paw_x=0.065, front_paw_z=0.095, hind_paw_x=-0.065, hind_paw_z=0.092, belly_sag=0.75, tail_mode="plume", view_yaw_pref=0.45),
    "D19": PostureSpec("D19", "half_twisted_lie", 0.058, 0.066, 0.126, spine_roll=2.15, spine_yaw=0.42, head_dx=0.044, head_dz=0.058, front_paw_x=0.095, front_paw_z=0.030, hind_paw_x=-0.080, hind_paw_z=0.065, belly_sag=0.60, tail_mode="wrap", view_yaw_pref=0.55),
    "D20": PostureSpec("D20", "donut_curl", 0.056, 0.060, 0.088, spine_roll=0.65, spine_yaw=1.45, head_dx=0.015, head_dz=0.052, front_paw_x=0.032, hind_paw_x=-0.032, tail_mode="donut", loaf_blend=0.85, view_yaw_pref=0.35),
    "D21": PostureSpec("D21", "shrimp_curl", 0.058, 0.062, 0.104, spine_roll=1.35, spine_yaw=0.95, head_dx=0.028, head_dz=0.054, front_paw_x=0.058, hind_paw_x=-0.052, tail_mode="wrap", view_yaw_pref=0.55),
    "D22": PostureSpec("D22", "sploot", 0.054, 0.072, 0.144, head_dx=0.048, head_dz=0.072, front_paw_x=0.110, hind_paw_x=-0.156, belly_sag=0.40, tail_mode="sploot", view_yaw_pref=0.78),
    "D23": PostureSpec("D23", "half_sploot", 0.058, 0.076, 0.132, spine_roll=0.22, head_dx=0.045, head_dz=0.076, front_paw_x=0.102, hind_paw_x=-0.125, tail_mode="sploot", view_yaw_pref=0.72),
    "D24": PostureSpec("D24", "chin_down_lie", 0.064, 0.074, 0.124, head_dx=0.056, head_dz=0.028, head_pitch=0.32, front_paw_x=0.114, hind_paw_x=-0.066, tail_mode="wrap", view_yaw_pref=0.75),
    "D25": PostureSpec("D25", "paw_cover_face", 0.058, 0.064, 0.102, spine_roll=1.18, spine_yaw=0.70, head_dx=0.028, head_dz=0.058, front_paw_x=0.060, hind_paw_x=-0.054, tail_mode="donut", view_yaw_pref=0.35, special="face_cover"),
    "D26": PostureSpec("D26", "edge_dangle_lie", 0.068, 0.076, 0.126, head_dx=0.048, head_dz=0.068, front_paw_x=0.118, front_paw_z=-0.095, hind_paw_x=-0.062, tail_mode="drape", view_yaw_pref=0.88, special="edge_dangle"),
    "D27": PostureSpec("D27", "box_liquid_fill", 0.060, 0.068, 0.086, head_dx=0.020, head_dz=0.068, front_paw_x=0.036, hind_paw_x=-0.036, belly_sag=0.80, loaf_blend=0.95, tail_mode="donut", view_yaw_pref=0.15, special="box_fill"),
    "D28": PostureSpec("D28", "wall_lean_rest", 0.076, 0.132, 0.084, spine_roll=-0.28, head_dx=0.024, head_dz=0.082, front_paw_x=0.052, hind_paw_x=-0.036, tail_mode="wrap", view_yaw_pref=0.35),
}


@dataclass(frozen=True)
class GaitSpec:
    """Section 4 exact phase offsets (SlA, SlÖ, SğA, SğÖ) & duty cycles (Y01–Y09)."""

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
    scapula_rise: float


GAIT_CATALOG: dict[str, GaitSpec] = {
    "Y01": GaitSpec("Y01", "normal_walk", 0.00, 0.25, 0.50, 0.75, 0.65, 0.16, 0.48, 1.45, 2.2, 0.030, 0.008, 0.014),
    "Y02": GaitSpec("Y02", "sneak_stalk", 0.00, 0.25, 0.50, 0.75, 0.80, 0.08, 0.26, 1.05, 1.8, 0.018, 0.005, 0.016),
    "Y03": GaitSpec("Y03", "fox_trot", 0.00, 0.50, 0.50, 0.00, 0.50, 0.42, 0.88, 2.05, 2.1, 0.044, 0.012, 0.012),
    "Y04": GaitSpec("Y04", "pace", 0.00, 0.00, 0.50, 0.50, 0.50, 0.35, 0.70, 1.85, 2.0, 0.038, 0.010, 0.010),
    "Y05": GaitSpec("Y05", "rotary_gallop", 0.00, 0.60, 0.10, 0.50, 0.30, 0.88, 1.55, 2.65, 2.0, 0.062, 0.034, 0.016),
    "Y06": GaitSpec("Y06", "transverse_gallop", 0.00, 0.50, 0.10, 0.60, 0.30, 0.85, 1.45, 2.55, 1.9, 0.058, 0.030, 0.015),
    "Y07": GaitSpec("Y07", "half_bound", 0.00, 0.50, 0.00, 0.60, 0.25, 0.78, 1.35, 2.45, 1.9, 0.064, 0.038, 0.014),
    "Y08": GaitSpec("Y08", "full_bound", 0.00, 0.50, 0.00, 0.50, 0.25, 0.85, 1.50, 2.60, 1.9, 0.068, 0.042, 0.014),
    "Y09": GaitSpec("Y09", "pronk_hop", 0.00, 0.00, 0.00, 0.00, 0.30, 0.35, 0.95, 2.30, 1.4, 0.082, 0.024, 0.010),
}


# Catalog ID Registry (all Sections 1–8 documented & queryable for HUD + verification!)
TRANSITION_IDS: dict[str, str] = {
    "G01": "stand_to_sit", "G02": "sit_to_stand", "G03": "sit_to_lie", "G04": "stand_to_loaf",
    "G05": "sphinx_to_side", "G06": "plop_drop", "G07": "roll_over", "G08": "rise_from_lie",
    "G09": "pre_sleep_circle", "G10": "knead_biscuits", "G11": "tighten_curl", "G12": "play_bow_stretch",
    "G13": "arch_back_stretch", "G14": "hind_leg_walk_stretch", "G15": "side_full_quiver_stretch", "G16": "supine_c_stretch",
}

MICRO_IDS: dict[str, str] = {
    "M01": "calm_breath", "M02": "fast_breath", "M03": "weight_shift", "M04": "paw_micro_adjust",
    "M05": "sound_look_chain", "M06": "target_track_chain", "M07": "fox_head_tilt", "M08": "parallax_bob",
    "M09": "nose_sniff", "M10": "normal_blink", "M11": "slow_trust_blink", "M12": "pleasure_squint",
    "M13": "pupil_dilate", "M14": "third_eyelid", "M15": "single_ear_twitch", "M16": "independent_ear_swivel",
    "M17": "whisker_sweep", "M18": "tail_tip_flick", "M19": "skin_ripple", "M20": "lip_lick_swallow",
    "M21": "blep_tongue_out", "M22": "deep_sigh", "M23": "relaxed_toe_spread",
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
