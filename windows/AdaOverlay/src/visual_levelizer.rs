//! Pure-Rust fast visual UI levelizer + Z-order 1D occlusion + spatial deduplication.
//! Exact 1-to-1 port of `WindowTracker.swift`'s ScreenCaptureKit edge algorithms:
//! - Persistent 2D filled-region horizontal step detector (0% text-line false positives!)
//! - Vertical parkour wall detector (sidebar dividers, split panes, card sides)
//! - Temporal track smoothing with 1-tick grace TTL (zero flicker during cursor blinks)
//! - Exact 1D interval subtraction for 2D Z-order window occlusion
//! - Anti-clutter spatial deduplication (max 20 ledges, max 10 walls)

use std::collections::HashSet;

use crate::protocol::{DesktopLedgePayload, DesktopWallPayload};

#[derive(Debug, Clone, Copy)]
pub struct Rect2D {
    pub min_x: f64,
    pub min_y: f64,
    pub max_x: f64,
    pub max_y: f64,
}

impl Rect2D {
    #[inline]
    pub fn width(&self) -> f64 {
        self.max_x - self.min_x
    }

    #[inline]
    pub fn height(&self) -> f64 {
        self.max_y - self.min_y
    }

    #[inline]
    pub fn contains(&self, x: f64, y: f64) -> bool {
        x >= self.min_x && x <= self.max_x && y >= self.min_y && y <= self.max_y
    }

    #[inline]
    pub fn intersects(&self, other: &Rect2D) -> bool {
        self.min_x < other.max_x
            && self.max_x > other.min_x
            && self.min_y < other.max_y
            && self.max_y > other.min_y
    }
}

#[derive(Debug, Clone)]
pub struct VisualLedgeTrack {
    pub id: i64,
    pub x1: f64,
    pub x2: f64,
    pub y: f64,
    pub strength: f64,
    pub ttl: i32,
}

#[derive(Debug, Clone)]
pub struct VisualWallTrack {
    pub id: i64,
    pub x: f64,
    pub y1: f64,
    pub y2: f64,
    pub strength: f64,
    pub ttl: i32,
}

#[derive(Debug, Clone)]
pub struct RawAxSegment {
    pub x1: f64,
    pub x2: f64,
    pub y: f64,
    pub kind: &'static str,
    pub priority: i32,
}

#[inline]
fn stable_visual_id(x: f64, y: f64, is_wall: bool) -> i64 {
    let qx = (x / 28.0).round() as i64;
    let qy = (y / 24.0).round() as i64;
    if is_wall {
        -7000 - (qx * 100 + qy)
    } else {
        -4000 - (qy * 100 + qx)
    }
}

