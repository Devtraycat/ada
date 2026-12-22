"""Ada v0.8.0 Context-True Organic Feline Ethology Engine (`behavior_mind.py`).

Strict biological believability:
- Grounded episodes ONLY execute behaviors that match Ada's REAL physical surroundings!
  * Wall climbs/leans ONLY trigger when an actual vertical UI wall is right beside Ada.
  * Narrow tightrope / edge-dangle ONLY trigger on real narrow bars / high shelf edges.
  * Overhang duck/squeeze ONLY triggers under a real overhanging window/shelf.
  * Box-fill ONLY triggers inside small card/input ledges.
  * Falling/righting/parachute reflexes (F05–F17) and jumps (S04–S20) NEVER fake-play on a flat floor;
    they run ONLY from real ballistic flight & gravity in `skeleton_3d.py`!
- Calm, serene, unhurried feline pacing (2.5–6.0s rests, gentle transitions, purposeful strolls).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import random

from ada.catalog.definitions import BodyParams
from ada.sim.world import LedgeSurface, WallSurface


@dataclass
class EpisodeBeat:
    """One calm, physically grounded beat inside a coherent feline episode."""

    kind: str
    catalog_id: str
    duration: float
    posture_id: str = "D01"
    gait_id: str = ""
    loco_mod_id: str = ""
    transition_id: str = ""
    action_id: str = ""
    reflex_id: str = ""
    micro_id: str = ""
    micro_anim: str = "none"
    expression: str = "normal"
    ear_mode: str = "normal"
    vx_scale: float = 0.0
    view_yaw_mode: str = "side"
    head_tilt: float = 0.0
    sound_offset: float = 0.0
    launch_kind: str = ""
    launch_dx: float = 0.0
    launch_dz: float = 0.0


@dataclass
class DesktopAffordances:
    """Real physical context perceived around Ada on the macOS desktop."""

    on_ledge: bool
    ledge_width: float
    near_left_edge: bool
    near_right_edge: bool
    edge_dist: float
    is_narrow_beam: bool
    is_box_card: bool
    is_dock_soft: bool
    is_glass_slick: bool
    is_novel_surface: bool
    wall_nearby: WallSurface | None
    wall_dir: float
    low_overhang: bool
    stepped_shelf: bool
    high_perch: bool
    cursor_overhead: bool
    cursor_close: bool
    cursor_fast: bool


class FelineEpisodePlanner:
    """Generates calm, physically grounded, context-true feline episodes."""

    def __init__(self, seed: int = 1337) -> None:
        self.rng = random.Random(seed)
        self.mood: str = "CURIOUS_EXPLORE"
        self._mood_t: float = 0.0
        self._mood_dur: float = 22.0
        self._visited_ledge_ids: set[int] = set()
        self._usage_counts: dict[str, int] = {}
        self._recent_episodes: list[str] = []

    def mark_used(self, cid: str) -> None:
        if cid:
            self._usage_counts[cid] = self._usage_counts.get(cid, 0) + 1

    def novelty_weight(self, ids: list[str]) -> float:
        if not ids:
            return 1.0
        avg_use = sum(self._usage_counts.get(cid, 0) for cid in ids) / float(len(ids))
        return 1.0 / (1.0 + 0.50 * avg_use)

    def scan_affordances(
        self,
        ax: float,
        az: float,
        standing: LedgeSurface | None,
        ledges: list[LedgeSurface],
        walls: list[WallSurface],
        cx: float,
        cz: float,
        c_spd: float,
    ) -> DesktopAffordances:
        on_l = standing is not None
        l_w = (standing.x_max - standing.x_min) if standing is not None else 4.8
        d_left = (ax - standing.x_min) if standing is not None else ax
        d_right = (standing.x_max - ax) if standing is not None else (5.0 - ax)
        edge_d = min(d_left, d_right)

        is_novel = False
        if standing is not None and standing.ledge_id not in self._visited_ledge_ids:
            self._visited_ledge_ids.add(standing.ledge_id)
            is_novel = True

        near_w: WallSurface | None = None
        w_dir = 1.0
        best_wd = 0.24
        for w in walls:
            if w.z_min - 0.08 <= az <= w.z_max + 0.08:
                d = abs(w.x - ax)
                if d < best_wd:
                    best_wd = d
                    near_w = w
                    w_dir = 1.0 if w.x >= ax else -1.0

        cur_z = standing.z_top if standing is not None else 0.0
        low_ov = any(
            l.active and (standing is None or l.ledge_id != standing.ledge_id)
            and (l.x_min - 0.10 <= ax <= l.x_max + 0.10)
            and (0.16 <= (l.z_top - cur_z) <= 0.40)
            for l in ledges
        )
        stepped = any(
            l.active and (standing is None or l.ledge_id != standing.ledge_id)
            and (0.08 <= abs(l.z_top - cur_z) <= 0.30)
            and min(abs(l.x_min - ax), abs(l.x_max - ax)) < 0.45
            for l in ledges
        )

        dist_c = math.hypot(cx - ax, cz - (az + 0.08))
        return DesktopAffordances(
            on_ledge=on_l,
            ledge_width=l_w,
            near_left_edge=d_left < 0.20,
            near_right_edge=d_right < 0.20,
            edge_dist=edge_d,
            is_narrow_beam=on_l and l_w < 0.40,
            is_box_card=on_l and (0.22 <= l_w <= 0.58) and (standing.kind in ("ax_input", "ui_card")),
            is_dock_soft=on_l and standing.kind == "dock",
            is_glass_slick=on_l and standing.kind == "win_top",
            is_novel_surface=is_novel,
            wall_nearby=near_w,
            wall_dir=w_dir,
            low_overhang=low_ov,
            stepped_shelf=stepped,
            high_perch=cur_z > 0.34,
            cursor_overhead=(cz > az + 0.28 and dist_c < 1.35),
            cursor_close=(dist_c < 0.52),
            cursor_fast=(c_spd > 1.35 and dist_c < 1.5),
        )

    def update_mood(self, dt: float, params: BodyParams, aff: DesktopAffordances, cursor_idle_s: float) -> str:
        self._mood_t += dt
        if params.fear > 0.45:
            self.mood = "CAUTIOUS_REFLEX"
            self._mood_t = 0.0
            self._mood_dur = 7.0
            return self.mood
        if self._mood_t < self._mood_dur:
            return self.mood

        scores = {
            "CURIOUS_EXPLORE": 0.48 + 0.35 * (1.0 - params.fatigue) + (0.28 if aff.is_novel_surface or aff.wall_nearby else 0.0),
            "HUNTER_PLAY": 0.22 + 0.85 * params.play_hunt * (1.0 - 0.65 * params.fatigue) + (0.22 if aff.cursor_overhead else 0.0),
            "SOCIAL_AFFECTION": 0.28 + 0.72 * max(0.0, params.pleasure) + 0.42 * params.affection + (0.25 if aff.cursor_close else 0.0),
            "COZY_REST_SLEEP": -0.05 + 1.25 * params.fatigue + (0.35 if cursor_idle_s > 6.0 else 0.0) + (0.25 if aff.is_box_card or aff.is_dock_soft else 0.0),
            "GROOM_COMPOSURE": -0.05 + 1.05 * params.groom_need + 0.35 * (1.0 - params.composure),
            "CAUTIOUS_REFLEX": 0.05 + 0.25 * params.arousal + (0.28 if aff.is_narrow_beam else 0.0),
        }
        scores[self.mood] -= 0.25
        mx = max(scores.values())
        items = list(scores.items())
        weights = [math.exp((v - mx) / 0.30) for _, v in items]
        self.mood = self.rng.choices([k for k, _ in items], weights=weights, k=1)[0]
        self._mood_t = 0.0
        self._mood_dur = self.rng.uniform(18.0, 34.0)
        return self.mood

    def choose_episode(
        self,
        params: BodyParams,
        aff: DesktopAffordances,
        facing: float,
    ) -> tuple[str, list[EpisodeBeat]]:
        """Choose ONLY physically truthful, calm, natural feline episodes for Ada's exact spot."""
        candidates: list[tuple[str, float, list[EpisodeBeat]]] = []
        f = facing if abs(facing) > 0.5 else 1.0

        def add(name: str, base_score: float, beats: list[EpisodeBeat]) -> None:
            ids = [b.catalog_id for b in beats]
            sc = base_score * self.novelty_weight(ids)
            if name in self._recent_episodes[-3:]:
                sc *= 0.18
            if sc > 0.01:
                candidates.append((name, sc, beats))

        m_exp = 0.38 if self.mood == "CURIOUS_EXPLORE" else 0.0
        m_play = 0.45 if self.mood == "HUNTER_PLAY" else 0.0
        m_soc = 0.48 if self.mood == "SOCIAL_AFFECTION" else 0.0
        m_cozy = 0.55 if self.mood == "COZY_REST_SLEEP" else 0.0

        # ==================================================================
        # A. ALWAYS-NATURAL GROUNDED FELINE EPISODES (Calm, Believable Cat Life!)
        # ==================================================================

        # 1. Serene watching & subtle curiosity (D07 -> M05 sound glance -> D14/D15 sphinx)
        add("calm_sphinx_watch", 0.65 + m_exp + m_soc, [
            EpisodeBeat("posture", "D07", 3.6, posture_id="D07", expression="normal", view_yaw_mode="front"),
            EpisodeBeat("micro", "M05", 1.5, posture_id="D07", micro_id="M05", sound_offset=0.85 * f, expression="curious", ear_mode="perk", view_yaw_mode="front"),
            EpisodeBeat("posture", "D14", 3.8, posture_id="D14", micro_id="M11", expression="happy", view_yaw_mode="three_quarter"),
        ])

        # 2. Affectionate greeting stroll -> soft trust flop -> belly roll -> gentle stretch
        add("greeting_flop_roll", 0.58 + m_soc + (0.35 if aff.cursor_close else 0.0), [
            EpisodeBeat("loco_mod", "H12", 2.2, posture_id="D01", gait_id="Y01", loco_mod_id="H12", vx_scale=0.18 * f, expression="happy"),
            EpisodeBeat("transition", "G06", 0.95, posture_id="D16", transition_id="G06", expression="happy"),
            EpisodeBeat("transition", "G07", 1.8, posture_id="D18", transition_id="G07", expression="happy", ear_mode="sleepy"),
            EpisodeBeat("posture", "D18", 3.6, posture_id="D18", micro_id="M11", expression="happy", ear_mode="sleepy"),
            EpisodeBeat("transition", "G16", 1.5, posture_id="D18", transition_id="G16", expression="happy"),
            EpisodeBeat("transition", "G08", 1.0, posture_id="D01", transition_id="G08", expression="normal"),
        ])

        # 3. Quirky relaxed sitting (side hip sit -> human sit blep -> crossed-paw sphinx)
        add("lazy_sit_variety", 0.56 + m_soc + m_cozy, [
            EpisodeBeat("posture", "D08", 3.4, posture_id="D08", micro_id="M12", expression="happy", view_yaw_mode="front"),
            EpisodeBeat("posture", "D09", 3.2, posture_id="D09", micro_id="M21", expression="happy", view_yaw_mode="front"),
            EpisodeBeat("posture", "D15", 3.4, posture_id="D15", micro_id="M23", expression="happy", view_yaw_mode="front"),
        ])

        # 4. Cozy loaf & full cat wake-up stretch (G04 -> D12/D13 -> G08 -> G12 -> G13 -> G14)
        add("cozy_loaf_and_stretch", 0.60 + m_cozy, [
            EpisodeBeat("transition", "G04", 1.1, posture_id="D12", transition_id="G04", expression="sleepy"),
            EpisodeBeat("posture", "D12", 4.5, posture_id="D12", micro_id="M12", expression="sleepy", ear_mode="sleepy"),
            EpisodeBeat("posture", "D13", 3.5, posture_id="D13", micro_id="M22", expression="sleepy", ear_mode="sleepy"),
            EpisodeBeat("transition", "G08", 1.0, posture_id="D01", transition_id="G08", expression="normal"),
            EpisodeBeat("transition", "G12", 1.3, posture_id="D01", transition_id="G12", expression="happy", ear_mode="airplane"),
            EpisodeBeat("transition", "G13", 1.2, posture_id="D01", transition_id="G13", expression="normal", ear_mode="perk"),
            EpisodeBeat("transition", "G14", 1.1, posture_id="D01", transition_id="G14", expression="normal"),
        ])

        # 5. Pre-sleep circling -> making biscuits -> sploot / chin-down rest
        add("knead_and_sploot_rest", 0.54 + m_cozy + (0.28 if aff.is_dock_soft else 0.0), [
            EpisodeBeat("transition", "G09", 2.0, posture_id="D01", transition_id="G09", expression="sleepy"),
            EpisodeBeat("transition", "G10", 2.4, posture_id="D11", transition_id="G10", micro_anim="knead", expression="happy"),
            EpisodeBeat("posture", "D22", 4.2, posture_id="D22", micro_id="M22", expression="sleepy", ear_mode="sleepy"),
            EpisodeBeat("posture", "D23", 3.4, posture_id="D23", expression="sleepy", ear_mode="sleepy"),
            EpisodeBeat("posture", "D24", 3.8, posture_id="D24", expression="sleepy", ear_mode="sleepy"),
        ])

        # 6. Cozy curled nap (shrimp -> tighten curl -> donut / paw-over-face -> quiver stretch)
        add("curled_donut_nap", 0.56 + m_cozy, [
            EpisodeBeat("posture", "D21", 3.4, posture_id="D21", expression="sleepy", ear_mode="sleepy"),
            EpisodeBeat("transition", "G11", 1.3, posture_id="D20", transition_id="G11", expression="sleepy", ear_mode="sleepy"),
            EpisodeBeat("posture", "D20", 4.8, posture_id="D20", micro_id="M14", expression="sleepy", ear_mode="sleepy"),
            EpisodeBeat("posture", "D25", 3.6, posture_id="D25", expression="sleepy", ear_mode="sleepy"),
            EpisodeBeat("transition", "G15", 1.5, posture_id="D17", transition_id="G15", expression="happy"),
            EpisodeBeat("transition", "G08", 1.0, posture_id="D01", transition_id="G08", expression="normal"),
        ])

        # 7. Side-lie half-twisted lazy stretch
        add("sphinx_to_side_lazy", 0.50 + m_cozy + m_soc, [
            EpisodeBeat("posture", "D14", 2.6, posture_id="D14", micro_id="M07", head_tilt=0.18 * f, expression="curious"),
            EpisodeBeat("transition", "G05", 1.0, posture_id="D16", transition_id="G05", expression="happy"),
            EpisodeBeat("posture", "D19", 3.8, posture_id="D19", expression="sleepy", ear_mode="sleepy"),
            EpisodeBeat("posture", "D17", 3.4, posture_id="D17", expression="sleepy", ear_mode="sleepy"),
            EpisodeBeat("transition", "G08", 1.0, posture_id="D01", transition_id="G08", expression="normal"),
        ])

        # 8. Curious gentle stroll & sniffing (calm Y01 walk -> M09 sniff -> D02 alert look)
        add("gentle_patrol_sniff", 0.62 + m_exp, [
            EpisodeBeat("gait", "Y01", 2.4, posture_id="D01", gait_id="Y01", vx_scale=0.19 * f, expression="normal"),
            EpisodeBeat("micro", "M09", 1.6, posture_id="D01", micro_id="M09", micro_anim="sniff", expression="curious", ear_mode="perk"),
            EpisodeBeat("posture", "D02", 2.0, posture_id="D02", expression="curious", ear_mode="perk"),
        ])

        # 9. Agile Cat Pounce & Elastic Rebound (Real ballistic S11 Fox Snow-Pounce arc!)
        if aff.ledge_width > 0.62:
            add("agile_pounce_combo", 0.66 + m_play + 0.20 * m_exp, [
                EpisodeBeat("gait", "Y02", 1.35, posture_id="D11", gait_id="Y02", vx_scale=0.14 * f, expression="curious", ear_mode="perk"),
                EpisodeBeat("action", "S03", 0.55, posture_id="D11", action_id="S03", micro_anim="wiggle", expression="curious", ear_mode="perk"),
                EpisodeBeat("action", "S11", 0.95, posture_id="D01", action_id="S11", launch_kind="S11", launch_dx=0.34 * f, launch_dz=0.0, expression="happy", ear_mode="perk"),
                EpisodeBeat("posture", "D02", 1.1, posture_id="D02", expression="happy", ear_mode="perk"),
            ])

        # 10. Agile Sprint -> Claw-Skid Brake -> Snappy 180° U-Turn -> Bounding Return Dash!
        if aff.ledge_width > 1.10 and params.fatigue < 0.60:
            add("agile_sprint_skid_pivot", 0.62 + m_play + 0.15 * m_exp, [
                EpisodeBeat("loco_mod", "H03", 1.05, posture_id="D01", gait_id="Y05", loco_mod_id="H03", vx_scale=0.80 * f, ear_mode="airplane"),
                EpisodeBeat("loco_mod", "H04", 0.52, posture_id="D11", loco_mod_id="H04", vx_scale=0.08 * f, expression="surprised"),
                EpisodeBeat("loco_mod", "H09", 0.58, posture_id="D01", loco_mod_id="H09", expression="wide", ear_mode="perk"),
                EpisodeBeat("gait", "Y08", 1.05, posture_id="D01", gait_id="Y08", vx_scale=-0.76 * f, expression="happy", ear_mode="airplane"),
                EpisodeBeat("loco_mod", "H02", 0.55, posture_id="D02", loco_mod_id="H02", expression="happy", ear_mode="perk"),
            ])

        # 11. Nimble Crab-Hop & Spring-Pop Play Dance (H10 sideways arch bounce + S08 mini-leap!)
        if aff.ledge_width > 0.72 and params.fatigue < 0.55:
            add("agile_crab_play_hop", 0.54 + m_play, [
                EpisodeBeat("loco_mod", "H10", 1.15, posture_id="D02", gait_id="Y09", loco_mod_id="H10", vx_scale=0.42 * f, expression="wide", ear_mode="airplane", view_yaw_mode="three_quarter"),
                EpisodeBeat("action", "S08", 0.85, posture_id="D01", action_id="S08", launch_kind="S08", launch_dx=-0.26 * f, launch_dz=0.0, expression="happy", ear_mode="perk"),
                EpisodeBeat("posture", "D03", 1.0, posture_id="D03", expression="curious", ear_mode="perk"),
            ])

        # 12. AN19 Playful Bunny-Kick Roll (N05) & AN20 Tail-Chase Spin (N17)!
        add("bunny_kick_play", 0.46 + m_play, [
            EpisodeBeat("transition", "G06", 0.75, posture_id="D16", transition_id="G06", expression="happy"),
            EpisodeBeat("action", "N05", 1.85, posture_id="D16", action_id="N05", expression="happy", ear_mode="airplane"),
            EpisodeBeat("transition", "G08", 0.85, posture_id="D01", transition_id="G08", expression="normal"),
        ])

        add("tail_chase_play", 0.42 + m_play, [
            EpisodeBeat("micro", "M18", 0.70, posture_id="D02", micro_id="M18", expression="curious", ear_mode="perk"),
            EpisodeBeat("action", "N17", 2.20, posture_id="D01", action_id="N17", expression="happy", ear_mode="perk"),
            EpisodeBeat("transition", "G06", 0.80, posture_id="D16", transition_id="G06", expression="happy"),
            EpisodeBeat("transition", "G08", 0.85, posture_id="D01", transition_id="G08", expression="normal"),
        ])

        # 13. AN23 Hind-Leg Ear Scratch (O09) -> blissful pause -> composed sit!
        add("hind_leg_ear_scratch", 0.52 + (0.45 if self.mood == "GROOM_COMPOSURE" else 0.0), [
            EpisodeBeat("posture", "D06", 0.7, posture_id="D06", view_yaw_mode="three_quarter"),
            EpisodeBeat("action", "O09", 1.9, posture_id="D06", action_id="O09", expression="happy", ear_mode="sleepy", view_yaw_mode="three_quarter"),
            EpisodeBeat("micro", "M20", 1.0, posture_id="D06", micro_id="M20", expression="normal", view_yaw_mode="front"),
        ])

        # 14. Playful stalk & nimble fox-trot
        if aff.ledge_width > 0.75:
            add("playful_stalk_trot", 0.44 + m_play, [
                EpisodeBeat("gait", "Y02", 1.8, posture_id="D11", gait_id="Y02", vx_scale=0.13 * f, expression="curious", ear_mode="perk"),
                EpisodeBeat("posture", "D03", 1.1, posture_id="D03", expression="wide", ear_mode="perk"),
                EpisodeBeat("gait", "Y03", 1.6, posture_id="D01", gait_id="Y03", vx_scale=0.44 * f, expression="happy"),
                EpisodeBeat("loco_mod", "H02", 0.65, posture_id="D01", loco_mod_id="H02", expression="normal"),
            ])

        # ==================================================================
        # B. STRICTLY CONTEXT-GATED AFFORDANCE EPISODES (ONLY WHEN REAL!)
        # ==================================================================

        # First-visit surface probe (ONLY on a genuinely new ledge!)
        if aff.is_novel_surface:
            add("novel_surface_probe", 1.45, [
                EpisodeBeat("loco_mod", "H26", 1.8, posture_id="D01", loco_mod_id="H26", expression="curious", ear_mode="perk"),
                EpisodeBeat("micro", "M09", 1.5, posture_id="D01", micro_id="M09", micro_anim="sniff", expression="curious", ear_mode="perk"),
            ])

        # Cozy box-fill (ONLY inside a real small box/input card!)
        if aff.is_box_card:
            add("liquid_box_fill", 1.65 + m_cozy, [
                EpisodeBeat("transition", "G04", 1.1, posture_id="D12", transition_id="G04", expression="happy"),
                EpisodeBeat("posture", "D27", 5.2, posture_id="D27", micro_id="M12", expression="sleepy", ear_mode="sleepy"),
                EpisodeBeat("transition", "G08", 1.0, posture_id="D01", transition_id="G08", expression="normal"),
            ])

        # High shelf edge-dangle nap (ONLY near a real high shelf edge!)
        if aff.high_perch and aff.edge_dist < 0.22:
            add("shelf_edge_dangle_rest", 1.35 + m_cozy, [
                EpisodeBeat("action", "S01", 1.6, posture_id="D11", action_id="S01", expression="curious", ear_mode="perk"),
                EpisodeBeat("posture", "D26", 4.8, posture_id="D26", expression="sleepy", ear_mode="sleepy"),
            ])

        # Narrow beam tightrope walk (ONLY on a real narrow bar!)
        if aff.is_narrow_beam:
            add("narrow_beam_balance", 1.30, [
                EpisodeBeat("loco_mod", "H29", 2.0, posture_id="D01", gait_id="Y01", loco_mod_id="H29", vx_scale=0.14 * f, expression="curious"),
                EpisodeBeat("posture", "D06", 2.6, posture_id="D06", expression="normal", view_yaw_mode="front"),
            ])

        # Real adjacent vertical wall (ONLY when a UI divider/wall is physically beside Ada!)
        if aff.wall_nearby is not None:
            add("wall_lean_peek_and_rest", 1.35 + m_exp, [
                EpisodeBeat("posture", "D05", 2.4, posture_id="D05", expression="curious", ear_mode="perk"),
                EpisodeBeat("posture", "D28", 4.2, posture_id="D28", expression="happy", view_yaw_mode="three_quarter"),
            ])

        # Real low overhang above Ada (ONLY when an upper window sits 16-40cm overhead!)
        if aff.low_overhang:
            add("overhang_whisker_duck", 1.35 + m_exp, [
                EpisodeBeat("action", "T10", 1.5, posture_id="D01", action_id="T10", micro_id="M17", expression="curious", ear_mode="perk"),
                EpisodeBeat("action", "T12", 1.9, posture_id="D11", gait_id="Y02", action_id="T12", vx_scale=0.14 * f, expression="curious"),
            ])

        # Cursor hovering overhead (ONLY when user's cursor is actually above Ada!)
        if aff.cursor_overhead:
            add("meerkat_cursor_watch", 1.10 + m_play, [
                EpisodeBeat("posture", "D04", 2.2, posture_id="D04", expression="curious", ear_mode="perk", view_yaw_mode="front"),
                EpisodeBeat("posture", "D06", 1.8, posture_id="D06", micro_id="M07", head_tilt=0.22 * f, expression="curious", view_yaw_mode="front"),
            ])
            add("agile_air_swat", 1.25 + m_play, [
                EpisodeBeat("action", "S01", 0.45, posture_id="D11", action_id="S01", expression="curious", ear_mode="perk"),
                EpisodeBeat("action", "S12", 0.90, posture_id="D01", action_id="S12", launch_kind="S06", launch_dx=0.06 * f, launch_dz=0.30, expression="happy", ear_mode="perk"),
                EpisodeBeat("posture", "D02", 1.2, posture_id="D02", expression="happy", ear_mode="perk"),
            ])

        mx = max(sc for _, sc, _ in candidates)
        weights = [math.exp((sc - mx) / 0.34) for _, sc, _ in candidates]
        chosen_name, _, chosen_beats = self.rng.choices(candidates, weights=weights, k=1)[0]
        self._recent_episodes.append(chosen_name)
        if len(self._recent_episodes) > 8:
            self._recent_episodes.pop(0)
        for b in chosen_beats:
            self.mark_used(b.catalog_id)
        return chosen_name, chosen_beats
