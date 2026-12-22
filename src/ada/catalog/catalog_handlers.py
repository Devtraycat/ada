"""Complete Biomechanical Handlers for ALL 160 Catalog Behaviors (G01–G16, H01–H29, S01–S23, T01–T15, F01–F17).

Instead of leaving catalog entries as unimplemented string IDs, every single transition,
locomotion/surface modifier, jump/landing phase, climb/narrow action, and balance/fall reflex
modifies a unified `PoseMod` struct applied smoothly across the 6-layer priority stack!
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math

from ada.catalog.definitions import BodyParams, PostureSpec


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _smoothstep(t: float) -> float:
    t = _clamp(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


@dataclass
class PoseMod:
    """Mutable biomechanical frame targets modified cleanly by Layers 5 -> 4 -> 3 -> 2 -> 1."""

    pelvis_h: float
    chest_h: float
    spine_len: float
    spine_arch: float
    spine_roll: float
    spine_torsion: float
    spine_yaw: float
    body_pitch: float
    neck_extend: float
    neck_pitch: float
    head_pitch: float
    head_roll: float
    belly_sag: float
    loaf_blend: float
    tail_mode: str

    # Additional expressive & kinematic modifiers
    paw_lift_scale: float = 1.0
    stride_scale: float = 1.0
    paw_spread_scale: float = 1.0
    paw_sink_z: float = 0.0
    bank_roll: float = 0.0
    yaw_spin_add: float = 0.0
    root_x_shift: float = 0.0
    root_z_shift: float = 0.0
    body_sway_z: float = 0.0          # lateral shift in character local Z
    elbows_out: float = 0.0           # H14 belly crawl / T12 low duck
    claws_out: float = 0.0
    toe_spread: float = 0.0
    whiskers_fwd: float = 0.0
    fur_puff: float = 0.0
    head_bob_z: float = 0.0
    head_poke_x: float = 0.0

    # Per-paw explicit local overrides: paw_key -> (dx, dy_up, dz_lat, claw, is_override)
    paw_override: dict[str, tuple[float, float, float, float]] = field(default_factory=dict)
    # Per-paw additive offsets: paw_key -> (dx, dy_up, dz_lat)
    paw_delta: dict[str, tuple[float, float, float]] = field(default_factory=dict)
    # Per-paw tuck factor (0=normal, 1=tucked under body)
    paw_tuck: dict[str, float] = field(default_factory=lambda: {"fl": 0.0, "fr": 0.0, "bl": 0.0, "br": 0.0})

    @classmethod
    def from_posture(cls, spec: PostureSpec) -> "PoseMod":
        tuck = {"fl": spec.loaf_blend, "fr": spec.loaf_blend, "bl": spec.loaf_blend, "br": spec.loaf_blend}
        if spec.special == "half_loaf":
            tuck = {"fl": 0.0, "fr": 0.95, "bl": 0.92, "br": 0.92}
        return cls(
            pelvis_h=spec.pelvis_h,
            chest_h=spec.chest_h,
            spine_len=spec.spine_len,
            spine_arch=spec.spine_arch,
            spine_roll=spec.spine_roll,
            spine_torsion=spec.spine_torsion,
            spine_yaw=spec.spine_yaw,
            body_pitch=spec.body_pitch,
            neck_extend=spec.neck_extend,
            neck_pitch=spec.neck_pitch,
            head_pitch=spec.head_pitch,
            head_roll=spec.head_roll,
            belly_sag=spec.belly_sag,
            loaf_blend=spec.loaf_blend,
            tail_mode=spec.tail_mode,
            paw_tuck=tuck,
        )


# ==============================================================================
# SECTION 3: ALL 16 POSTURE TRANSITIONS (G01–G16)
# ==============================================================================
def apply_transition_G(tr: str, tp: float, t: float, mod: PoseMod) -> None:
    """Apply exact biomechanical multi-phase posture transition G01–G16."""
    p = _clamp(tp, 0.0, 1.0)
    s = _smoothstep(p)
    bell = math.sin(p * math.pi)

    if tr == "G01":
        # Ayakta -> Oturma: pelvis descends FIRST (0..0.65), front paws step slightly back, chest rises!
        p_hind = _smoothstep(p / 0.72)
        p_front = _smoothstep((p - 0.18) / 0.82)
        mod.pelvis_h = _lerp(0.112, 0.068, p_hind)
        mod.chest_h = _lerp(0.156, 0.162, p_front)
        mod.spine_len = _lerp(0.124, 0.074, p_hind)
        mod.neck_pitch = _lerp(0.0, -0.14, p_front)
        mod.paw_delta["fl"] = (-0.016 * p_front, 0.012 * math.sin(p_front * math.pi), 0.0)
        mod.paw_delta["fr"] = (-0.016 * p_front, 0.012 * math.sin(max(0.0, p_front - 0.15) * math.pi), 0.0)
    elif tr == "G02":
        # Oturma -> Ayakta: weight shifts forward first (0..0.45), then pelvis rises!
        p_fwd = _smoothstep(p / 0.50)
        p_rise = _smoothstep((p - 0.25) / 0.75)
        mod.root_x_shift += 0.018 * math.sin(p * math.pi)
        mod.chest_h = _lerp(0.162, 0.148, p_fwd * (1.0 - p_rise))
        mod.pelvis_h = _lerp(0.068, 0.112, p_rise)
        mod.spine_len = _lerp(0.074, 0.124, p_rise)
        mod.neck_extend = _lerp(0.10, 0.28 * bell, 1.0)
    elif tr == "G03":
        # Oturma -> Yatma: front paws slide smoothly forward, chest lowers into sphinx/lie!
        p_slide = _smoothstep(p / 0.85)
        mod.pelvis_h = _lerp(0.068, 0.062, s)
        mod.chest_h = _lerp(0.162, 0.102, p_slide)
        mod.spine_len = _lerp(0.074, 0.122, p_slide)
        mod.paw_delta["fl"] = (0.052 * p_slide, 0.004 * bell, 0.0)
        mod.paw_delta["fr"] = (0.048 * p_slide, 0.004 * bell, 0.0)
    elif tr == "G04":
        # Ayakta -> Somun: 4 legs fold sequentially FL -> FR -> BL -> BR!
        t_fl = _smoothstep(p / 0.35)
        t_fr = _smoothstep((p - 0.20) / 0.35)
        t_bl = _smoothstep((p - 0.42) / 0.35)
        t_br = _smoothstep((p - 0.58) / 0.38)
        mod.pelvis_h = _lerp(0.112, 0.058, 0.5 * (t_bl + t_br))
        mod.chest_h = _lerp(0.156, 0.092, 0.5 * (t_fl + t_fr))
        mod.spine_len = _lerp(0.124, 0.094, s)
        mod.loaf_blend = s
        mod.paw_tuck = {"fl": t_fl, "fr": t_fr, "bl": t_bl, "br": t_br}
        mod.neck_extend = _lerp(0.0, -0.35, s)
    elif tr == "G05":
        # Sfenks -> Yan yatma: pelvis flops sideways first, then shoulders follow!
        p_hip = _smoothstep(p / 0.65)
        p_sh = _smoothstep((p - 0.28) / 0.72)
        mod.pelvis_h = _lerp(0.064, 0.054, p_hip)
        mod.chest_h = _lerp(0.106, 0.068, p_sh)
        mod.spine_roll = 1.42 * p_sh
        mod.spine_torsion = 1.42 * (p_hip - p_sh)
        mod.belly_sag = 0.55 * s
    elif tr == "G06":
        # Kendini yere bırakma (küt diye!): quick gravity flop with damped bounce!
        drop = _smoothstep(min(1.0, p / 0.52))
        bounce = math.sin(max(0.0, (p - 0.52) / 0.48) * math.pi * 2.0) * math.exp(-max(0.0, p - 0.52) * 5.0)
        mod.pelvis_h = _lerp(0.112, 0.052, drop) + 0.008 * abs(bounce)
        mod.chest_h = _lerp(0.156, 0.064, drop) + 0.010 * abs(bounce)
        mod.spine_roll = 1.46 * drop + 0.14 * bounce
        mod.belly_sag = 0.60 * drop
    elif tr == "G07":
        # Yuvarlanma: rolls smoothly from one side across belly-up supine to opposite side!
        mod.pelvis_h = 0.056
        mod.chest_h = 0.066
        mod.spine_roll = _lerp(1.38, -1.38, s) if p < 0.5 else _lerp(1.38, 1.38 + math.pi * 2.0, s)
        # Smooth continuous 360-deg playful belly roll:
        mod.spine_roll = 1.42 + s * (math.pi * 2.0)
        mod.spine_yaw = 0.28 * bell
        mod.belly_sag = 0.70
        mod.paw_delta["fl"] = (0.01, 0.055 * bell, 0.015 * bell)
        mod.paw_delta["fr"] = (0.01, 0.055 * bell, -0.015 * bell)
        mod.paw_delta["bl"] = (-0.01, 0.050 * bell, 0.015 * bell)
        mod.paw_delta["br"] = (-0.01, 0.050 * bell, -0.015 * bell)
    elif tr == "G08":
        # Yatıştan kalkma: HEAD lifts first -> FRONT pushes chest up -> HIND rises last!
        p_head = _smoothstep(p / 0.32)
        p_front = _smoothstep((p - 0.22) / 0.45)
        p_hind = _smoothstep((p - 0.52) / 0.48)
        mod.spine_roll = _lerp(1.38, 0.0, p_front)
        mod.neck_pitch = _lerp(0.28, -0.10, p_head)
        mod.chest_h = _lerp(0.068, 0.156, p_front)
        mod.pelvis_h = _lerp(0.056, 0.112, p_hind)
        mod.spine_len = _lerp(0.118, 0.124, p_hind)
        mod.loaf_blend = 1.0 - p_front
    elif tr == "G09":
        # Yatmadan önce dönme: 1.5–2.5 shrinking circles with tiny paws stepping!
        turns = 1.75
        mod.yaw_spin_add = p * turns * 2.0 * math.pi
        shrink = 1.0 - 0.55 * s
        mod.pelvis_h = _lerp(0.108, 0.076, s)
        mod.chest_h = _lerp(0.146, 0.102, s)
        mod.spine_yaw = 0.42 + 0.35 * s
        step_l = max(0.0, math.sin(p * 20.0)) * 0.018 * shrink
        step_r = max(0.0, math.sin(p * 20.0 + math.pi)) * 0.018 * shrink
        mod.paw_delta["fl"] = (0.0, step_l, 0.0)
        mod.paw_delta["fr"] = (0.0, step_r, 0.0)
        mod.paw_delta["bl"] = (0.0, step_r * 0.8, 0.0)
        mod.paw_delta["br"] = (0.0, step_l * 0.8, 0.0)
    elif tr == "G10":
        # Yatmadan önce yoğurma (making biscuits): alternating front paws press + wide toes!
        k_l = (t * 2.1) % 1.0
        k_r = (t * 2.1 + 0.5) % 1.0
        lift_l = math.sin(k_l * math.pi) * 0.024 if k_l < 0.48 else 0.0
        lift_r = math.sin(k_r * math.pi) * 0.024 if k_r < 0.48 else 0.0
        mod.pelvis_h = 0.088
        mod.chest_h = 0.116 - 0.006 * math.sin(t * 4.2 * math.pi)
        mod.neck_pitch = 0.22
        mod.toe_spread = 0.90
        mod.claws_out = 0.35
        mod.paw_delta["fl"] = (0.016, lift_l, 0.0)
        mod.paw_delta["fr"] = (0.016, lift_r, 0.0)
    elif tr == "G11":
        # Kıvrılmayı sıkılaştırma: head tucks deeper, C-curl tightens, tail pulls over nose!
        mod.pelvis_h = 0.054
        mod.chest_h = 0.064
        mod.spine_roll = _lerp(0.55, 0.72, s)
        mod.spine_yaw = _lerp(1.10, 1.62, s)
        mod.spine_len = _lerp(0.104, 0.086, s)
        mod.neck_extend = _lerp(-0.15, -0.45, s)
        mod.neck_pitch = _lerp(0.18, 0.38, s)
        mod.tail_mode = "donut"
    elif tr == "G12":
        # Ön esneme (yay / play-bow): chest drops low to floor, pelvis high, front paws stretch far forward!
        mod.pelvis_h = 0.114 + 0.014 * bell
        mod.chest_h = 0.150 - 0.076 * bell
        mod.spine_len = 0.124 + 0.034 * bell
        mod.spine_arch = -0.020 * bell
        mod.neck_extend = 0.52 * bell
        mod.neck_pitch = 0.24 * bell
        mod.toe_spread = 1.0 * bell
        mod.claws_out = 0.50 * bell
        mod.paw_delta["fl"] = (0.082 * bell, 0.0, 0.0)
        mod.paw_delta["fr"] = (0.082 * bell, 0.0, 0.0)
    elif tr == "G13":
        # Kambur esneme (Halloween arch on tiptoes — paws stay planted on floor!):
        mod.pelvis_h = 0.114 + 0.010 * bell
        mod.chest_h = 0.156 + 0.008 * bell
        mod.spine_len = 0.120 - 0.032 * bell
        mod.spine_arch = 0.048 * bell
        mod.neck_extend = -0.22 * bell
        mod.neck_pitch = 0.30 * bell
        mod.tail_mode = "high_q"
        mod.paw_delta["fl"] = (-0.016 * bell, 0.0, 0.0)
        mod.paw_delta["fr"] = (-0.016 * bell, 0.0, 0.0)
        mod.paw_delta["bl"] = (0.016 * bell, 0.0, 0.0)
        mod.paw_delta["br"] = (0.016 * bell, 0.0, 0.0)
    elif tr == "G14":
        # Arka bacak esnemesi: smoothly extends left hind leg straight behind while standing!
        mod.pelvis_h = 0.110 + 0.008 * bell
        mod.spine_len = 0.124 + 0.014 * bell
        mod.toe_spread = 0.85 * bell
        mod.paw_delta["bl"] = (-0.095 * bell, 0.022 * bell, 0.0)
    elif tr == "G15":
        # Yan yatarak tam gerinme: quivering maximum horizontal elongation!
        quiv = math.sin(t * 38.0) * 0.004 * bell
        mod.pelvis_h = 0.052
        mod.chest_h = 0.062
        mod.spine_roll = 1.48
        mod.spine_len = 0.130 + 0.036 * bell + quiv
        mod.neck_extend = 0.55 * bell
        mod.toe_spread = 1.0 * bell
        mod.paw_delta["fl"] = (0.055 * bell + quiv, 0.0, 0.0)
        mod.paw_delta["fr"] = (0.050 * bell - quiv, 0.0, 0.0)
        mod.paw_delta["bl"] = (-0.062 * bell + quiv, 0.0, 0.0)
        mod.paw_delta["br"] = (-0.058 * bell - quiv, 0.0, 0.0)
    elif tr == "G16":
        # Sırtüstü gerinip bükülme (C-stretch belly-up!):
        mod.pelvis_h = 0.056
        mod.chest_h = 0.066
        mod.spine_roll = 2.95
        mod.spine_yaw = 0.65 * bell
        mod.spine_len = 0.132 + 0.022 * bell
        mod.belly_sag = 0.75
        mod.toe_spread = 0.90 * bell
        mod.paw_delta["fl"] = (0.038 * bell, 0.065, 0.020 * bell)
        mod.paw_delta["fr"] = (0.038 * bell, 0.065, -0.020 * bell)


# ==============================================================================
# SECTION 5: ALL 29 SPEED, DIRECTION & SURFACE MODIFIERS (H01–H29)
# ==============================================================================
def apply_loco_mod_H(h_id: str, t: float, phase: float, vx: float, params: BodyParams, mod: PoseMod) -> None:
    """Apply real biomechanical adjustments for ALL H01–H29 modifiers."""
    if not h_id:
        return

    if h_id == "H01":
        # Yürümeye başlama: anticipatory weight shift before first step!
        s = math.sin(_clamp(phase, 0.0, 1.0) * math.pi)
        mod.root_x_shift += 0.014 * s
        mod.chest_h -= 0.008 * s
        mod.neck_extend += 0.18 * s
    elif h_id == "H02":
        # Durma: subtle damped inertial overshoot then settle back!
        overshoot = math.sin(_clamp(phase, 0.0, 1.0) * math.pi * 1.5) * math.exp(-phase * 3.0)
        mod.root_x_shift += 0.016 * overshoot
        mod.body_pitch += 0.08 * overshoot
        mod.pelvis_h -= 0.008 * max(0.0, -overshoot)
    elif h_id == "H03":
        # Depar: explosive low-drive sprint burst, hind push, paw slip!
        mod.pelvis_h -= 0.014
        mod.chest_h -= 0.022
        mod.spine_len += 0.026
        mod.neck_extend += 0.45
        mod.neck_pitch += 0.18
        mod.stride_scale = 1.32
        mod.claws_out = 0.75
    elif h_id == "H04":
        # Ani fren: front legs brace forward, pelvis drops low, slide!
        mod.pelvis_h = 0.072
        mod.chest_h = 0.132
        mod.body_pitch = -0.22
        mod.paw_delta["fl"] = (0.048, 0.0, 0.0)
        mod.paw_delta["fr"] = (0.044, 0.0, 0.0)
        mod.paw_delta["bl"] = (0.020, 0.0, 0.0)
        mod.paw_delta["br"] = (0.020, 0.0, 0.0)
        mod.claws_out = 0.85
    elif h_id == "H05":
        # Geri yürüme: cautious short rear steps, lowered tail, chin slightly tucked!
        mod.pelvis_h -= 0.012
        mod.chest_h -= 0.008
        mod.neck_extend = -0.22
        mod.stride_scale = 0.55
        mod.paw_lift_scale = 0.75
        mod.tail_mode = "low_stalk"
    elif h_id == "H06":
        # Yan adım: crossing legs laterally!
        cross = math.sin(t * 7.5) * 0.028
        mod.body_sway_z += cross * 0.4
        mod.paw_delta["fl"] = (0.0, max(0.0, cross) * 0.8, -cross)
        mod.paw_delta["fr"] = (0.0, max(0.0, -cross) * 0.8, cross)
        mod.paw_delta["bl"] = (0.0, max(0.0, -cross) * 0.8, cross)
        mod.paw_delta["br"] = (0.0, max(0.0, cross) * 0.8, -cross)
    elif h_id == "H07":
        # Yerinde dönme: front paws step around while hind paws pivot!
        mod.yaw_spin_add = _smoothstep(phase) * math.pi
        step = abs(math.sin(t * 10.0)) * 0.020
        mod.paw_delta["fl"] = (0.0, step, 0.012)
        mod.paw_delta["fr"] = (0.0, 0.020 - step, -0.012)
    elif h_id == "H08":
        # Koşarken dönüş: body banks inward, tail swings outward as counterweight!
        bank = _clamp(params.turn_rate * 0.25, -0.38, 0.38)
        if abs(bank) < 0.05:
            bank = 0.26 * math.sin(t * 3.0)
        mod.bank_roll = bank
        mod.spine_yaw = bank * 0.65
    elif h_id == "H09":
        # Keskin 180°: spine folds tightly into U-turn!
        s = math.sin(_clamp(phase, 0.0, 1.0) * math.pi)
        mod.spine_yaw = 1.15 * s
        mod.spine_len -= 0.028 * s
        mod.bank_roll = 0.38 * s
        mod.yaw_spin_add = _smoothstep(phase) * math.pi
    elif h_id == "H10":
        # Yengeç sekmesi: high arched Halloween sideways hop!
        hop = abs(math.sin(t * 9.5)) * 0.042
        mod.spine_arch = 0.048
        mod.pelvis_h = 0.132 + hop
        mod.chest_h = 0.168 + hop
        mod.spine_len = 0.104
        mod.fur_puff = 1.0
        mod.tail_mode = "puff"
    elif h_id == "H11":
        # Delilik koşusu (zoomies!): wild speed, high spine flex, bouncy energy!
        mod.spine_len += 0.018 * math.sin(t * 16.0)
        mod.stride_scale = 1.28
        mod.paw_lift_scale = 1.35
        mod.bank_roll = math.sin(t * 7.0) * 0.22
        mod.fur_puff = 0.45
    elif h_id == "H12":
        # Selam yürüyüşü: proud head, light jaunty step, vertical question-mark tail!
        mod.chest_h += 0.008
        mod.neck_pitch = -0.18
        mod.tail_mode = "high_q"
        mod.paw_lift_scale = 1.15
    elif h_id == "H13":
        # Korkulu yürüyüş: low slung, fast nervous steps, flattened ears, tucked tail!
        mod.pelvis_h = 0.076
        mod.chest_h = 0.098
        mod.spine_len = 0.134
        mod.neck_extend = -0.25
        mod.neck_pitch = 0.20
        mod.tail_mode = "tuck"
        mod.fur_puff = 0.55
    elif h_id == "H14":
        # Karın sürtünerek sürünme: ultra-low belly crawl, elbows splayed outward!
        mod.pelvis_h = 0.056
        mod.chest_h = 0.068
        mod.spine_len = 0.140
        mod.neck_extend = 0.50
        mod.neck_pitch = 0.34
        mod.elbows_out = 1.0
        mod.paw_spread_scale = 1.45
        mod.paw_lift_scale = 0.45
        mod.tail_mode = "low_stalk"
    elif h_id == "H15":
        # Yokuş yukarı: body pitches up to match slope, stronger hind drive!
        slope = max(0.22, abs(params.ground_slope))
        mod.body_pitch = -slope
        mod.pelvis_h -= 0.012
        mod.chest_h += 0.018
        mod.stride_scale = 1.12
    elif h_id == "H16":
        # Yokuş aşağı: front legs brake, pelvis rides higher!
        slope = max(0.22, abs(params.ground_slope))
        mod.body_pitch = slope
        mod.pelvis_h += 0.016
        mod.chest_h -= 0.016
        mod.stride_scale = 0.85
    elif h_id == "H17":
        # Merdiven çıkma: front reach high, rhythmic stair climb pitch!
        step_wave = math.sin(t * 10.0)
        mod.body_pitch = -0.28
        mod.paw_lift_scale = 1.85
        mod.chest_h += 0.018 + 0.012 * max(0.0, step_wave)
        mod.pelvis_h += 0.012 * max(0.0, -step_wave)
    elif h_id == "H18":
        # Merdiven inme: head looks down at next step, front paws reach down first!
        mod.body_pitch = 0.26
        mod.neck_pitch = 0.36
        mod.head_pitch = 0.24
        mod.paw_delta["fl"] = (0.020, -0.018, 0.0)
        mod.paw_delta["fr"] = (0.016, -0.014, 0.0)
    elif h_id == "H19":
        # Kaygan zemin: wheelspin paws, splayed wide stance, drift!
        mod.paw_spread_scale = 1.42
        mod.pelvis_h -= 0.018
        mod.chest_h -= 0.014
        mod.claws_out = 0.90
        slip = math.sin(t * 18.0) * 0.025
        mod.paw_delta["bl"] = (slip, 0.0, 0.010)
        mod.paw_delta["br"] = (-slip, 0.0, -0.010)
    elif h_id == "H20":
        # Yumuşak zemin: paws sink deeper into cushion, higher lift to clear!
        mod.paw_sink_z = 0.014
        mod.paw_lift_scale = 1.65
        mod.pelvis_h -= 0.010
        mod.chest_h -= 0.010
    elif h_id == "H21":
        # Sallanan / hareketli zemin (window surf!): low wide balanced stance!
        mod.pelvis_h = 0.084
        mod.chest_h = 0.110
        mod.paw_spread_scale = 1.38
        mod.claws_out = 0.65
        mod.body_sway_z += math.sin(t * 5.0) * 0.012
    elif h_id == "H22":
        # Islak zemin: disgusted rapid paw flick cleanly OUTSIDE chest!
        flick = math.sin(t * 32.0) * 0.016
        mod.paw_override["fl"] = (0.116 + flick, 0.056 + abs(flick) * 0.4, -0.048, 0.0)
        mod.head_roll = -0.14
        mod.paw_lift_scale = 1.35
    elif h_id == "H23":
        # Kar / uzun çim: high bounding prance lift!
        mod.paw_lift_scale = 2.10
        mod.pelvis_h += 0.012
        mod.chest_h += 0.014
    elif h_id == "H24":
        # Sıcak zemin: rapid alternating quick-contact hops!
        for idx_p, pk in enumerate(("fl", "fr", "bl", "br")):
            hop = max(0.0, math.sin(t * 19.0 + idx_p * 1.55)) * 0.036
            mod.paw_delta[pk] = (0.0, hop, 0.0)
        mod.pelvis_h += 0.008
    elif h_id == "H25":
        # Yapışkan yüzey: hesitant delayed lift, high tug & shake!
        cyc = (t * 2.2) % 1.0
        if cyc < 0.45:
            mod.paw_override["fl"] = (0.056, 0.002, -0.032, 0.2)
            mod.chest_h += 0.012 * (cyc / 0.45)
        else:
            sh = math.sin(t * 34.0) * 0.015
            mod.paw_override["fl"] = (0.114 + sh, 0.060, -0.048, 0.0)
    elif h_id == "H26":
        # Şüpheli yüzeyi yoklama: 2-3 cautious front-paw taps clearly out front!
        tap = max(0.0, math.sin(t * 8.0)) * 0.034
        mod.neck_extend = 0.35
        mod.neck_pitch = 0.26
        mod.paw_override["fl"] = (0.118, tap, -0.042, 0.0)
    elif h_id == "H27":
        # Engelin üstünden atlamadan geçme: exaggerated front-then-hind high step!
        s_f = max(0.0, math.sin(t * 5.0)) * 0.058
        s_b = max(0.0, math.sin(t * 5.0 - 1.4)) * 0.055
        mod.paw_delta["fl"] = (0.018, s_f, 0.0)
        mod.paw_delta["bl"] = (0.012, s_b, 0.0)
    elif h_id == "H28":
        # Nesneler arasında slalom: smooth S-weave spine & careful paw targeting!
        weave = math.sin(t * 4.5)
        mod.spine_yaw = 0.42 * weave
        mod.body_sway_z += 0.022 * weave
        mod.bank_roll = 0.16 * weave
    elif h_id == "H29":
        # Dar kirişte yürüme: tightrope single-line paws (spread -> 0) + active tail balance!
        mod.paw_spread_scale = 0.15
        mod.pelvis_h -= 0.010
        mod.chest_h -= 0.008
        mod.body_sway_z += math.sin(t * 4.0) * 0.006
        mod.tail_mode = "plume"


# ==============================================================================
# SECTION 6: ALL 23 JUMP & LANDING PHASES (S01–S23)
# ==============================================================================
def apply_jump_S(s_id: str, phase: float, t: float, vz: float, mod: PoseMod) -> None:
    """Apply exact kinematic pose modifiers for ALL S01–S23 jump/landing behaviors."""
    if not s_id:
        return
    p = _clamp(phase, 0.0, 1.0)
    bell = math.sin(p * math.pi)

    if s_id == "S01":
        # Hedef ölçme: low crouch, upward gaze, parallax head bob (M08)!
        mod.pelvis_h = 0.088
        mod.chest_h = 0.102
        mod.neck_extend = 0.42
        mod.neck_pitch = -0.22
        mod.head_bob_z = math.sin(t * 8.5) * 0.011
        mod.head_poke_x = math.cos(t * 4.25) * 0.007
        mod.whiskers_fwd = 0.85
    elif s_id == "S02":
        # Tereddüt: crouches down to jump, pauses/aborts, rises slightly & re-aims!
        dip = math.sin(p * math.pi * 2.0)
        mod.pelvis_h = 0.098 - 0.018 * abs(dip)
        mod.chest_h = 0.122 - 0.028 * abs(dip)
        mod.neck_pitch = -0.15 + 0.12 * dip
        mod.paw_delta["fl"] = (0.010 * dip, 0.008 * max(0.0, dip), 0.0)
    elif s_id == "S03":
        # Popo sallama: chest low, pelvis high & swaying side-to-side, hind paws stepping!
        mod.pelvis_h = 0.118
        mod.chest_h = 0.088
        mod.spine_len = 0.118
        mod.neck_extend = 0.45
        mod.neck_pitch = 0.15
        wig = math.sin(t * 20.0)
        mod.body_sway_z = wig * 0.016
        mod.paw_delta["bl"] = (0.0, max(0.0, wig) * 0.014, 0.0)
        mod.paw_delta["br"] = (0.0, max(0.0, -wig) * 0.014, 0.0)
        mod.whiskers_fwd = 0.90
    elif s_id == "S04":
        # Explosive coiled feline launch: deep spring coil -> snapping full extension!
        mod.pelvis_h = _lerp(0.074, 0.142, p)
        mod.chest_h = _lerp(0.086, 0.192, p)
        mod.spine_len = _lerp(0.106, 0.154, p)
        mod.spine_arch = _lerp(0.024, -0.012, p)
        mod.body_pitch = -0.46 * p
        mod.neck_extend = 0.48
        mod.claws_out = 0.78
    elif s_id == "S05":
        # Uçuş: sleek agile spine elongation at apex, dynamic nose-up/down pitch!
        vz_n = _clamp(vz / 2.3, -1.0, 1.0)
        mod.spine_len = 0.148 + 0.012 * (1.0 - abs(vz_n))
        mod.spine_arch = 0.026 * max(0.0, -vz_n)
        mod.body_pitch = -0.40 * vz_n
        mod.neck_extend = 0.45
    elif s_id == "S06":
        # Dikey zıplama: agile vertical reach with both front paws clear of chest ruff!
        mod.body_pitch = -0.68
        mod.chest_h = 0.195
        mod.pelvis_h = 0.105
        mod.spine_len = 0.148
        mod.paw_override["fl"] = (0.128, 0.190, -0.048, 0.65)
        mod.paw_override["fr"] = (0.128, 0.190, 0.048, 0.65)
    elif s_id == "S07":
        # Uzun atlama: horizontal aerodynamic stretch, straight balancing tail!
        mod.spine_len = 0.156
        mod.body_pitch = -0.10
        mod.neck_extend = 0.65
        mod.tail_mode = "sploot"
    elif s_id == "S08":
        # Küçük hop: relaxed short bounce!
        mod.pelvis_h += 0.018 * bell
        mod.chest_h += 0.022 * bell
        mod.spine_len += 0.010 * bell
    elif s_id == "S09":
        # Aşağı atlama: front hangs down over ledge edge to shorten drop distance!
        mod.body_pitch = 0.55
        mod.pelvis_h = 0.135
        mod.chest_h = 0.072
        mod.neck_pitch = 0.35
        mod.paw_override["fl"] = (0.112, -0.055, -0.026, 0.0)
        mod.paw_override["fr"] = (0.112, -0.055, 0.026, 0.0)
    elif s_id == "S10":
        # İrkilme zıplaması: straight vertical pop, arched back, full fur puff!
        mod.spine_arch = 0.050
        mod.pelvis_h = 0.136
        mod.chest_h = 0.168
        mod.spine_len = 0.102
        mod.fur_puff = 1.0
        mod.tail_mode = "puff"
        mod.paw_spread_scale = 1.30
    elif s_id == "S11":
        # Avın üstüne yay çizme (Fox snow-pounce!): dramatic agile arc, front paws diving together cleanly!
        mod.spine_arch = 0.036 * bell
        mod.body_pitch = _lerp(-0.48, 0.46, p)
        mod.paw_override["fl"] = (0.124, 0.036 + 0.068 * (1.0 - p), -0.036, 0.55)
        mod.paw_override["fr"] = (0.124, 0.036 + 0.068 * (1.0 - p), 0.036, 0.55)
    elif s_id == "S12":
        # Havada yakalama: acrobatic midair torso twist + both front paws reaching & clapping cleanly outside chest!
        mod.spine_roll = 0.68 * bell
        mod.spine_torsion = -0.58 * bell
        mod.body_pitch = -0.38
        mod.paw_override["fl"] = (0.128, 0.168, -0.032, 0.85)
        mod.paw_override["fr"] = (0.128, 0.168, 0.032, 0.85)
    elif s_id == "S13":
        # Duvardan sekme (wall kick): compressed against wall, explosive kick!
        mod.body_pitch = -0.58
        mod.spine_len = 0.112
        mod.claws_out = 0.90
    elif s_id == "S14":
        # Duvarda kısa koşu (2-4 vertical steps):
        mod.body_pitch = -1.05
        mod.spine_len = 0.132
        mod.claws_out = 0.95
    elif s_id == "S15":
        # Yumuşak iniş: front absorbs first, then hind, elastic spine wave!
        mod.chest_h -= 0.028 * bell
        mod.pelvis_h -= 0.020 * math.sin(max(0.0, p - 0.18) * math.pi)
        mod.spine_arch = 0.018 * bell
    elif s_id == "S16":
        # Sert iniş: deep chest compression near floor, noticeable head dip rebound!
        mod.chest_h -= 0.052 * bell
        mod.pelvis_h -= 0.042 * bell
        mod.head_bob_z = -0.022 * bell
        mod.neck_pitch = 0.30 * bell
        mod.paw_spread_scale = 1.25
    elif s_id == "S17":
        # İniş sonrası koşuya devam: sleek forward lean preserving momentum!
        mod.chest_h -= 0.014 * bell
        mod.spine_len += 0.018 * bell
        mod.neck_extend = 0.35
    elif s_id == "S18":
        # Kenara kısa düşen atlayış: front claws hooked on rim, hind legs frantically scrambling!
        scram = math.sin(t * 28.0) * 0.028
        mod.body_pitch = -0.55
        mod.claws_out = 1.0
        mod.paw_override["fl"] = (0.098, 0.165, -0.032, 1.0)
        mod.paw_override["fr"] = (0.098, 0.165, 0.032, 1.0)
        mod.paw_override["bl"] = (-0.068, 0.018 + scram, -0.034, 0.8)
        mod.paw_override["br"] = (-0.068, 0.018 - scram, 0.034, 0.8)
    elif s_id == "S19":
        # Kendini yukarı çekme (pull-up vault): claws pull chest over edge, hind boosts!
        mod.body_pitch = _lerp(-0.52, -0.08, p)
        mod.chest_h = _lerp(0.110, 0.158, p)
        mod.pelvis_h = _lerp(0.068, 0.112, p)
        mod.claws_out = 1.0 - p
    elif s_id == "S20":
        # Atlayışı kaçırma: claws scrape off edge, sudden downward flail!
        mod.body_pitch = 0.32
        mod.spine_roll = 0.45 * math.sin(t * 14.0)
        mod.claws_out = 1.0
        mod.fur_puff = 0.65
    elif s_id == "S21":
        # Kayan nesneden sıçrama: hind legs slip backward losing thrust!
        mod.pelvis_h -= 0.024
        mod.paw_delta["bl"] = (-0.055 * bell, 0.0, 0.0)
        mod.paw_delta["br"] = (-0.055 * bell, 0.0, 0.0)
        mod.claws_out = 0.90
    elif s_id == "S22":
        # İnişte nesneyle kayma: braced paws sliding forward with drift!
        mod.pelvis_h = 0.078
        mod.chest_h = 0.114
        mod.body_pitch = -0.18
        mod.paw_spread_scale = 1.32
        mod.paw_delta["fl"] = (0.042, 0.0, 0.0)
        mod.paw_delta["fr"] = (0.042, 0.0, 0.0)
    elif s_id == "S23":
        # Başarısızlık sonrası bozuntu: composed sit + clean nonchalant paw lick (outside chest ruff!)
        mod.pelvis_h = 0.068
        mod.chest_h = 0.156
        mod.spine_len = 0.080
        mod.neck_pitch = 0.34
        mod.head_pitch = 0.18
        mod.head_roll = 0.14
        mod.paw_override["fl"] = (0.124, 0.118 + math.sin(t * 7.5) * 0.010, -0.046, 0.0)


# ==============================================================================
# SECTION 7: ALL 15 CLIMB, HANG & NARROW SPACE BEHAVIORS (T01–T15)
# ==============================================================================
def apply_climb_T(t_id: str, phase: float, t: float, mod: PoseMod) -> None:
    """Apply exact biomechanical poses for ALL T01–T15 climb/hang/narrow actions."""
    if not t_id:
        return
    p = _clamp(phase, 0.0, 1.0)
    cyc = math.sin(t * 12.0)

    if t_id == "T01":
        # Ağaca / direğe tırmanma: vertical torso, front paws hook alternately, hind pair pushes together!
        mod.body_pitch = -1.25
        mod.spine_len = 0.128 + 0.022 * cyc
        mod.claws_out = 1.0
        mod.paw_override["fl"] = (0.088, 0.175 + 0.024 * max(0.0, cyc), -0.036, 1.0)
        mod.paw_override["fr"] = (0.088, 0.175 + 0.024 * max(0.0, -cyc), 0.036, 1.0)
        mod.paw_override["bl"] = (-0.025, 0.055 + 0.028 * max(0.0, -cyc), -0.038, 1.0)
        mod.paw_override["br"] = (-0.025, 0.055 + 0.028 * max(0.0, -cyc), 0.038, 1.0)
    elif t_id == "T02":
        # Geri geri inme: vertical head-up, tail-down careful reverse steps!
        mod.body_pitch = -1.18
        mod.neck_pitch = 0.42
        mod.head_pitch = 0.30
        mod.claws_out = 1.0
        mod.tail_mode = "drape"
        mod.paw_delta["bl"] = (0.0, -0.022 * max(0.0, cyc), 0.0)
        mod.paw_delta["br"] = (0.0, -0.022 * max(0.0, -cyc), 0.0)
    elif t_id == "T03":
        # İnişte son atlayış: twists torso around & leaps cleanly off!
        mod.body_pitch = _lerp(-0.90, 0.35, p)
        mod.spine_roll = math.sin(p * math.pi) * 0.85
        mod.spine_len = 0.142
    elif t_id == "T04":
        # Perdeye tırmanma: climbing with pendular fabric sag sway!
        sway = math.sin(t * 4.5) * 0.028
        mod.body_pitch = -1.12
        mod.body_sway_z = sway
        mod.spine_roll = sway * 4.0
        mod.claws_out = 1.0
    elif t_id == "T05":
        # Tırnakla asılı kalma: hanging pendulum by both front claws!
        pend = math.sin(t * 4.8) * 0.24
        mod.body_pitch = -1.30 + pend
        mod.spine_len = 0.148
        mod.claws_out = 1.0
        mod.paw_override["fl"] = (0.070, 0.220, -0.032, 1.0)
        mod.paw_override["fr"] = (0.070, 0.220, 0.032, 1.0)
        mod.paw_override["bl"] = (-0.020 + pend * 0.04, 0.015, -0.032, 0.3)
        mod.paw_override["br"] = (-0.020 + pend * 0.04, 0.015, 0.032, 0.3)
    elif t_id == "T06":
        # Tek patiyle asılma: one front paw hooked, other 3 searching frantically!
        mod.body_pitch = -1.25
        mod.spine_roll = 0.42 + math.sin(t * 7.0) * 0.18
        mod.claws_out = 1.0
        mod.paw_override["fl"] = (0.072, 0.225, -0.022, 1.0)
        mod.paw_override["fr"] = (0.088 + math.sin(t * 15.0) * 0.025, 0.165 + math.cos(t * 15.0) * 0.025, 0.045, 0.9)
        mod.paw_override["bl"] = (-0.025, 0.030 + math.sin(t * 18.0) * 0.022, -0.035, 0.7)
        mod.paw_override["br"] = (-0.025, 0.030 - math.sin(t * 18.0) * 0.022, 0.035, 0.7)
    elif t_id == "T07":
        # Tırnak takılması: front paw pinned while body pulls back & yanks/shakes!
        tug = math.sin(t * 22.0) * 0.018
        mod.root_x_shift = -0.024 + tug
        mod.chest_h += 0.012
        mod.neck_pitch = 0.34
        mod.paw_override["fl"] = (0.102, 0.004, -0.030, 1.0)
    elif t_id == "T08":
        # Kayarak inme: vertical braced claws sliding down with friction shiver!
        shiv = math.sin(t * 42.0) * 0.004
        mod.body_pitch = -1.15
        mod.spine_len = 0.146
        mod.root_x_shift = shiv
        mod.claws_out = 1.0
    elif t_id == "T09":
        # Omuza / sırta tırmanma: agile climb adjusting to moving perch!
        mod.body_pitch = -0.95 + math.sin(t * 5.0) * 0.14
        mod.spine_yaw = math.sin(t * 4.0) * 0.22
        mod.claws_out = 0.90
    elif t_id == "T10":
        # Dar aralık ölçme: head pokes forward/sideways probing with wide whiskers!
        mod.pelvis_h = 0.092
        mod.chest_h = 0.112
        mod.neck_extend = 0.65
        mod.head_poke_x = 0.018 * math.sin(t * 5.5)
        mod.head_roll = 0.18 * math.sin(t * 3.8)
        mod.whiskers_fwd = 1.0
    elif t_id == "T11":
        # Aralıktan süzülme: sequential narrowing head -> shoulders -> torso -> pelvis!
        mod.pelvis_h = 0.072
        mod.chest_h = 0.080
        mod.spine_len = 0.152
        mod.neck_extend = 0.60
        mod.neck_pitch = 0.28
        mod.paw_spread_scale = 0.55
        mod.elbows_out = 0.45
    elif t_id == "T12":
        # Alçak engel altından geçme: flattened belly crawl ducking low!
        mod.pelvis_h = 0.056
        mod.chest_h = 0.064
        mod.spine_len = 0.144
        mod.neck_extend = 0.52
        mod.neck_pitch = 0.36
        mod.elbows_out = 0.90
        mod.paw_spread_scale = 1.35
    elif t_id == "T13":
        # Sıkışıp geri çıkma: struggling reverse wriggle back-out!
        wrig = math.sin(t * 14.0)
        mod.pelvis_h = 0.074
        mod.chest_h = 0.084
        mod.spine_yaw = 0.25 * wrig
        mod.root_x_shift = -0.016 * abs(wrig)
        mod.stride_scale = 0.50
    elif t_id == "T14":
        # Tünelde dönme: extreme U-shaped spinal fold inside tight space!
        s = math.sin(p * math.pi)
        mod.pelvis_h = 0.070
        mod.chest_h = 0.082
        mod.spine_yaw = 1.65 * s
        mod.spine_len = 0.095
        mod.yaw_spin_add = _smoothstep(p) * math.pi
    elif t_id == "T15":
        # Kedi kapısından geçme: head pushes forward first, then spine ducks as flap sweeps back!
        p_push = math.sin(min(1.0, p / 0.45) * math.pi)
        p_back = math.sin(max(0.0, (p - 0.35) / 0.65) * math.pi)
        mod.neck_extend = 0.55 * p_push
        mod.head_pitch = -0.18 * p_push + 0.12 * p_back
        mod.chest_h -= 0.022 * p_back
        mod.pelvis_h -= 0.018 * p_back


# ==============================================================================
# SECTION 8: ALL 17 BALANCE & FALL REFLEXES (F01–F17)
# ==============================================================================
def apply_balance_fall_F(f_id: str, phase: float, t: float, mod: PoseMod) -> None:
    """Apply Layer-1 reflex modifiers for ALL F01–F17 balance & fall behaviors."""
    if not f_id:
        return
    p = _clamp(phase, 0.0, 1.0)
    bell = math.sin(p * math.pi)

    if f_id == "F01":
        # Hafif denge kaybı: counter-tilt + rapid tail counterbalance whip!
        mod.bank_roll = 0.20 * math.sin(t * 11.0)
        mod.paw_spread_scale = 1.22
        mod.tail_mode = "plume"
    elif f_id == "F02":
        # Kenarda sallanma: instant low crouch, gripping claws, careful lean back!
        mod.pelvis_h = 0.078
        mod.chest_h = 0.100
        mod.root_x_shift = -0.016
        mod.claws_out = 0.90
        mod.paw_spread_scale = 1.32
    elif f_id == "F03":
        # Tek patinin boşa gitmesi: instant yank-back & replant of slipping paw!
        mod.paw_override["fl"] = (0.092 - 0.042 * p, 0.048 * bell, -0.032, 0.85)
        mod.chest_h -= 0.016 * bell
        mod.bank_roll = -0.18 * bell
    elif f_id == "F04":
        # İki arka bacağın kayması: front claws lock tightly while hindquarters dip!
        mod.pelvis_h = 0.055
        mod.chest_h = 0.132
        mod.body_pitch = -0.45
        mod.claws_out = 1.0
        mod.paw_override["fl"] = (0.088, 0.002, -0.034, 1.0)
        mod.paw_override["fr"] = (0.088, 0.002, 0.034, 1.0)
        mod.paw_delta["bl"] = (-0.045, -0.035, 0.0)
        mod.paw_delta["br"] = (-0.045, -0.035, 0.0)
    elif f_id == "F05":
        # Tutunamayıp düşme: wide splayed legs, open claws, midair flailing!
        flail = math.sin(t * 24.0) * 0.025
        mod.claws_out = 1.0
        mod.toe_spread = 1.0
        mod.fur_puff = 0.80
        mod.paw_spread_scale = 1.55
        mod.paw_delta["fl"] = (flail, 0.025, 0.015)
        mod.paw_delta["fr"] = (-flail, 0.025, -0.015)
        mod.paw_delta["bl"] = (-flail, 0.020, 0.015)
        mod.paw_delta["br"] = (flail, 0.020, -0.015)
    elif f_id == "F06":
        # Düzelme 1: algılama — head locks instantly to horizontal while body is still inverted!
        mod.spine_roll = math.pi * 0.92
        mod.head_roll = -math.pi * 0.55
        mod.neck_extend = 0.25
    elif f_id == "F07":
        # Düzelme 2: ön gövde — front paws tuck tight for low inertia & front half twists FIRST!
        mod.spine_roll = _lerp(math.pi, 0.15, p)
        mod.spine_torsion = _lerp(0.0, math.pi * 0.78, p)
        mod.paw_tuck["fl"] = 0.75
        mod.paw_tuck["fr"] = 0.75
        mod.paw_spread_scale = 1.35
    elif f_id == "F08":
        # Düzelme 3: arka gövde — hind half twists to catch up while tail counter-spins!
        mod.spine_roll = 0.08
        mod.spine_torsion = _lerp(math.pi * 0.78, 0.0, p)
        mod.paw_tuck["bl"] = 0.65 * (1.0 - p)
        mod.paw_tuck["br"] = 0.65 * (1.0 - p)
    elif f_id == "F09":
        # İnişe hazırlık: arched shock-absorber back, all 4 legs extending straight down!
        mod.spine_arch = 0.036
        mod.spine_roll = 0.0
        mod.spine_torsion = 0.0
        mod.paw_delta["fl"] = (0.025, -0.026, 0.0)
        mod.paw_delta["fr"] = (0.025, -0.026, 0.0)
        mod.paw_delta["bl"] = (-0.015, -0.024, 0.0)
        mod.paw_delta["br"] = (-0.015, -0.024, 0.0)
    elif f_id == "F10":
        # Yüksekten paraşüt duruşu: body flat, all 4 limbs spread wide horizontally!
        mod.pelvis_h = 0.095
        mod.chest_h = 0.105
        mod.spine_len = 0.148
        mod.spine_arch = -0.014
        mod.paw_spread_scale = 2.10
        mod.toe_spread = 1.0
    elif f_id == "F11":
        # Çok alçaktan düşme (<30 cm): twist incomplete (lands sideways ~75 deg)!
        mod.spine_roll = _lerp(math.pi, 1.30, p)
        mod.spine_torsion = 0.35
    elif f_id == "F12":
        # Uykuda düşme: sleepy curl -> sudden startle wake panic twist!
        if p < 0.35:
            mod.spine_roll = 1.45
            mod.spine_yaw = 1.15
        else:
            q = (p - 0.35) / 0.65
            mod.spine_roll = _lerp(1.45, 0.0, q)
            mod.spine_yaw = _lerp(1.15, 0.0, q)
            mod.fur_puff = 0.85
            mod.claws_out = 0.90
    elif f_id == "F13":
        # Yan / sırt üstü çarpma: elastic bounce + rapid roll back to all 4 paws!
        bounce = math.sin(min(1.0, p / 0.45) * math.pi) * 0.032
        mod.spine_roll = _lerp(1.55, 0.0, _smoothstep(max(0.0, (p - 0.25) / 0.75)))
        mod.root_z_shift = bounce
        mod.pelvis_h = _lerp(0.056, 0.112, p)
        mod.chest_h = _lerp(0.068, 0.156, p)
    elif f_id == "F14":
        # Eşit olmayan yüzeye iniş: left & right / front & hind paws adapt to stepped heights!
        mod.paw_delta["fl"] = (0.0, 0.032, 0.0)
        mod.paw_delta["fr"] = (0.0, -0.012, 0.0)
        mod.paw_delta["bl"] = (0.0, 0.018, 0.0)
        mod.paw_delta["br"] = (0.0, -0.018, 0.0)
        mod.bank_roll = -0.14
    elif f_id == "F15":
        # Kenara denk gelen iniş: tipping roll off ledge into secondary drop!
        mod.spine_roll = _lerp(0.15, 1.25, p)
        mod.body_pitch = 0.38 * p
        mod.claws_out = 0.85
    elif f_id == "F16":
        # Yumuşak yüzeye düşme: deep plush sink + soft elastic rebound!
        sink = -0.044 * math.sin(min(1.0, p / 0.55) * math.pi) + 0.018 * math.sin(max(0.0, (p - 0.55) / 0.45) * math.pi)
        mod.root_z_shift = sink
        mod.paw_sink_z = max(0.0, -sink)
    elif f_id == "F17":
        # Çarpa çarpa düşme: ricochet tumble deflecting off shelves!
        mod.spine_roll = math.sin(p * math.pi * 3.0) * 1.45
        mod.body_pitch = math.cos(p * math.pi * 2.5) * 0.55
        mod.claws_out = 0.85
        mod.fur_puff = 0.75