/// Extract horizontal UI cards/bars & vertical parkour walls from top-down BGRA (or RGBA) pixels.
/// `bgra` has `width * height * 4` bytes, row 0 = top of screen, row height-1 = bottom.
pub fn extract_visual_level(
    bgra: &[u8],
    width: usize,
    height: usize,
    is_bgra: bool,
    screen_w: f64,
    screen_h: f64,
    max_top_y: f64,
) -> (Vec<VisualLedgeTrack>, Vec<VisualWallTrack>) {
    if width < 80 || height < 60 || bgra.len() < width * height * 4 {
        return (Vec::new(), Vec::new());
    }

    let mut lum = vec![0.0f32; width * height];
    for i in 0..(width * height) {
        let p = i * 4;
        let (r, g, b) = if is_bgra {
            (bgra[p + 2] as f32, bgra[p + 1] as f32, bgra[p] as f32)
        } else {
            (bgra[p] as f32, bgra[p + 1] as f32, bgra[p + 2] as f32)
        };
        lum[i] = 0.299 * r + 0.587 * g + 0.114 * b;
    }

    let sx = screen_w / (width as f64);
    let sy = screen_h / (height as f64);

    let min_row = (((screen_h - max_top_y) / sy).round() as isize).max(4) as usize;
    let max_row = (((screen_h - 20.0) / sy).round() as isize)
        .min(height as isize - 5)
        .max(0) as usize;
    let min_col = ((16.0 / sx).round() as isize).max(4) as usize;
    let max_col = (((screen_w - 16.0) / sx).round() as isize)
        .min(width as isize - 5)
        .max(0) as usize;

    // --- 1. Horizontal Structural Edge Extraction ---
    struct RawHRun {
        x1: f64,
        x2: f64,
        y: f64,
        strength: f64,
    }

    let min_run_px = ((78.0 / sx).round() as usize).max(16);
    let mut raw_h_runs: Vec<RawHRun> = Vec::new();

    if min_row < max_row && min_col < max_col {
        for r in min_row..max_row {
            let r_off = r * width;
            let r_prev = (r - 1) * width;
            let r_next = (r + 1) * width;
            let r_prev2 = (r - 2) * width;
            let r_next2 = (r + 2) * width;
            let r_prev3 = (r - 3) * width;
            let r_next3 = (r + 3) * width;

            let mut c = min_col;
            while c < max_col {
                let gy = 0.5 * (lum[r_next + c] - lum[r_prev + c]);
                let gx = 0.5 * (lum[r_off + c + 1] - lum[r_off + c - 1]);
                if !(gy.abs() >= 5.5 && gx.abs() <= 5.5) {
                    c += 1;
                    continue;
                }

                let start_c = c;
                let mut end_c = c;
                let mut gap = 0usize;
                let mut pos_sign = 0usize;
                let mut neg_sign = 0usize;
                let mut edge_count = 0usize;
                let mut strength_sum = 0.0f64;

                while c < max_col {
                    let cgy = 0.5 * (lum[r_next + c] - lum[r_prev + c]);
                    let cgx = 0.5 * (lum[r_off + c + 1] - lum[r_off + c - 1]);
                    if cgy.abs() >= 5.0 && cgx.abs() <= 6.0 {
                        end_c = c;
                        gap = 0;
                        edge_count += 1;
                        strength_sum += cgy.abs() as f64;
                        if cgy >= 0.0 {
                            pos_sign += 1;
                        } else {
                            neg_sign += 1;
                        }
                    } else {
                        gap += 1;
                        if gap > 1 {
                            break;
                        }
                    }
                    c += 1;
                }

                let span = end_c - start_c + 1;
                if span >= min_run_px && edge_count >= ((span as f64) * 0.84) as usize {
                    let sign_consistency =
                        (pos_sign.max(neg_sign) as f64) / (edge_count.max(1) as f64);
                    if sign_consistency >= 0.85 {
                        let mut rough_self = 0.0f32;
                        let mut rough_above = 0.0f32;
                        let mut rough_below = 0.0f32;
                        let mut sum_self = 0.0f32;
                        let mut sum_band_above = 0.0f32;
                        let mut sum_band_below = 0.0f32;
                        let mut sum_near_above = 0.0f32;
                        let mut sum_near_below = 0.0f32;
                        let n_pts = span.max(1) as f32;
                        let n_diff = (end_c - start_c).max(1) as f32;

                        for k in start_c..=end_c {
                            sum_self += lum[r_off + k];
                            sum_near_above += lum[r_prev + k];
                            sum_near_below += lum[r_next + k];
                            sum_band_above += 0.5 * (lum[r_prev2 + k] + lum[r_prev3 + k]);
                            sum_band_below += 0.5 * (lum[r_next2 + k] + lum[r_next3 + k]);
                            if k < end_c {
                                rough_self += (lum[r_off + k + 1] - lum[r_off + k]).abs();
                                rough_above += (lum[r_prev2 + k + 1] - lum[r_prev2 + k]).abs();
                                rough_below += (lum[r_next2 + k + 1] - lum[r_next2 + k]).abs();
                            }
                        }
                        rough_self /= n_diff;
                        rough_above /= n_diff;
                        rough_below /= n_diff;

                        let mean_self = sum_self / n_pts;
                        let near_step = (sum_near_below - sum_near_above) / n_pts;
                        let band_step = (sum_band_below - sum_band_above) / n_pts;

                        let mut mad_self = 0.0f32;
                        for k in start_c..=end_c {
                            mad_self += (lum[r_off + k] - mean_self).abs();
                        }
                        mad_self /= n_pts;

                        let persistent_region_step = near_step.abs() >= 5.5
                            && band_step.abs() >= 5.5
                            && (near_step * band_step) > 0.0
                            && rough_self <= 2.6
                            && mad_self <= 5.0
                            && rough_above.min(rough_below) <= 2.4;

                        if persistent_region_step {
                            let x1 = (start_c as f64) * sx;
                            let x2 = ((end_c + 1) as f64) * sx;
                            let app_y = screen_h - ((r as f64) + 0.5) * sy;
                            let mean_str = strength_sum / (edge_count.max(1) as f64);
                            raw_h_runs.push(RawHRun {
                                x1,
                                x2,
                                y: app_y,
                                strength: mean_str,
                            });
                        }
                    }
                }
            }
        }
    }

    raw_h_runs.sort_by(|a, b| b.strength.total_cmp(&a.strength));
    let mut merged_h: Vec<VisualLedgeTrack> = Vec::new();
    for run in raw_h_runs {
        let rw = run.x2 - run.x1;
        let dup = merged_h.iter().any(|ex| {
            if (ex.y - run.y).abs() > 12.0 {
                return false;
            }
            let inter = ex.x2.min(run.x2) - ex.x1.max(run.x1);
            inter > (ex.x2 - ex.x1).min(rw) * 0.45
        });
        if !dup {
            let lid = stable_visual_id(run.x1, run.y, false);
            merged_h.push(VisualLedgeTrack {
                id: lid,
                x1: run.x1,
                x2: run.x2,
                y: run.y,
                strength: run.strength,
                ttl: 2,
            });
        }
    }

    // --- 2. Vertical Parkour Wall Extraction ---
    struct RawVRun {
        x: f64,
        y1: f64,
        y2: f64,
        strength: f64,
    }

    let min_wall_px = ((105.0 / sy).round() as usize).max(22);
    let mut raw_v_runs: Vec<RawVRun> = Vec::new();

    if min_col < max_col && min_row < max_row {
        for c in min_col..max_col {
            let mut r = min_row;
            while r < max_row {
                let off = r * width + c;
                let gx = 0.5 * (lum[off + 1] - lum[off - 1]);
                let gy = 0.5 * (lum[off + width] - lum[off - width]);
                let hair = lum[off] - 0.5 * (lum[off - 2] + lum[off + 2]);
                if !((gx.abs() >= 6.5 || hair.abs() >= 8.0) && gy.abs() <= 5.5) {
                    r += 1;
                    continue;
                }

                let start_r = r;
                let mut end_r = r;
                let mut gap = 0usize;
                let mut pos_sign = 0usize;
                let mut neg_sign = 0usize;
                let mut edge_count = 0usize;
                let mut strength_sum = 0.0f64;

                while r < max_row {
                    let roff = r * width + c;
                    let cgx = 0.5 * (lum[roff + 1] - lum[roff - 1]);
                    let cgy = 0.5 * (lum[roff + width] - lum[roff - width]);
                    let chair = lum[roff] - 0.5 * (lum[roff - 2] + lum[roff + 2]);
                    let sig = if cgx.abs() >= chair.abs() { cgx } else { chair };
                    if (cgx.abs() >= 6.0 || chair.abs() >= 7.5) && cgy.abs() <= 6.0 {
                        end_r = r;
                        gap = 0;
                        edge_count += 1;
                        strength_sum += sig.abs() as f64;
                        if sig >= 0.0 {
                            pos_sign += 1;
                        } else {
                            neg_sign += 1;
                        }
                    } else {
                        gap += 1;
                        if gap > 1 {
                            break;
                        }
                    }
                    r += 1;
                }

                let span = end_r - start_r + 1;
                if span >= min_wall_px && edge_count >= ((span as f64) * 0.82) as usize {
                    let sign_consistency =
                        (pos_sign.max(neg_sign) as f64) / (edge_count.max(1) as f64);
                    if sign_consistency >= 0.82 {
                        let mut rough_self = 0.0f32;
                        let mut rough_l = 0.0f32;
                        let mut rough_r = 0.0f32;
                        let n_diff = (end_r - start_r).max(1) as f32;
                        for k in start_r..end_r {
                            rough_self += (lum[(k + 1) * width + c] - lum[k * width + c]).abs();
                            rough_l +=
                                (lum[(k + 1) * width + (c - 1)] - lum[k * width + (c - 1)]).abs();
                            rough_r +=
                                (lum[(k + 1) * width + (c + 1)] - lum[k * width + (c + 1)]).abs();
                        }
                        rough_self /= n_diff;
                        rough_l /= n_diff;
                        rough_r /= n_diff;
                        if rough_self <= 2.5
                            && rough_l.min(rough_r) <= 2.8
                            && rough_l.max(rough_r) <= 11.0
                        {
                            let app_x = ((c as f64) + 0.5) * sx;
                            let app_y2 = screen_h - (start_r as f64) * sy;
                            let app_y1 = screen_h - ((end_r + 1) as f64) * sy;
                            let mean_str = strength_sum / (edge_count.max(1) as f64);
                            raw_v_runs.push(RawVRun {
                                x: app_x,
                                y1: app_y1,
                                y2: app_y2,
                                strength: mean_str,
                            });
                        }
                    }
                }
            }
        }
    }

    raw_v_runs.sort_by(|a, b| b.strength.total_cmp(&a.strength));
    let mut merged_v: Vec<VisualWallTrack> = Vec::new();
    for run in raw_v_runs {
        let rh = run.y2 - run.y1;
        let dup = merged_v.iter().any(|ex| {
            if (ex.x - run.x).abs() > 22.0 {
                return false;
            }
            let inter = ex.y2.min(run.y2) - ex.y1.max(run.y1);
            inter > (ex.y2 - ex.y1).min(rh) * 0.40
        });
        if !dup {
            let wid = stable_visual_id(run.x, run.y1, true);
            merged_v.push(VisualWallTrack {
                id: wid,
                x: run.x,
                y1: run.y1,
                y2: run.y2,
                strength: run.strength,
                ttl: 2,
            });
        }
    }

    (merged_h, merged_v)
}

pub fn update_ledge_tracks(
    tracks: &mut Vec<VisualLedgeTrack>,
    fresh: Vec<VisualLedgeTrack>,
) -> Vec<DesktopLedgePayload> {
    let mut next_tracks: Vec<VisualLedgeTrack> = Vec::new();
    let mut matched_old: HashSet<usize> = HashSet::new();

    for f in fresh {
        if let Some(idx) = tracks.iter().enumerate().position(|(i, old)| {
            !matched_old.contains(&i)
                && (old.y - f.y).abs() <= 10.0
                && old.x2.min(f.x2) - old.x1.max(f.x1)
                    > (old.x2 - old.x1).min(f.x2 - f.x1) * 0.55
        }) {
            matched_old.insert(idx);
            let mut old = tracks[idx].clone();
            old.x1 = 0.45 * old.x1 + 0.55 * f.x1;
            old.x2 = 0.45 * old.x2 + 0.55 * f.x2;
            old.y = 0.45 * old.y + 0.55 * f.y;
            old.strength = f.strength;
            old.ttl = 2;
            next_tracks.push(old);
        } else {
            next_tracks.push(f);
        }
    }

    for (i, old) in tracks.iter().enumerate() {
        if !matched_old.contains(&i) && old.ttl > 1 {
            let mut kept = old.clone();
            kept.ttl -= 1;
            next_tracks.push(kept);
        }
    }

    *tracks = next_tracks;
    tracks
        .iter()
        .map(|t| DesktopLedgePayload {
            id: t.id,
            x: t.x1,
            y: t.y,
            w: (t.x2 - t.x1).max(76.0),
            vx: 0.0,
            vz: 0.0,
            kind: "ui_card".to_string(),
        })
        .collect()
}

pub fn update_wall_tracks(
    tracks: &mut Vec<VisualWallTrack>,
    fresh: Vec<VisualWallTrack>,
) -> Vec<DesktopWallPayload> {
    let mut next_tracks: Vec<VisualWallTrack> = Vec::new();
    let mut matched_old: HashSet<usize> = HashSet::new();

    for f in fresh {
        if let Some(idx) = tracks.iter().enumerate().position(|(i, old)| {
            !matched_old.contains(&i)
                && (old.x - f.x).abs() <= 12.0
                && old.y2.min(f.y2) - old.y1.max(f.y1)
                    > (old.y2 - old.y1).min(f.y2 - f.y1) * 0.55
        }) {
            matched_old.insert(idx);
            let mut old = tracks[idx].clone();
            old.x = 0.45 * old.x + 0.55 * f.x;
            old.y1 = 0.45 * old.y1 + 0.55 * f.y1;
            old.y2 = 0.45 * old.y2 + 0.55 * f.y2;
            old.strength = f.strength;
            old.ttl = 2;
            next_tracks.push(old);
        } else {
            next_tracks.push(f);
        }
    }

    for (i, old) in tracks.iter().enumerate() {
        if !matched_old.contains(&i) && old.ttl > 1 {
            let mut kept = old.clone();
            kept.ttl -= 1;
            next_tracks.push(kept);
        }
    }

    *tracks = next_tracks;
    tracks
        .iter()
        .map(|t| DesktopWallPayload {
            id: t.id,
            x: t.x,
            y1: t.y1,
            y2: t.y2,
            kind: "ui_divider".to_string(),
        })
        .collect()
}

pub fn subtract_occluded_intervals(
    x1: f64,
    x2: f64,
    y: f64,
    occluders: &[Rect2D],
) -> Vec<(f64, f64)> {
    let mut visible = vec![(x1, x2)];
    for occ in occluders {
        if occ.min_y - 4.0 <= y && y <= occ.max_y + 4.0 {
            let ox1 = occ.min_x - 4.0;
            let ox2 = occ.max_x + 4.0;
            let mut next = Vec::new();
            for (a, b) in visible {
                if ox2 <= a || ox1 >= b {
                    next.push((a, b));
                } else {
                    if a < ox1 {
                        next.push((a, ox1));
                    }
                    if ox2 < b {
                        next.push((ox2, b));
                    }
                }
            }
            visible = next;
            if visible.is_empty() {
                break;
            }
        }
    }
    visible.into_iter().filter(|(a, b)| (b - a) >= 72.0).collect()
}

pub fn subtract_occluded_vertical_intervals(
    y1: f64,
    y2: f64,
    x: f64,
    occluders: &[Rect2D],
) -> Vec<(f64, f64)> {
    let mut visible = vec![(y1, y2)];
    for occ in occluders {
        if occ.min_x - 4.0 <= x && x <= occ.max_x + 4.0 {
            let oy1 = occ.min_y - 4.0;
            let oy2 = occ.max_y + 4.0;
            let mut next = Vec::new();
            for (a, b) in visible {
                if oy2 <= a || oy1 >= b {
                    next.push((a, b));
                } else {
                    if a < oy1 {
                        next.push((a, oy1));
                    }
                    if oy2 < b {
                        next.push((oy2, b));
                    }
                }
            }
            visible = next;
            if visible.is_empty() {
                break;
            }
        }
    }
    visible.into_iter().filter(|(a, b)| (b - a) >= 110.0).collect()
}

pub fn deduplicate_ledges(
    input: Vec<DesktopLedgePayload>,
    max_count: usize,
) -> Vec<DesktopLedgePayload> {
    fn rank(kind: &str) -> i32 {
        match kind {
            "dock" => 0,
            "ax_input" => 1,
            "win_top" => 2,
            "ui_card" => 3,
            "ax_bar" => 4,
            "widget" => 5,
            _ => 6,
        }
    }

    let mut sorted: Vec<DesktopLedgePayload> =
        input.into_iter().filter(|l| l.w >= 76.0).collect();
    sorted.sort_by(|a, b| {
        let r1 = rank(&a.kind);
        let r2 = rank(&b.kind);
        if r1 != r2 {
            r1.cmp(&r2)
        } else {
            b.w.total_cmp(&a.w)
        }
    });

    let mut kept: Vec<DesktopLedgePayload> = Vec::new();
    for cand in sorted {
        let cx1 = cand.x;
        let cx2 = cand.x + cand.w;
        let overlaps_clutter = kept.iter().any(|ex| {
            if (ex.y - cand.y).abs() >= 42.0 {
                return false;
            }
            let ex1 = ex.x;
            let ex2 = ex.x + ex.w;
            let inter = cx2.min(ex2) - cx1.max(ex1);
            inter > cand.w.min(ex.w) * 0.42
        });
        if !overlaps_clutter {
            kept.push(cand);
            if kept.len() >= max_count {
                break;
            }
        }
    }
    kept
}

pub fn deduplicate_walls(
    input: Vec<DesktopWallPayload>,
    max_count: usize,
) -> Vec<DesktopWallPayload> {
    let mut sorted: Vec<DesktopWallPayload> = input
        .into_iter()
        .filter(|w| (w.y2 - w.y1) >= 105.0)
        .collect();
    sorted.sort_by(|a, b| {
        if a.kind != b.kind {
            if a.kind == "ui_divider" {
                std::cmp::Ordering::Less
            } else {
                std::cmp::Ordering::Greater
            }
        } else {
            (b.y2 - b.y1).total_cmp(&(a.y2 - a.y1))
        }
    });

    let mut kept: Vec<DesktopWallPayload> = Vec::new();
    for cand in sorted {
        let ch = cand.y2 - cand.y1;
        let dup = kept.iter().any(|ex| {
            if (ex.x - cand.x).abs() >= 38.0 {
                return false;
            }
            let inter = ex.y2.min(cand.y2) - ex.y1.max(cand.y1);
            inter > (ex.y2 - ex.y1).min(ch) * 0.40
        });
        if !dup {
            kept.push(cand);
            if kept.len() >= max_count {
                break;
            }
        }
    }
    kept
}

pub fn merge_collinear_ax_segments(mut segs: Vec<RawAxSegment>) -> Vec<DesktopLedgePayload> {
    if segs.is_empty() {
        return Vec::new();
    }
    segs.sort_by(|a, b| a.y.total_cmp(&b.y));

    let mut groups: Vec<Vec<RawAxSegment>> = Vec::new();
    for s in segs {
        if let Some(last) = groups.last_mut() {
            if (last[0].y - s.y).abs() <= 8.0 {
                last.push(s);
                continue;
            }
        }
        groups.push(vec![s]);
    }

    fn stable_id(x: f64, y: f64) -> i64 {
        let qx = (x / 36.0).round() as i64;
        let qy = (y / 28.0).round() as i64;
        -2000 - (qy * 100 + qx)
    }

    let mut merged = Vec::new();
    for mut g in groups {
        g.sort_by(|a, b| a.x1.total_cmp(&b.x1));
        let mut cur_x1 = g[0].x1;
        let mut cur_x2 = g[0].x2;
        let mut cur_y = g[0].y;
        let mut cur_kind = g[0].kind;
        let mut cur_prio = g[0].priority;

        for s in g.into_iter().skip(1) {
            if s.x1 <= cur_x2 + 32.0 {
                cur_x2 = cur_x2.max(s.x2);
                cur_y = 0.5 * (cur_y + s.y);
                if s.priority < cur_prio {
                    cur_kind = s.kind;
                    cur_prio = s.priority;
                }
            } else {
                if cur_x2 - cur_x1 >= 95.0 {
                    merged.push(DesktopLedgePayload {
                        id: stable_id(cur_x1, cur_y),
                        x: cur_x1,
                        y: cur_y,
                        w: cur_x2 - cur_x1,
                        vx: 0.0,
                        vz: 0.0,
                        kind: cur_kind.to_string(),
                    });
                }
                cur_x1 = s.x1;
                cur_x2 = s.x2;
                cur_y = s.y;
                cur_kind = s.kind;
                cur_prio = s.priority;
            }
        }
        if cur_x2 - cur_x1 >= 95.0 {
            merged.push(DesktopLedgePayload {
                id: stable_id(cur_x1, cur_y),
                x: cur_x1,
                y: cur_y,
                w: cur_x2 - cur_x1,
                vx: 0.0,
                vz: 0.0,
                kind: cur_kind.to_string(),
            });
        }
    }

    merged
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_extract_ui_card_and_divider() {
        let w = 320usize;
        let h = 180usize;
        let mut img = vec![24u8; w * h * 4];
        // Draw a bright UI card in the middle (rows 60..130, cols 80..240)
        for r in 60..130 {
            for c in 80..240 {
                let p = (r * w + c) * 4;
                img[p] = 220;
                img[p + 1] = 220;
                img[p + 2] = 220;
                img[p + 3] = 255;
            }
        }
        let (ledges, walls) = extract_visual_level(&img, w, h, true, 1280.0, 720.0, 680.0);
        assert!(
            !ledges.is_empty(),
            "Expected top/bottom horizontal edges of UI card to be detected"
        );
        assert!(
            !walls.is_empty(),
            "Expected left/right vertical walls of UI card to be detected"
        );
    }

    #[test]
    fn test_occlusion_subtraction() {
        let occ = vec![Rect2D {
            min_x: 300.0,
            min_y: 100.0,
            max_x: 500.0,
            max_y: 400.0,
        }];
        let res = subtract_occluded_intervals(100.0, 700.0, 250.0, &occ);
        assert_eq!(res.len(), 2);
        assert!((res[0].0 - 100.0).abs() < 1e-6);
        assert!((res[0].1 - 296.0).abs() < 1e-6);
        assert!((res[1].0 - 504.0).abs() < 1e-6);
        assert!((res[1].1 - 700.0).abs() < 1e-6);
    }
}
