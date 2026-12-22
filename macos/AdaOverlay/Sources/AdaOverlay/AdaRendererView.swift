import AppKit
import CoreGraphics
import Foundation

/// Ada v3: Studio-Craft Illustrated 60 FPS Spirit Fox-Kitten Renderer.
///
/// Designed to feel genuinely alive and grounded INSIDE macOS (never like a flat pasted puppet):
/// - Real height-reactive contact ambient-occlusion shadow directly on the surface below Ada + per-paw grounding shadows.
/// - Disney-principle Squash & Stretch driven by real vertical velocity, crouch anticipation, and landing impact.
/// - Tapered anatomical fox legs (plush thigh/shoulder -> slim ankle -> dainty 3-toe icy-cyan paws, zero pipe sticks!).
/// - Multi-layer fur shading with soft cool-indigo chin & underbelly ambient occlusion + glowing spirit swirls.
/// - Expressive micro-animations: paw grooming (`groom`), playful cursor batting (`bat`), cat butt-wiggle (`wiggle`),
///   cute pink yawn (`yawn`), head shake-off (`shake`), independent ear twitches & airplane ears, and spirit sparkles!
final class AdaRendererView: NSView {
    private struct Sparkle {
        var x: CGFloat
        var y: CGFloat
        var vx: CGFloat
        var vy: CGFloat
        var life: CGFloat
        var maxLife: CGFloat
        var size: CGFloat
        var isWarm: Bool
    }

    var debugLedges: [DesktopLedgePayload] = []
    var debugWalls: [DesktopWallPayload] = []
    var suppress2DCharacter: Bool = false
    var showDebugOverlay: Bool = false {
        didSet { needsDisplay = true }
    }
    var onGrabChanged: ((Bool) -> Void)?
    var onTapAda: (() -> Void)?

    private var prevPose: AdaPose?
    private var currPose: AdaPose?
    private var lastPacketTime: CFTimeInterval = CACurrentMediaTime()
    private var renderTimer: Timer?
    private var isDraggingAda = false
    private var mouseDownOnAda = false
    private var mouseDownPoint: CGPoint = .zero
    private var grabHoldTimer: Timer?

    // Smooth 60 FPS spring & visual interpolation state
    private var visualYaw: CGFloat = 1.0
    private var visualHeadTilt: CGFloat = 0.0
    private var visualLoaf: CGFloat = 0.0
    private var squashX: CGFloat = 1.0
    private var squashY: CGFloat = 1.0
    private var lastLandVal: Double = 0.0
    private var lastWallKick: Bool = false
    private var animClock: Double = 0.0
    private var sparkles: [Sparkle] = []

    private var lastHitCenter: CGPoint = .zero
    private var lastHitRadius: CGFloat = 65.0

    override var isOpaque: Bool { false }

    // Illustrated Spirit Fox-Kitten Palette (faithful to reference artwork)
    private let furPure = NSColor(calibratedRed: 0.995, green: 1.000, blue: 1.000, alpha: 1.0).cgColor
    private let furIceLight = NSColor(calibratedRed: 0.90, green: 0.96, blue: 0.995, alpha: 1.0).cgColor
    private let furShadow = NSColor(calibratedRed: 0.77, green: 0.87, blue: 0.95, alpha: 1.0).cgColor
    private let furFarTint = NSColor(calibratedRed: 0.82, green: 0.90, blue: 0.96, alpha: 1.0).cgColor
    private let furCyanTip = NSColor(calibratedRed: 0.62, green: 0.92, blue: 0.99, alpha: 1.0).cgColor
    private let chinAO = NSColor(calibratedRed: 0.56, green: 0.70, blue: 0.84, alpha: 0.34).cgColor
    private let lineArt = NSColor(calibratedRed: 0.27, green: 0.37, blue: 0.49, alpha: 0.95).cgColor
    private let innerEarTop = NSColor(calibratedRed: 0.97, green: 0.83, blue: 0.88, alpha: 0.94).cgColor
    private let innerEarBot = NSColor(calibratedRed: 0.85, green: 0.67, blue: 0.78, alpha: 0.94).cgColor
    private let spiritGlow = NSColor(calibratedRed: 0.48, green: 0.92, blue: 1.00, alpha: 0.46).cgColor
    private let swirlGlow = NSColor(calibratedRed: 0.86, green: 0.99, blue: 1.00, alpha: 0.95).cgColor
    private let colorSpace = CGColorSpaceCreateDeviceRGB()

    override init(frame frameRect: NSRect) {
        super.init(frame: frameRect)
        renderTimer = Timer.scheduledTimer(withTimeInterval: 1.0 / 60.0, repeats: true) { [weak self] _ in
            self?.tick60FPS()
        }
    }

    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    deinit {
        renderTimer?.invalidate()
        grabHoldTimer?.invalidate()
    }

    func pushPose(_ pose: AdaPose) {
        prevPose = currPose ?? pose
        currPose = pose
        lastPacketTime = CACurrentMediaTime()

        // Spawn subtle icy spirit sparkles on landing impact or happy petting!
        let impact = pose.land_impact ?? 0.0
        if impact > 0.28 && lastLandVal <= 0.28, let fl = pose.sites["paw_fl"] {
            spawnSparkles(at: CGPoint(x: fl[0] * pose.ppm, y: fl[1] * pose.ppm), count: 5, warm: false)
        }
        lastLandVal = impact
        let wk = pose.wall_kick ?? false
        if wk && !lastWallKick, let pel = pose.sites["pelvis"] {
            let side = pose.wall_kick_side ?? 0.0
            spawnSparkles(at: CGPoint(x: (pel[0] + side * 0.06) * pose.ppm, y: pel[1] * pose.ppm), count: 7, warm: false)
        }
        lastWallKick = wk
        if pose.expression == "happy" && Double.random(in: 0...1) < 0.14, let h = pose.sites["head"] {
            spawnSparkles(at: CGPoint(x: h[0] * pose.ppm, y: (h[1] + 0.08) * pose.ppm), count: 1, warm: true)
        }
    }

    private func spawnSparkles(at pt: CGPoint, count: Int, warm: Bool) {
        for _ in 0..<count {
            let ang = CGFloat.random(in: 0.2...(CGFloat.pi - 0.2))
            let spd = CGFloat.random(in: 18...54)
            sparkles.append(
                Sparkle(
                    x: pt.x + CGFloat.random(in: -18...18),
                    y: pt.y + CGFloat.random(in: -4...10),
                    vx: cos(ang) * spd,
                    vy: sin(ang) * spd + (warm ? 16 : 6),
                    life: 0.45,
                    maxLife: 0.45,
                    size: CGFloat.random(in: 3.5...6.5),
                    isWarm: warm
                )
            )
        }
        if sparkles.count > 24 { sparkles.removeFirst(sparkles.count - 24) }
    }

    private func tick60FPS() {
        let dt: CGFloat = 1.0 / 60.0
        animClock += Double(dt)
        guard let curr = currPose else { return }

        let targetYaw = CGFloat(curr.view_yaw ?? curr.facing)
        let targetTilt = CGFloat(curr.head_tilt ?? 0.0)
        let targetLoaf: CGFloat = (curr.skill_id == 2 && !curr.grabbed) ? 1.0 : 0.0

        // Disney-principle Squash & Stretch target from real physics velocity & impact!
        let vz = CGFloat(curr.vz ?? 0.0)
        let impact = CGFloat(curr.land_impact ?? 0.0)
        let pStage = curr.pounce_stage ?? 0
        var targetSX: CGFloat = 1.0
        var targetSY: CGFloat = 1.0

        if pStage == 1 || (curr.micro_anim == "wiggle") {
            // Anticipation crouch compression!
            targetSX = 1.12
            targetSY = 0.88
        } else if impact > 0.15 {
            // Soft landing cushion!
            targetSX = 1.0 + 0.16 * impact
            targetSY = 1.0 - 0.15 * impact
        } else if !curr.grabbed && abs(vz) > 0.75 {
            // Sleek aerial leap stretch!
            let stretch = min(0.14, abs(vz) * 0.045)
            targetSX = 1.0 - stretch * 0.8
            targetSY = 1.0 + stretch
        } else {
            // Gentle living breathing pulse
            let b = CGFloat(sin(animClock * 2.8)) * 0.014
            targetSX = 1.0 - b * 0.5
            targetSY = 1.0 + b
        }

        visualYaw += (targetYaw - visualYaw) * 0.16
        visualHeadTilt += (targetTilt - visualHeadTilt) * 0.15
        visualLoaf += (targetLoaf - visualLoaf) * 0.12
        squashX += (targetSX - squashX) * 0.24
        squashY += (targetSY - squashY) * 0.24

        // Advance sparkles
        for i in sparkles.indices {
            sparkles[i].x += sparkles[i].vx * dt
            sparkles[i].y += sparkles[i].vy * dt
            sparkles[i].vy -= 35.0 * dt
            sparkles[i].life -= dt
        }
        sparkles.removeAll { $0.life <= 0 }

        needsDisplay = true
    }

    func adaHitRect() -> CGRect {
        guard currPose != nil else { return .zero }
        let r = lastHitRadius
        return CGRect(x: lastHitCenter.x - r, y: lastHitCenter.y - r, width: r * 2, height: r * 2)
    }

    func cancelInteractionIfNeeded() {
        grabHoldTimer?.invalidate()
        grabHoldTimer = nil
        mouseDownOnAda = false
        if isDraggingAda {
            isDraggingAda = false
            onGrabChanged?(false)
        }
    }

    override func mouseDown(with event: NSEvent) {
        let loc = convert(event.locationInWindow, from: nil)
        if adaHitRect().contains(loc) {
            mouseDownOnAda = true
            mouseDownPoint = loc
            isDraggingAda = false
            grabHoldTimer?.invalidate()
            // Hold >= 220ms or drag >= 8pt -> scruff pickup; quick tap -> affectionate boop!
            grabHoldTimer = Timer.scheduledTimer(withTimeInterval: 0.22, repeats: false) { [weak self] _ in
                guard let self, self.mouseDownOnAda, !self.isDraggingAda else { return }
                self.isDraggingAda = true
                self.onGrabChanged?(true)
            }
        }
    }

    override func mouseDragged(with event: NSEvent) {
        guard mouseDownOnAda, !isDraggingAda else { return }
        let loc = convert(event.locationInWindow, from: nil)
        if hypot(loc.x - mouseDownPoint.x, loc.y - mouseDownPoint.y) >= 8.0 {
            grabHoldTimer?.invalidate()
            grabHoldTimer = nil
            isDraggingAda = true
            onGrabChanged?(true)
        }
    }

    override func mouseUp(with event: NSEvent) {
        grabHoldTimer?.invalidate()
        grabHoldTimer = nil
        if isDraggingAda {
            isDraggingAda = false
            mouseDownOnAda = false
            onGrabChanged?(false)
        } else if mouseDownOnAda {
            mouseDownOnAda = false
            spawnSparkles(at: CGPoint(x: lastHitCenter.x, y: lastHitCenter.y + 16), count: 4, warm: true)
            onTapAda?()
        }
    }

    // MARK: - Helpers
    private func lerpVal(_ a: Double, _ b: Double, _ t: Double) -> Double { a + (b - a) * t }
    private func lerpAngle(_ a: Double, _ b: Double, _ t: Double) -> Double { a + atan2(sin(b - a), cos(b - a)) * t }
    private func lerpPt(_ a: CGPoint, _ b: CGPoint, _ t: CGFloat) -> CGPoint { CGPoint(x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t) }

    private func bodyPt(_ key: String, prev: AdaPose, curr: AdaPose, alpha: Double, ppm: Double) -> CGPoint {
        let a = prev.bodies[key] ?? curr.bodies[key] ?? [0, 0, 0]
        let b = curr.bodies[key] ?? a
        return CGPoint(x: lerpVal(a[0], b[0], alpha) * ppm, y: lerpVal(a[1], b[1], alpha) * ppm)
    }

    private func bodyPitch(_ key: String, prev: AdaPose, curr: AdaPose, alpha: Double) -> CGFloat {
        let a = prev.bodies[key] ?? curr.bodies[key] ?? [0, 0, 0]
        let b = curr.bodies[key] ?? a
        return CGFloat(lerpAngle(a[2], b[2], alpha))
    }

    private func sitePt(_ key: String, prev: AdaPose, curr: AdaPose, alpha: Double, ppm: Double) -> CGPoint {
        let a = prev.sites[key] ?? curr.sites[key] ?? [0, 0]
        let b = curr.sites[key] ?? a
        return CGPoint(x: lerpVal(a[0], b[0], alpha) * ppm, y: lerpVal(a[1], b[1], alpha) * ppm)
    }

    // MARK: - Main Draw
    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        ctx.clear(bounds)
        ctx.setAllowsAntialiasing(true)
        ctx.setShouldAntialias(true)

        if showDebugOverlay {
            drawDebugOverlay(ctx, pose: currPose)
        }

        guard let curr = currPose else { return }
        if !suppress2DCharacter {
            drawCharacter(ctx: ctx, prev: prevPose ?? curr, curr: curr, alpha: min(1.0, max(0.0, (CACurrentMediaTime() - lastPacketTime) / (1.0 / 60.0))))
        } else if let pel = curr.bodies["pelvis"], let head = curr.sites["head"] {
            let ppm = curr.ppm
            lastHitCenter = CGPoint(x: pel[0] * ppm, y: 0.5 * (pel[1] + head[1]) * ppm)
            lastHitRadius = 0.26 * CGFloat(ppm)
        }
        drawSparkles(ctx)

        if showDebugOverlay, let curr = currPose {
            drawDebugHUDAndPoints(ctx, pose: curr)
        }
    }

    /// Public render entrypoint (also callable by offscreen PNG verification tests!).
    func drawCharacter(ctx: CGContext, prev: AdaPose, curr: AdaPose, alpha: Double) {
        let ppm = curr.ppm
        let s = CGFloat(ppm)

        let pelvisRaw = bodyPt("pelvis", prev: prev, curr: curr, alpha: alpha, ppm: ppm)
        let chestRaw = bodyPt("chest", prev: prev, curr: curr, alpha: alpha, ppm: ppm)
        let headRaw = sitePt("head", prev: prev, curr: curr, alpha: alpha, ppm: ppm)

        let flHipRaw = bodyPt("fl_upper", prev: prev, curr: curr, alpha: alpha, ppm: ppm)
        let flKneeRaw = bodyPt("fl_lower", prev: prev, curr: curr, alpha: alpha, ppm: ppm)
        let flPawRaw = sitePt("paw_fl", prev: prev, curr: curr, alpha: alpha, ppm: ppm)
        let frHipRaw = bodyPt("fr_upper", prev: prev, curr: curr, alpha: alpha, ppm: ppm)
        let frKneeRaw = bodyPt("fr_lower", prev: prev, curr: curr, alpha: alpha, ppm: ppm)
        let frPawRaw = sitePt("paw_fr", prev: prev, curr: curr, alpha: alpha, ppm: ppm)

        let blHipRaw = bodyPt("bl_upper", prev: prev, curr: curr, alpha: alpha, ppm: ppm)
        let blKneeRaw = bodyPt("bl_lower", prev: prev, curr: curr, alpha: alpha, ppm: ppm)
        let blPawRaw = sitePt("paw_bl", prev: prev, curr: curr, alpha: alpha, ppm: ppm)
        let brHipRaw = bodyPt("br_upper", prev: prev, curr: curr, alpha: alpha, ppm: ppm)
        let brKneeRaw = bodyPt("br_lower", prev: prev, curr: curr, alpha: alpha, ppm: ppm)
        let brPawRaw = sitePt("paw_br", prev: prev, curr: curr, alpha: alpha, ppm: ppm)

        let tail1Raw = bodyPt("tail_1", prev: prev, curr: curr, alpha: alpha, ppm: ppm)
        let tail2Raw = bodyPt("tail_2", prev: prev, curr: curr, alpha: alpha, ppm: ppm)
        let tail3Raw = bodyPt("tail_3", prev: prev, curr: curr, alpha: alpha, ppm: ppm)
        let tailTipRaw = sitePt("tail_tip", prev: prev, curr: curr, alpha: alpha, ppm: ppm)

        let headPitch = bodyPitch("head", prev: prev, curr: curr, alpha: alpha)
        let earLPitch = bodyPitch("ear_l", prev: prev, curr: curr, alpha: alpha)
        let earRPitch = bodyPitch("ear_r", prev: prev, curr: curr, alpha: alpha)
        let lookPt = CGPoint(
            x: lerpVal(prev.look[0], curr.look[0], alpha) * ppm,
            y: lerpVal(prev.look[1], curr.look[1], alpha) * ppm
        )

        let anchorX = 0.5 * (pelvisRaw.x + chestRaw.x)
        let minPawY = min(min(flPawRaw.y, frPawRaw.y), min(blPawRaw.y, brPawRaw.y))
        let surfaceY = CGFloat((curr.surface_z ?? 0.0) * ppm)
        let hAbove = CGFloat(curr.h_above ?? 0.0)
        lastHitCenter = CGPoint(x: anchorX, y: 0.5 * (pelvisRaw.y + headRaw.y))
        lastHitRadius = 0.25 * s

        let yaw = visualYaw
        let absYaw = min(1.0, abs(yaw))
        let frontAmt = 1.0 - absYaw
        let sign: CGFloat = (absYaw > 0.04) ? (yaw >= 0 ? 1.0 : -1.0) : CGFloat(curr.facing >= 0 ? 1.0 : -1.0)
        let physFacing = CGFloat(curr.facing >= 0 ? 1.0 : -1.0)
        let micro = curr.micro_anim ?? "none"
        let microPhase = CGFloat(curr.micro_phase ?? 0.0)

        // 1. REAL Height-Reactive Contact Shadow directly on the macOS surface below Ada!
        if !curr.grabbed {
            let shadowFade = exp(-3.2 * hAbove)
            if shadowFade > 0.04 {
                let sRx = (0.115 + 0.025 * absYaw) * s * (0.65 + 0.35 * shadowFade)
                let sRy = 0.020 * s * (0.65 + 0.35 * shadowFade)
                drawContactShadow(ctx, center: CGPoint(x: anchorX, y: surfaceY), rx: sRx, ry: sRy, alpha: 0.24 * shadowFade)
            }
        }

        // Apply Disney Squash & Stretch anchored cleanly at the paws/base!
        ctx.saveGState()
        let pivotY = curr.grabbed ? headRaw.y : minPawY
        ctx.translateBy(x: anchorX, y: pivotY)
        ctx.scaleBy(x: squashX, y: squashY)
        ctx.translateBy(x: -anchorX, y: -pivotY)

        // Cat butt-wiggle offset during STALK_WIGGLE!
        let wiggleOffset: CGFloat = (micro == "wiggle") ? sin(microPhase * CGFloat.pi * 6.0) * 0.016 * s : 0.0

        func proj(_ p: CGPoint, lateralShift: CGFloat = 0.0, extraX: CGFloat = 0.0) -> CGPoint {
            let localX = (p.x - anchorX) * physFacing
            let sx = anchorX + localX * yaw + lateralShift * frontAmt + extraX
            return CGPoint(x: sx, y: p.y)
        }

        let pelvis = proj(pelvisRaw, extraX: wiggleOffset)
        let chest = proj(chestRaw)
        let headBase = proj(headRaw)
        let headCenter = CGPoint(x: headBase.x, y: headBase.y + 0.012 * s * frontAmt)

        // Soft luminous icy aura
        ctx.setShadow(offset: .zero, blur: 9, color: spiritGlow)

        // 2. Lush 6-Point Traveling-Wave Plumed Fox Tail
        let tailWave = CGFloat(sin(animClock * 3.4)) * 0.014 * s
        let tailSideBias = sign * 0.078 * s * frontAmt
        let t0 = proj(pelvisRaw, lateralShift: sign * 0.032 * s, extraX: wiggleOffset)
        let t1 = CGPoint(x: proj(tail1Raw, extraX: wiggleOffset * 1.1).x + tailSideBias * 0.72, y: tail1Raw.y)
        let t2 = CGPoint(x: proj(tail2Raw, extraX: wiggleOffset * 1.2).x + tailSideBias * 1.32 + tailWave * 0.4, y: tail2Raw.y + 0.015 * s * frontAmt)
        let t3 = CGPoint(x: proj(tail3Raw, extraX: wiggleOffset * 1.3).x + tailSideBias * 1.68 + tailWave * 0.85, y: tail3Raw.y + 0.024 * s * frontAmt)
        let tTip = CGPoint(x: proj(tailTipRaw, extraX: wiggleOffset * 1.4).x + tailSideBias * 1.98 + tailWave * 1.35, y: tailTipRaw.y + 0.030 * s * frontAmt)
        drawLushPlumedTail(ctx, base: t0, p1: t1, p2: t2, p3: t3, tip: tTip, scale: s)

        // 3. Body & Tapered Anatomical Digitigrade Legs (or Cozy Loaf!)
        if visualLoaf > 0.65 && !curr.grabbed {
            drawLoafBody(ctx, center: CGPoint(x: anchorX, y: minPawY + 0.056 * s), absYaw: absYaw, sign: sign, scale: s)
        } else {
            let flHip = proj(flHipRaw, lateralShift: -0.034 * s)
            let flKnee = proj(flKneeRaw, lateralShift: -0.033 * s)
            var flPaw = proj(flPawRaw, lateralShift: -0.031 * s)

            let frHip = proj(frHipRaw, lateralShift: 0.034 * s)
            let frKnee = proj(frKneeRaw, lateralShift: 0.033 * s)
            var frPaw = proj(frPawRaw, lateralShift: 0.031 * s)

            let blHip = proj(blHipRaw, lateralShift: -0.056 * s, extraX: wiggleOffset)
            let blKnee = proj(blKneeRaw, lateralShift: -0.058 * s, extraX: wiggleOffset * 0.6)
            let blPaw = proj(blPawRaw, lateralShift: -0.050 * s)

            let brHip = proj(brHipRaw, lateralShift: 0.056 * s, extraX: wiggleOffset)
            let brKnee = proj(brKneeRaw, lateralShift: 0.058 * s, extraX: wiggleOffset * 0.6)
            let brPaw = proj(brPawRaw, lateralShift: 0.050 * s)

            // Micro-animation paw overrides: GROOM_PAW, GROOM_EAR (high circular sweep over cheek & ear!), BAT_CURSOR!
            var groomPawActive = false
            var batPawActive = false
            if micro == "groom" && !curr.grabbed {
                groomPawActive = true
                let washCycle = sin(microPhase * CGFloat.pi * 2.0)
                flPaw = CGPoint(x: headCenter.x - 0.036 * s + washCycle * 0.014 * s, y: headCenter.y - 0.024 * s + abs(washCycle) * 0.018 * s)
            } else if micro == "groom_ear" && !curr.grabbed {
                groomPawActive = true
                let ang = microPhase * CGFloat.pi * 2.0
                flPaw = CGPoint(
                    x: headCenter.x - 0.048 * s + cos(ang) * 0.018 * s,
                    y: headCenter.y + 0.014 * s + sin(ang) * 0.022 * s
                )
            } else if micro == "bat" && !curr.grabbed {
                batPawActive = true
                let swat = sin(microPhase * CGFloat.pi)
                let targetBat = lerpPt(flPaw, CGPoint(x: headCenter.x + sign * 0.095 * s, y: headCenter.y - 0.010 * s), swat)
                if sign >= 0 { frPaw = targetBat } else { flPaw = targetBat }
            }

            // Tight per-paw ambient occlusion shadows when touching the UI surface!
            let contacts = curr.contacts ?? [false, false, false, false]
            if !curr.grabbed && hAbove < 0.04 {
                if contacts.count >= 4 {
                    if contacts[0] && !groomPawActive { drawContactShadow(ctx, center: CGPoint(x: flPaw.x, y: surfaceY), rx: 0.022 * s, ry: 0.007 * s, alpha: 0.28) }
                    if contacts[1] && !batPawActive { drawContactShadow(ctx, center: CGPoint(x: frPaw.x, y: surfaceY), rx: 0.022 * s, ry: 0.007 * s, alpha: 0.28) }
                    if contacts[2] { drawContactShadow(ctx, center: CGPoint(x: blPaw.x, y: surfaceY), rx: 0.024 * s, ry: 0.007 * s, alpha: 0.28) }
                    if contacts[3] { drawContactShadow(ctx, center: CGPoint(x: brPaw.x, y: surfaceY), rx: 0.024 * s, ry: 0.007 * s, alpha: 0.28) }
                }
            }

            // Far legs behind torso
            drawAnatomicalFoxLeg(ctx, hip: brHip, knee: brKnee, paw: brPaw, facing: sign, absYaw: absYaw, scale: s, isFar: true, isHind: true)
            if absYaw > 0.35 {
                drawAnatomicalFoxLeg(ctx, hip: frHip, knee: frKnee, paw: frPaw, facing: sign, absYaw: absYaw, scale: s, isFar: true, isHind: false)
            } else {
                drawAnatomicalFoxLeg(ctx, hip: blHip, knee: blKnee, paw: blPaw, facing: sign, absYaw: absYaw, scale: s, isFar: true, isHind: true)
            }

            // Plush Torso + Seamless Neck + Soft Chin AO
            drawIllustratedTorso(ctx, pelvis: pelvis, chest: chest, headCenter: headCenter, absYaw: absYaw, sign: sign, scale: s, isGrabbed: curr.grabbed)

            // Near legs in front of torso (drawn BEFORE chest ruff so ruff blends front shoulders seamlessly!)
            if absYaw > 0.35 {
                drawAnatomicalFoxLeg(ctx, hip: blHip, knee: blKnee, paw: blPaw, facing: sign, absYaw: absYaw, scale: s, isFar: false, isHind: true)
                if !groomPawActive {
                    drawAnatomicalFoxLeg(ctx, hip: flHip, knee: flKnee, paw: flPaw, facing: sign, absYaw: absYaw, scale: s, isFar: false, isHind: false)
                }
                // Soft seamless fur blend over hind & front hip sockets (eliminates puppet joint rings!)
                drawSocketFurBlend(ctx, at: blHip, radius: 0.030 * s)
                drawSocketFurBlend(ctx, at: flHip, radius: 0.025 * s)
            } else {
                if !groomPawActive {
                    drawAnatomicalFoxLeg(ctx, hip: flHip, knee: flKnee, paw: flPaw, facing: sign, absYaw: absYaw, scale: s, isFar: false, isHind: false)
                }
                drawAnatomicalFoxLeg(ctx, hip: frHip, knee: frKnee, paw: frPaw, facing: sign, absYaw: absYaw, scale: s, isFar: false, isHind: false)
                drawSocketFurBlend(ctx, at: flHip, radius: 0.022 * s)
                drawSocketFurBlend(ctx, at: frHip, radius: 0.022 * s)
            }

            // Lush Fluffy Chest Ruff drawn OVER front shoulders (seamless organic transition!)
            drawChestRuff(ctx, chest: chest, headCenter: headCenter, absYaw: absYaw, sign: sign, scale: s)

            // 4. Head (with shake-off, purr-bob, groom-chest bob, yawn, ear choreography, luminous eyes!)
            let shakeAngle: CGFloat = (micro == "shake") ? sin(microPhase * CGFloat.pi * 6.0) * 0.24 * (1.0 - microPhase) : 0.0
            let purrBob: CGFloat = (micro == "purr") ? sin(microPhase * CGFloat.pi * 4.0) * 0.004 * s : 0.0
            let chestGroomBob: CGFloat = (micro == "groom_chest") ? sin(microPhase * CGFloat.pi * 2.0) * 0.010 * s : 0.0
            let headDrawCenter = CGPoint(x: headCenter.x, y: headCenter.y + purrBob - chestGroomBob)
            drawSpiritFoxHead(
                ctx,
                center: headDrawCenter,
                scale: s,
                headPitch: headPitch,
                headTilt: visualHeadTilt + shakeAngle,
                earLPitch: earLPitch,
                earRPitch: earRPitch,
                earMode: curr.ear_mode ?? "normal",
                yaw: yaw,
                lookPt: lookPt,
                expression: curr.expression,
                microPhase: microPhase,
                blink: curr.blink,
                affection: curr.affection ?? 0.60
            )

            // Draw raised grooming paw IN FRONT of cheek!
            if groomPawActive {
                let gKnee = lerpPt(flHip, flPaw, 0.45)
                drawAnatomicalFoxLeg(ctx, hip: flHip, knee: CGPoint(x: gKnee.x - 0.015 * s, y: gKnee.y - 0.012 * s), paw: flPaw, facing: sign, absYaw: absYaw, scale: s, isFar: false, isHind: false)
            }
        }

        // If loafing, draw head on top of loaf body
        if visualLoaf > 0.65 && !curr.grabbed {
            drawSpiritFoxHead(
                ctx,
                center: CGPoint(x: anchorX + sign * 0.032 * s * absYaw, y: minPawY + 0.132 * s),
                scale: s,
                headPitch: 0.08,
                headTilt: visualHeadTilt,
                earLPitch: earLPitch,
                earRPitch: earRPitch,
                earMode: curr.ear_mode ?? "sleepy",
                yaw: yaw,
                lookPt: lookPt,
                expression: curr.expression,
                microPhase: microPhase,
                blink: curr.blink,
                affection: curr.affection ?? 0.60
            )
        }

        ctx.restoreGState()
    }

    // MARK: - Full Physics + Model Debug Visualization
    private func ledgeColor(_ kind: String) -> NSColor {
        switch kind {
        case "dock": return .systemYellow
        case "ax_input": return .systemPink
        case "ui_card": return .systemGreen
        case "ax_bar": return .systemMint
        case "win_top": return .systemCyan
        case "widget": return .systemOrange
        default: return .systemPurple
        }
    }

    private func drawDebugTag(_ text: String, at pt: CGPoint, bg: NSColor, fg: NSColor = .white) {
        let attrs: [NSAttributedString.Key: Any] = [
            .font: NSFont.monospacedSystemFont(ofSize: 10, weight: .semibold),
            .foregroundColor: fg,
        ]
        let nsStr = NSString(string: text)
        let sz = nsStr.size(withAttributes: attrs)
        let rect = CGRect(x: pt.x, y: pt.y, width: sz.width + 8, height: sz.height + 3)
        let path = NSBezierPath(roundedRect: rect, xRadius: 3, yRadius: 3)
        bg.setFill()
        path.fill()
        nsStr.draw(at: CGPoint(x: rect.minX + 4, y: rect.minY + 1.5), withAttributes: attrs)
    }

    /// Draws the EXACT MuJoCo-side ledges (SOLID filled slabs vs PASS dashed lines) + floor line.
    private func drawDebugOverlay(_ ctx: CGContext, pose: AdaPose?) {
        ctx.saveGState()
        ctx.setLineCap(.round)

        // Screen bottom floor (MuJoCo z = 0)
        ctx.setStrokeColor(NSColor.white.withAlphaComponent(0.35).cgColor)
        ctx.setLineWidth(2.0)
        ctx.move(to: CGPoint(x: 0, y: 2))
        ctx.addLine(to: CGPoint(x: bounds.width, y: 2))
        ctx.strokePath()

        if let pose, let dbg = pose.debug {
            let ppm = CGFloat(pose.ppm)
            let slabH = 0.024 * ppm  // Exact 2.4cm MuJoCo slab thickness!

            for l in dbg.sim_ledges {
                let x1 = CGFloat(l.x1) * ppm
                let x2 = CGFloat(l.x2) * ppm
                let yTop = CGFloat(l.z) * ppm
                let col = ledgeColor(l.kind)

                if l.solid {
                    // SOLID latched MuJoCo collider slab!
                    let slabRect = CGRect(x: x1, y: yTop - slabH, width: max(2, x2 - x1), height: slabH)
                    ctx.setFillColor(col.withAlphaComponent(0.28).cgColor)
                    ctx.fill(slabRect)
                    ctx.setLineDash(phase: 0, lengths: [])
                    ctx.setStrokeColor(col.withAlphaComponent(0.95).cgColor)
                    ctx.setLineWidth(3.5)
                    ctx.beginPath()
                    ctx.move(to: CGPoint(x: x1, y: yTop))
                    ctx.addLine(to: CGPoint(x: x2, y: yTop))
                    ctx.strokePath()
                } else {
                    // PASS-THROUGH unlatched ledge (dashed)
                    ctx.setLineDash(phase: 0, lengths: [7, 5])
                    ctx.setStrokeColor(col.withAlphaComponent(0.65).cgColor)
                    ctx.setLineWidth(2.0)
                    ctx.beginPath()
                    ctx.move(to: CGPoint(x: x1, y: yTop))
                    ctx.addLine(to: CGPoint(x: x2, y: yTop))
                    ctx.strokePath()
                    ctx.setLineDash(phase: 0, lengths: [])
                }

                // End-cap ticks so exact ledge span is unmistakably visible
                ctx.setStrokeColor(col.withAlphaComponent(0.9).cgColor)
                ctx.setLineWidth(2.0)
                ctx.beginPath()
                ctx.move(to: CGPoint(x: x1, y: yTop - 6)); ctx.addLine(to: CGPoint(x: x1, y: yTop + 4))
                ctx.move(to: CGPoint(x: x2, y: yTop - 6)); ctx.addLine(to: CGPoint(x: x2, y: yTop + 4))
                ctx.strokePath()

                let stateStr = l.solid ? "SOLID" : "PASS"
                let velStr = (abs(l.vx) > 0.05 || abs(l.vz) > 0.05) ? String(format: " v=%.1f,%.1f", l.vx, l.vz) : ""
                drawDebugTag("\(l.kind) [\(stateStr)]\(velStr)", at: CGPoint(x: x1 + 4, y: yTop + 4), bg: col.withAlphaComponent(l.solid ? 0.85 : 0.45))
            }

            // Vertical parkour walls (MuJoCo ground truth!)
            if let walls = dbg.sim_walls {
                for w in walls {
                    let wx = CGFloat(w.x) * ppm
                    let wy1 = CGFloat(w.z1) * ppm
                    let wy2 = CGFloat(w.z2) * ppm
                    let wcol = (w.kind == "ui_divider") ? NSColor.systemOrange : NSColor.systemIndigo
                    ctx.setLineDash(phase: 0, lengths: [6, 4])
                    ctx.setStrokeColor(wcol.withAlphaComponent(0.90).cgColor)
                    ctx.setLineWidth(2.6)
                    ctx.beginPath()
                    ctx.move(to: CGPoint(x: wx, y: wy1))
                    ctx.addLine(to: CGPoint(x: wx, y: wy2))
                    ctx.strokePath()
                    ctx.setLineDash(phase: 0, lengths: [])
                    drawDebugTag("WALL:\(w.kind)", at: CGPoint(x: wx + 4, y: 0.5 * (wy1 + wy2)), bg: wcol.withAlphaComponent(0.72))
                }
            }
        } else {
            // Fallback before Python connects: raw Swift ledges & walls
            for l in debugLedges {
                let col = ledgeColor(l.kind)
                ctx.setStrokeColor(col.withAlphaComponent(0.75).cgColor)
                ctx.setLineWidth(2.5)
                ctx.beginPath()
                ctx.move(to: CGPoint(x: l.x, y: l.y))
                ctx.addLine(to: CGPoint(x: l.x + l.w, y: l.y))
                ctx.strokePath()
            }
            for w in debugWalls {
                let wcol = (w.kind == "ui_divider") ? NSColor.systemOrange : NSColor.systemIndigo
                ctx.setStrokeColor(wcol.withAlphaComponent(0.75).cgColor)
                ctx.setLineWidth(2.2)
                ctx.beginPath()
                ctx.move(to: CGPoint(x: w.x, y: w.y1))
                ctx.addLine(to: CGPoint(x: w.x, y: w.y2))
                ctx.strokePath()
            }
        }

        ctx.restoreGState()
    }

    /// Draws RL sensor rays (`down_scan`, `up_scan`, `corners`), nav target, paw contacts, and live HUD card.
    private func drawDebugHUDAndPoints(_ ctx: CGContext, pose: AdaPose) {
        guard let dbg = pose.debug else { return }
        let ppm = CGFloat(pose.ppm)
        let adaPt = CGPoint(x: CGFloat(dbg.px) * ppm, y: CGFloat(dbg.pz) * ppm)
        let pawRefY = CGFloat(dbg.min_paw_z) * ppm

        ctx.saveGState()

        // 1. RL down_scan rays (amber: what floor height the RL model sees below Ada)
        ctx.setStrokeColor(NSColor.systemYellow.withAlphaComponent(0.65).cgColor)
        ctx.setFillColor(NSColor.systemYellow.cgColor)
        ctx.setLineWidth(1.4)
        for pt in dbg.down_pts where pt.count == 2 {
            let sx = CGFloat(pt[0]) * ppm
            let sy = CGFloat(pt[1]) * ppm
            ctx.beginPath()
            ctx.move(to: CGPoint(x: sx, y: pawRefY))
            ctx.addLine(to: CGPoint(x: sx, y: sy))
            ctx.strokePath()
            ctx.fillEllipse(in: CGRect(x: sx - 3, y: sy - 3, width: 6, height: 6))
        }

        // 2. RL up_scan rays (bright cyan: overhead jumpable ledges the RL model sees)
        ctx.setStrokeColor(NSColor.systemCyan.withAlphaComponent(0.75).cgColor)
        ctx.setFillColor(NSColor.systemCyan.cgColor)
        for pt in dbg.up_pts where pt.count == 2 {
            let sx = CGFloat(pt[0]) * ppm
            let sy = CGFloat(pt[1]) * ppm
            ctx.beginPath()
            ctx.move(to: CGPoint(x: sx, y: pawRefY))
            ctx.addLine(to: CGPoint(x: sx, y: sy))
            ctx.strokePath()
            ctx.fillEllipse(in: CGRect(x: sx - 3.5, y: sy - 3.5, width: 7, height: 7))
        }

        // 3. RL nearest 3 ledge corner features (white diamond markers)
        ctx.setStrokeColor(NSColor.white.cgColor)
        ctx.setFillColor(NSColor.systemTeal.withAlphaComponent(0.9).cgColor)
        ctx.setLineWidth(1.5)
        for pt in dbg.corner_pts where pt.count == 2 {
            let cx = CGFloat(pt[0]) * ppm, cy = CGFloat(pt[1]) * ppm
            ctx.beginPath()
            ctx.move(to: CGPoint(x: cx, y: cy + 5))
            ctx.addLine(to: CGPoint(x: cx + 5, y: cy))
            ctx.addLine(to: CGPoint(x: cx, y: cy - 5))
            ctx.addLine(to: CGPoint(x: cx - 5, y: cy))
            ctx.closePath()
            ctx.drawPath(using: .fillStroke)
        }

        // 4. Multi-hop parkour plan polyline (lime/magenta) + final target + immediate goal
        if let plan = dbg.plan_pts, !plan.isEmpty {
            ctx.setLineDash(phase: 0, lengths: [6, 4])
            ctx.setStrokeColor(NSColor.systemGreen.withAlphaComponent(0.82).cgColor)
            ctx.setLineWidth(2.0)
            ctx.beginPath()
            ctx.move(to: adaPt)
            for pt in plan where pt.count == 2 {
                ctx.addLine(to: CGPoint(x: CGFloat(pt[0]) * ppm, y: CGFloat(pt[1]) * ppm))
            }
            ctx.strokePath()
            ctx.setLineDash(phase: 0, lengths: [])
            ctx.setFillColor(NSColor.systemGreen.cgColor)
            for pt in plan where pt.count == 2 {
                let px = CGFloat(pt[0]) * ppm, py = CGFloat(pt[1]) * ppm
                ctx.fillEllipse(in: CGRect(x: px - 4, y: py - 4, width: 8, height: 8))
            }
        }
        if dbg.final_target.count == 2 {
            let fx = CGFloat(dbg.final_target[0]) * ppm
            let fy = CGFloat(dbg.final_target[1]) * ppm
            ctx.setLineDash(phase: 0, lengths: [5, 4])
            ctx.setStrokeColor(NSColor.systemPink.withAlphaComponent(0.75).cgColor)
            ctx.setLineWidth(1.6)
            ctx.beginPath()
            ctx.move(to: adaPt); ctx.addLine(to: CGPoint(x: fx, y: fy))
            ctx.strokePath()
            ctx.setLineDash(phase: 0, lengths: [])
            ctx.beginPath()
            ctx.move(to: CGPoint(x: fx - 8, y: fy)); ctx.addLine(to: CGPoint(x: fx + 8, y: fy))
            ctx.move(to: CGPoint(x: fx, y: fy - 8)); ctx.addLine(to: CGPoint(x: fx, y: fy + 8))
            ctx.strokePath()
            drawDebugTag("TARGET", at: CGPoint(x: fx + 8, y: fy + 4), bg: NSColor.systemPink.withAlphaComponent(0.85))
        }
        if dbg.goal.count == 2 {
            let gx = CGFloat(dbg.goal[0]) * ppm
            let gy = CGFloat(dbg.goal[1]) * ppm
            ctx.setStrokeColor(NSColor.systemYellow.cgColor)
            ctx.setLineWidth(2.0)
            ctx.strokeEllipse(in: CGRect(x: gx - 7, y: gy - 7, width: 14, height: 14))
        }

        // 5. Body min_all_z clearance threshold line (red horizontal tick) + 4 paw contact dots (Green/Red)
        let minAllY = CGFloat(dbg.min_all_z) * ppm
        ctx.setStrokeColor(NSColor.systemRed.withAlphaComponent(0.85).cgColor)
        ctx.setLineWidth(1.5)
        ctx.beginPath()
        ctx.move(to: CGPoint(x: adaPt.x - 28, y: minAllY))
        ctx.addLine(to: CGPoint(x: adaPt.x + 28, y: minAllY))
        ctx.strokePath()

        let pawKeys = ["paw_fl", "paw_fr", "paw_bl", "paw_br"]
        let contacts = pose.contacts ?? [false, false, false, false]
        for (i, k) in pawKeys.enumerated() {
            if let arr = pose.sites[k], arr.count >= 2 {
                let px = CGFloat(arr[0]) * ppm, py = CGFloat(arr[1]) * ppm
                let hit = i < contacts.count && contacts[i]
                ctx.setFillColor((hit ? NSColor.systemGreen : NSColor.systemRed).cgColor)
                ctx.fillEllipse(in: CGRect(x: px - 3.5, y: py - 3.5, width: 7, height: 7))
            }
        }

        // 6. Compact Live Telemetry HUD Card (top-right below Menu Bar)
        let solidCount = dbg.sim_ledges.filter { $0.solid }.count
        let passCount = dbg.sim_ledges.count - solidCount
        let pawStr = zip(["FL", "FR", "BL", "BR"], contacts).map { "\($0.0):\($0.1 ? "●" : "○")" }.joined(separator: " ")

        let wallCount = dbg.sim_walls?.count ?? 0
        let verStr = dbg.version ?? "v0.5.0-procedural-fox"
        let sckOk = dbg.sck_active ?? false
        let sckStr = sckOk ? "ACTIVE (ScreenCaptureKit)" : "NO PERMISSION! (Settings -> Screen Recording)"
        let lines = [
            "ADA \(verStr) | PROCEDURAL IK + PARKOUR",
            "Visual Levelizer: \(sckStr)",
            "State: \(pose.state) | Pose: \(dbg.skill_name) | Micro: \(pose.micro_anim ?? "none")",
            "Pounce: \(pose.pounce_stage ?? 0) | Vault: \(pose.clamber ?? false ? "YES" : "no") | WallKick: \(pose.wall_kick ?? false ? "YES" : "no") | Drop: \(dbg.drop_through ? "YES" : "no")",
            String(format: "Pos: (%.2f, %.2f)m | h_above: %.2fm | Pitch: %+.2frad", dbg.px, dbg.pz, pose.h_above ?? 0.0, dbg.pitch),
            String(format: "Vel: vx=%+.2f | vz=%+.2f m/s | Paws: %@", dbg.vx, dbg.vz, pawStr),
            "Level -> Ledges: \(dbg.sim_ledges.count) (\(solidCount) SOLID / \(passCount) PASS) | Walls: \(wallCount)",
            String(format: "Drives -> Groom:%.2f Sleep:%.2f Play:%.2f Affection:%.2f", dbg.obs_min, dbg.obs_max, dbg.act_norm, dbg.act_max),
        ]

        let font = NSFont.monospacedSystemFont(ofSize: 11, weight: .medium)
        let titleFont = NSFont.monospacedSystemFont(ofSize: 11.5, weight: .bold)
        let cardW: CGFloat = 478
        let lineH: CGFloat = 16
        let cardH: CGFloat = CGFloat(lines.count) * lineH + 18
        let cardRect = CGRect(x: bounds.width - cardW - 18, y: bounds.height - cardH - 48, width: cardW, height: cardH)

        let bgPath = NSBezierPath(roundedRect: cardRect, xRadius: 10, yRadius: 10)
        NSColor(calibratedRed: 0.07, green: 0.09, blue: 0.13, alpha: 0.88).setFill()
        bgPath.fill()
        (sckOk ? NSColor.systemCyan : NSColor.systemOrange).withAlphaComponent(0.65).setStroke()
        bgPath.lineWidth = 1.3
        bgPath.stroke()

        for (i, line) in lines.enumerated() {
            let y = cardRect.maxY - 22 - CGFloat(i) * lineH
            let fg: NSColor
            if i == 0 {
                fg = .systemCyan
            } else if i == 1 {
                fg = sckOk ? .systemGreen : .systemOrange
            } else {
                fg = NSColor.white.withAlphaComponent(0.94)
            }
            let attrs: [NSAttributedString.Key: Any] = [
                .font: (i == 0 || (i == 1 && !sckOk)) ? titleFont : font,
                .foregroundColor: fg,
            ]
            NSString(string: line).draw(at: CGPoint(x: cardRect.minX + 12, y: y), withAttributes: attrs)
        }

        ctx.restoreGState()
    }

    private func drawSparkles(_ ctx: CGContext) {
        guard !sparkles.isEmpty else { return }
        ctx.saveGState()
        for sp in sparkles {
            let a = max(0, min(1, sp.life / sp.maxLife))
            let r = sp.size * (0.4 + 0.6 * sin(a * CGFloat.pi))
            let col = sp.isWarm
                ? NSColor(calibratedRed: 1.0, green: 0.78, blue: 0.88, alpha: a * 0.92).cgColor
                : NSColor(calibratedRed: 0.70, green: 0.97, blue: 1.0, alpha: a * 0.92).cgColor
            ctx.setFillColor(col)
            // Cute 4-point star glint
            ctx.beginPath()
            ctx.move(to: CGPoint(x: sp.x, y: sp.y + r))
            ctx.addQuadCurve(to: CGPoint(x: sp.x + r, y: sp.y), control: CGPoint(x: sp.x + r * 0.22, y: sp.y + r * 0.22))
            ctx.addQuadCurve(to: CGPoint(x: sp.x, y: sp.y - r), control: CGPoint(x: sp.x + r * 0.22, y: sp.y - r * 0.22))
            ctx.addQuadCurve(to: CGPoint(x: sp.x - r, y: sp.y), control: CGPoint(x: sp.x - r * 0.22, y: sp.y - r * 0.22))
            ctx.addQuadCurve(to: CGPoint(x: sp.x, y: sp.y + r), control: CGPoint(x: sp.x - r * 0.22, y: sp.y + r * 0.22))
            ctx.fillPath()
        }
        ctx.restoreGState()
    }

    // MARK: - Primitives
    private func drawContactShadow(_ ctx: CGContext, center: CGPoint, rx: CGFloat, ry: CGFloat, alpha: CGFloat) {
        ctx.saveGState()
        let rect = CGRect(x: center.x - rx, y: center.y - ry, width: rx * 2, height: ry * 2)
        ctx.setFillColor(NSColor(calibratedRed: 0.10, green: 0.18, blue: 0.30, alpha: alpha).cgColor)
        ctx.fillEllipse(in: rect)
        ctx.restoreGState()
    }

    private func fillGradientPath(
        _ ctx: CGContext,
        path: CGPath,
        colors: [CGColor],
        locations: [CGFloat],
        start: CGPoint,
        end: CGPoint,
        stroke: CGColor,
        lineWidth: CGFloat
    ) {
        ctx.saveGState()
        ctx.addPath(path)
        ctx.clip()
        if let grad = CGGradient(colorsSpace: colorSpace, colors: colors as CFArray, locations: locations) {
            ctx.drawLinearGradient(grad, start: start, end: end, options: [.drawsBeforeStartLocation, .drawsAfterEndLocation])
        }
        ctx.restoreGState()

        if lineWidth > 0 {
            ctx.saveGState()
            ctx.addPath(path)
            ctx.setStrokeColor(stroke)
            ctx.setLineWidth(lineWidth)
            ctx.setLineJoin(.round)
            ctx.setLineCap(.round)
            ctx.strokePath()
            ctx.restoreGState()
        }
    }

    /// Tapered anatomical digitigrade fox leg: plush upper thigh/shoulder -> slim ankle -> dainty curved paw!
    private func drawAnatomicalFoxLeg(
        _ ctx: CGContext,
        hip: CGPoint,
        knee: CGPoint,
        paw: CGPoint,
        facing f: CGFloat,
        absYaw: CGFloat,
        scale s: CGFloat,
        isFar: Bool,
        isHind: Bool
    ) {
        let rHip = (isHind ? 0.025 : 0.020) * s
        let rKnee = (isHind ? 0.015 : 0.014) * s
        let rAnkle = 0.011 * s
        let pawPt = CGPoint(x: paw.x + f * 0.010 * s * absYaw, y: paw.y + 0.005 * s)

        // Build clean smooth tapered hull using 3-circle tangent envelope (NEVER twists or bow-ties!)
        func circleTangentHull(_ c1: CGPoint, _ r1: CGFloat, _ c2: CGPoint, _ r2: CGFloat) -> CGPath {
            let dx = c2.x - c1.x, dy = c2.y - c1.y
            let d = max(0.5, hypot(dx, dy))
            let nx = -dy / d, ny = dx / d
            let p = CGMutablePath()
            p.move(to: CGPoint(x: c1.x + nx * r1, y: c1.y + ny * r1))
            p.addLine(to: CGPoint(x: c2.x + nx * r2, y: c2.y + ny * r2))
            p.addArc(center: c2, radius: r2, startAngle: atan2(ny, nx), endAngle: atan2(-ny, -nx), clockwise: true)
            p.addLine(to: CGPoint(x: c1.x - nx * r1, y: c1.y - ny * r1))
            p.addArc(center: c1, radius: r1, startAngle: atan2(-ny, -nx), endAngle: atan2(ny, nx), clockwise: true)
            p.closeSubpath()
            return p
        }

        let upperSeg = circleTangentHull(hip, rHip, knee, rKnee)
        let lowerSeg = circleTangentHull(knee, rKnee, pawPt, rAnkle)

        // Cute dainty rounded fox paw pad extending gently forward
        let pawW = (0.026 + 0.008 * absYaw) * s
        let pawH = 0.018 * s
        let pawRect = CGRect(x: pawPt.x - pawW * 0.42 + f * 0.005 * s * absYaw, y: pawPt.y - pawH * 0.55, width: pawW, height: pawH)
        let pawPath = CGPath(roundedRect: pawRect, cornerWidth: pawH * 0.48, cornerHeight: pawH * 0.48, transform: nil)

        let topCol = isFar ? furFarTint : furPure
        let midCol = isFar ? furIceLight : furIceLight
        let tipCol = isFar ? furShadow : furCyanTip

        // 1. Unified outer ink stroke (stroke first, then fill inside so interior segment seams vanish!)
        ctx.saveGState()
        ctx.setStrokeColor(lineArt)
        ctx.setLineWidth(3.4)
        ctx.setLineJoin(.round)
        ctx.addPath(upperSeg); ctx.strokePath()
        ctx.addPath(lowerSeg); ctx.strokePath()
        ctx.addPath(pawPath); ctx.strokePath()
        ctx.restoreGState()

        // 2. Smooth snow-white -> icy-cyan fur gradient clipped inside unified leg + paw
        ctx.saveGState()
        ctx.addPath(upperSeg)
        ctx.addPath(lowerSeg)
        ctx.addPath(pawPath)
        ctx.clip()
        if let grad = CGGradient(colorsSpace: colorSpace, colors: [topCol, midCol, tipCol] as CFArray, locations: [0.0, 0.55, 1.0]) {
            ctx.drawLinearGradient(grad, start: hip, end: CGPoint(x: pawPt.x, y: pawRect.minY), options: [.drawsBeforeStartLocation, .drawsAfterEndLocation])
        }
        ctx.restoreGState()

        // 3. Two delicate cute toe lines on front of paw
        ctx.saveGState()
        ctx.setStrokeColor(lineArt.copy(alpha: 0.72) ?? lineArt)
        ctx.setLineWidth(1.1)
        ctx.setLineCap(.round)
        for off in [-0.004 * s, 0.004 * s] {
            let tx = pawRect.midX + f * 0.003 * s * absYaw + off
            ctx.beginPath()
            ctx.move(to: CGPoint(x: tx, y: pawRect.minY + 1.0))
            ctx.addLine(to: CGPoint(x: tx, y: pawRect.minY + 0.008 * s))
            ctx.strokePath()
        }
        ctx.restoreGState()
    }

    private func drawIllustratedTorso(
        _ ctx: CGContext,
        pelvis: CGPoint,
        chest: CGPoint,
        headCenter: CGPoint,
        absYaw: CGFloat,
        sign f: CGFloat,
        scale s: CGFloat,
        isGrabbed: Bool
    ) {
        let bodyW = (0.094 + 0.014 * (1.0 - absYaw)) * s
        let neckStart = lerpPt(pelvis, chest, 0.72)
        let neckLine = CGMutablePath()
        neckLine.move(to: neckStart)
        neckLine.addLine(to: CGPoint(x: headCenter.x, y: headCenter.y - 0.014 * s))
        let neckOut = neckLine.copy(strokingWithWidth: 0.070 * s + 3.6, lineCap: .round, lineJoin: .round, miterLimit: 4)
        let neckFill = neckLine.copy(strokingWithWidth: 0.070 * s, lineCap: .round, lineJoin: .round, miterLimit: 4)

        let spineStart = isGrabbed ? CGPoint(x: chest.x, y: chest.y - 0.082 * s) : pelvis
        let torsoLine = CGMutablePath()
        torsoLine.move(to: spineStart)
        torsoLine.addLine(to: chest)
        let torsoOut = torsoLine.copy(strokingWithWidth: bodyW + 3.6, lineCap: .round, lineJoin: .round, miterLimit: 4)
        let torsoFill = torsoLine.copy(strokingWithWidth: bodyW, lineCap: .round, lineJoin: .round, miterLimit: 4)

        ctx.saveGState()
        ctx.setFillColor(lineArt)
        ctx.addPath(torsoOut); ctx.addPath(neckOut); ctx.fillPath()
        ctx.restoreGState()

        // 3-stop fur gradient with soft underbelly volume shading!
        ctx.saveGState()
        ctx.addPath(torsoFill); ctx.addPath(neckFill); ctx.clip()
        let topY = max(chest.y, headCenter.y) + 0.04 * s
        let botY = min(pelvis.y, spineStart.y) - 0.055 * s
        if let grad = CGGradient(colorsSpace: colorSpace, colors: [furPure, furIceLight, furShadow] as CFArray, locations: [0.0, 0.62, 1.0]) {
            ctx.drawLinearGradient(grad, start: CGPoint(x: chest.x, y: topY), end: CGPoint(x: chest.x, y: botY), options: [.drawsBeforeStartLocation, .drawsAfterEndLocation])
        }
        // Soft ambient occlusion shadow cast directly under the chin!
        ctx.setFillColor(chinAO)
        ctx.fillEllipse(in: CGRect(x: headCenter.x - 0.055 * s, y: headCenter.y - 0.088 * s, width: 0.110 * s, height: 0.048 * s))
        ctx.restoreGState()

        // Glowing icy shoulder spirit swirl (3/4 view)
        if absYaw > 0.25 {
            ctx.saveGState()
            ctx.setStrokeColor(swirlGlow.copy(alpha: 0.88 * absYaw) ?? swirlGlow)
            ctx.setLineWidth(1.9)
            ctx.setLineCap(.round)
            let sw = lerpPt(pelvis, chest, 0.56)
            ctx.addArc(center: sw, radius: 0.019 * s, startAngle: 0.3, endAngle: 4.8, clockwise: false)
            ctx.strokePath()
            ctx.addArc(center: CGPoint(x: sw.x - f * 0.003 * s, y: sw.y), radius: 0.009 * s, startAngle: 0.9, endAngle: 5.1, clockwise: false)
            ctx.strokePath()
            ctx.restoreGState()
        }
    }

    /// Soft strokeless fur blend over shoulder/hip joints so limbs emerge organically from torso fur!
    private func drawSocketFurBlend(_ ctx: CGContext, at center: CGPoint, radius r: CGFloat) {
        ctx.saveGState()
        ctx.setShadow(offset: .zero, blur: 0, color: nil)
        let rect = CGRect(x: center.x - r, y: center.y - r * 0.85, width: r * 2, height: r * 1.75)
        ctx.addEllipse(in: rect)
        ctx.clip()
        if let grad = CGGradient(colorsSpace: colorSpace, colors: [furPure, furIceLight] as CFArray, locations: [0.0, 1.0]) {
            ctx.drawLinearGradient(grad, start: CGPoint(x: center.x, y: rect.maxY), end: CGPoint(x: center.x, y: rect.minY), options: [.drawsBeforeStartLocation, .drawsAfterEndLocation])
        }
        ctx.restoreGState()
    }

    /// Seamless feathered fluffy chest ruff (open smooth top blends into neck, crisp feathered bottom locks!).
    private func drawChestRuff(_ ctx: CGContext, chest: CGPoint, headCenter: CGPoint, absYaw: CGFloat, sign f: CGFloat, scale s: CGFloat) {
        let rc = CGPoint(x: chest.x + f * 0.032 * s * absYaw, y: lerpPt(chest, headCenter, 0.35).y)
        let rw = (0.056 - 0.014 * absYaw) * s
        let rh = 0.062 * s

        // 1. Soft closed fill extending gently up behind chin (no flat top stroke line!)
        let fillPath = CGMutablePath()
        fillPath.move(to: CGPoint(x: rc.x - rw, y: rc.y + rh * 0.32))
        fillPath.addQuadCurve(to: CGPoint(x: rc.x - rw * 0.52, y: rc.y - rh * 0.58), control: CGPoint(x: rc.x - rw * 0.95, y: rc.y - rh * 0.20))
        fillPath.addQuadCurve(to: CGPoint(x: rc.x - rw * 0.28, y: rc.y - rh * 0.38), control: CGPoint(x: rc.x - rw * 0.36, y: rc.y - rh * 0.50))
        fillPath.addQuadCurve(to: CGPoint(x: rc.x, y: rc.y - rh * 0.95), control: CGPoint(x: rc.x - rw * 0.16, y: rc.y - rh * 0.78))
        fillPath.addQuadCurve(to: CGPoint(x: rc.x + rw * 0.28, y: rc.y - rh * 0.38), control: CGPoint(x: rc.x + rw * 0.16, y: rc.y - rh * 0.78))
        fillPath.addQuadCurve(to: CGPoint(x: rc.x + rw * 0.52, y: rc.y - rh * 0.58), control: CGPoint(x: rc.x + rw * 0.36, y: rc.y - rh * 0.50))
        fillPath.addQuadCurve(to: CGPoint(x: rc.x + rw, y: rc.y + rh * 0.32), control: CGPoint(x: rc.x + rw * 0.95, y: rc.y - rh * 0.20))
        fillPath.addQuadCurve(to: CGPoint(x: rc.x - rw, y: rc.y + rh * 0.32), control: CGPoint(x: rc.x, y: rc.y + rh * 0.55))
        fillPath.closeSubpath()

        fillGradientPath(
            ctx,
            path: fillPath,
            colors: [furPure, furIceLight],
            locations: [0.0, 1.0],
            start: CGPoint(x: rc.x, y: rc.y + rh * 0.3),
            end: CGPoint(x: rc.x, y: rc.y - rh),
            stroke: NSColor.clear.cgColor,
            lineWidth: 0
        )

        // 2. Stroke ONLY the feathered lower fur locks (open top blends invisibly under chin!)
        let strokeLocks = CGMutablePath()
        strokeLocks.move(to: CGPoint(x: rc.x - rw * 0.92, y: rc.y + rh * 0.05))
        strokeLocks.addQuadCurve(to: CGPoint(x: rc.x - rw * 0.52, y: rc.y - rh * 0.58), control: CGPoint(x: rc.x - rw * 0.88, y: rc.y - rh * 0.30))
        strokeLocks.addQuadCurve(to: CGPoint(x: rc.x - rw * 0.28, y: rc.y - rh * 0.38), control: CGPoint(x: rc.x - rw * 0.36, y: rc.y - rh * 0.50))
        strokeLocks.addQuadCurve(to: CGPoint(x: rc.x, y: rc.y - rh * 0.95), control: CGPoint(x: rc.x - rw * 0.16, y: rc.y - rh * 0.78))
        strokeLocks.addQuadCurve(to: CGPoint(x: rc.x + rw * 0.28, y: rc.y - rh * 0.38), control: CGPoint(x: rc.x + rw * 0.16, y: rc.y - rh * 0.78))
        strokeLocks.addQuadCurve(to: CGPoint(x: rc.x + rw * 0.52, y: rc.y - rh * 0.58), control: CGPoint(x: rc.x + rw * 0.36, y: rc.y - rh * 0.50))
        strokeLocks.addQuadCurve(to: CGPoint(x: rc.x + rw * 0.92, y: rc.y + rh * 0.05), control: CGPoint(x: rc.x + rw * 0.88, y: rc.y - rh * 0.30))

        ctx.saveGState()
        ctx.addPath(strokeLocks)
        ctx.setStrokeColor(lineArt.copy(alpha: 0.75) ?? lineArt)
        ctx.setLineWidth(1.45)
        ctx.setLineCap(.round)
        ctx.setLineJoin(.round)
        ctx.strokePath()
        ctx.restoreGState()
    }

    private func drawLoafBody(_ ctx: CGContext, center: CGPoint, absYaw: CGFloat, sign f: CGFloat, scale s: CGFloat) {
        let rx = (0.098 + 0.024 * absYaw) * s
        let ry = 0.062 * s
        let rect = CGRect(x: center.x - rx, y: center.y - ry, width: rx * 2, height: ry * 2)
        let path = CGPath(roundedRect: rect, cornerWidth: ry * 0.90, cornerHeight: ry * 0.90, transform: nil)
        fillGradientPath(ctx, path: path, colors: [furPure, furIceLight, furShadow], locations: [0.0, 0.65, 1.0], start: CGPoint(x: center.x, y: rect.maxY), end: CGPoint(x: center.x, y: rect.minY), stroke: lineArt, lineWidth: 1.9)

        for side in [-1.0, 1.0] {
            let px = center.x + f * 0.03 * s * absYaw + CGFloat(side) * 0.025 * s
            let py = rect.minY + 0.009 * s
            let pRect = CGRect(x: px - 0.014 * s, y: py - 0.009 * s, width: 0.028 * s, height: 0.018 * s)
            fillGradientPath(ctx, path: CGPath(ellipseIn: pRect, transform: nil), colors: [furIceLight, furCyanTip], locations: [0.0, 1.0], start: CGPoint(x: px, y: pRect.maxY), end: CGPoint(x: px, y: pRect.minY), stroke: lineArt, lineWidth: 1.35)
        }
    }

    private func drawLushPlumedTail(_ ctx: CGContext, base: CGPoint, p1: CGPoint, p2: CGPoint, p3: CGPoint, tip: CGPoint, scale s: CGFloat) {
        let spine = [base, p1, p2, p3, tip]
        let widths: [CGFloat] = [0.024 * s, 0.048 * s, 0.058 * s, 0.042 * s, 0.002 * s]

        var leftPts: [CGPoint] = []
        var rightPts: [CGPoint] = []
        for i in 0..<spine.count {
            let prev = spine[max(0, i - 1)]
            let next = spine[min(spine.count - 1, i + 1)]
            let dx = next.x - prev.x, dy = next.y - prev.y
            let len = max(1.0, hypot(dx, dy))
            let nx = -dy / len, ny = dx / len
            leftPts.append(CGPoint(x: spine[i].x + nx * widths[i], y: spine[i].y + ny * widths[i]))
            rightPts.append(CGPoint(x: spine[i].x - nx * widths[i], y: spine[i].y - ny * widths[i]))
        }

        let path = CGMutablePath()
        path.move(to: leftPts[0])
        for i in 1..<leftPts.count {
            path.addQuadCurve(to: lerpPt(leftPts[i - 1], leftPts[i], 0.5), control: leftPts[i - 1])
        }
        path.addQuadCurve(to: tip, control: leftPts[leftPts.count - 2])
        // Soft cloud-like S-curved fox tail plume (smooth rounded fur wisps, no jagged zigzags!)
        let tuft1 = CGPoint(x: rightPts[3].x + (rightPts[3].x - p3.x) * 0.16, y: rightPts[3].y + (rightPts[3].y - p3.y) * 0.16)
        let tuft2 = CGPoint(x: rightPts[2].x + (rightPts[2].x - p2.x) * 0.18, y: rightPts[2].y + (rightPts[2].y - p2.y) * 0.18)
        path.addQuadCurve(to: tuft1, control: lerpPt(tip, rightPts[3], 0.45))
        path.addQuadCurve(to: lerpPt(rightPts[3], rightPts[2], 0.35), control: lerpPt(tuft1, p3, 0.18))
        path.addQuadCurve(to: tuft2, control: lerpPt(rightPts[3], rightPts[2], 0.72))
        path.addQuadCurve(to: rightPts[1], control: lerpPt(tuft2, rightPts[1], 0.48))
        path.addQuadCurve(to: rightPts[0], control: rightPts[1])
        path.closeSubpath()

        fillGradientPath(ctx, path: path, colors: [furCyanTip, furIceLight, furPure], locations: [0.0, 0.45, 1.0], start: tip, end: base, stroke: lineArt, lineWidth: 1.85)

        // Delicate luminous spirit flame swirl inside tail plume
        ctx.saveGState()
        ctx.setStrokeColor(swirlGlow)
        ctx.setLineWidth(1.9)
        ctx.setLineCap(.round)
        ctx.beginPath()
        ctx.move(to: lerpPt(p1, p2, 0.22))
        ctx.addQuadCurve(to: lerpPt(p2, p3, 0.85), control: CGPoint(x: p2.x + 0.014 * s, y: p2.y + 0.014 * s))
        ctx.strokePath()
        ctx.restoreGState()
    }

    private func drawSpiritFoxHead(
        _ ctx: CGContext,
        center: CGPoint,
        scale s: CGFloat,
        headPitch: CGFloat,
        headTilt: CGFloat,
        earLPitch: CGFloat,
        earRPitch: CGFloat,
        earMode: String,
        yaw: CGFloat,
        lookPt: CGPoint,
        expression: String,
        microPhase: CGFloat,
        blink: Double,
        affection: Double
    ) {
        let absYaw = min(1.0, abs(yaw))
        let f: CGFloat = yaw >= 0 ? 1.0 : -1.0

        ctx.saveGState()
        ctx.translateBy(x: center.x, y: center.y)
        ctx.rotate(by: -headPitch * (0.28 + 0.44 * absYaw) + headTilt)

        let rx = 0.086 * s
        let ry = 0.077 * s

        // 1. Expressive Ear Choreography (perk / airplane / sleepy / independent single-ear twitch!)
        var earModL: CGFloat = 0.0
        var earModR: CGFloat = 0.0
        switch earMode {
        case "perk":     earModL = -0.10; earModR = 0.10
        case "airplane": earModL = 0.34;  earModR = -0.34
        case "sleepy":   earModL = 0.22;  earModR = -0.22
        case "twitch_l": earModL = CGFloat(sin(animClock * 42.0)) * 0.24
        case "twitch_r": earModR = CGFloat(sin(animClock * 42.0)) * 0.24
        default: break
        }

        let earBounceL = (earLPitch - headPitch) * 0.45 + earModL
        let earBounceR = (earRPitch - headPitch) * 0.45 + earModR
        let leftEarX = -rx * (0.58 - 0.16 * yaw)
        let rightEarX = rx * (0.58 + 0.16 * yaw)
        let leftEarAng = (0.38 - 0.11 * yaw) + earBounceL
        let rightEarAng = (-0.38 - 0.11 * yaw) + earBounceR

        if yaw >= 0 {
            drawFoxEar(ctx, base: CGPoint(x: rightEarX, y: ry * 0.60), angle: rightEarAng, length: (0.128 - 0.008 * absYaw) * s, width: 0.054 * s, isFar: absYaw > 0.35)
            drawFoxEar(ctx, base: CGPoint(x: leftEarX, y: ry * 0.58), angle: leftEarAng, length: 0.136 * s, width: 0.058 * s, isFar: false)
        } else {
            drawFoxEar(ctx, base: CGPoint(x: leftEarX, y: ry * 0.60), angle: leftEarAng, length: (0.128 - 0.008 * absYaw) * s, width: 0.054 * s, isFar: absYaw > 0.35)
            drawFoxEar(ctx, base: CGPoint(x: rightEarX, y: ry * 0.58), angle: rightEarAng, length: 0.136 * s, width: 0.058 * s, isFar: false)
        }

        // 2. Plush Illustrated Fox Head Silhouette with Soft Cheek Fluff & Crown Tuft
        let headPath = CGMutablePath()
        headPath.move(to: CGPoint(x: 0, y: ry * 1.02))
        headPath.addQuadCurve(to: CGPoint(x: f * rx * 0.12, y: ry * 1.18), control: CGPoint(x: f * rx * 0.04, y: ry * 1.12))
        headPath.addQuadCurve(to: CGPoint(x: f * rx * 0.24, y: ry * 0.98), control: CGPoint(x: f * rx * 0.20, y: ry * 1.08))
        headPath.addQuadCurve(to: CGPoint(x: rx * 1.02, y: 0.06 * ry), control: CGPoint(x: rx * 0.96, y: ry * 0.80))
        headPath.addQuadCurve(to: CGPoint(x: rx * 1.20, y: -0.18 * ry), control: CGPoint(x: rx * 1.14, y: -0.04 * ry))
        headPath.addLine(to: CGPoint(x: rx * 0.95, y: -0.34 * ry))
        headPath.addQuadCurve(to: CGPoint(x: rx * 1.06, y: -0.52 * ry), control: CGPoint(x: rx * 1.05, y: -0.43 * ry))
        headPath.addQuadCurve(to: CGPoint(x: 0, y: -ry * 0.96), control: CGPoint(x: rx * 0.60, y: -ry * 0.98))
        headPath.addQuadCurve(to: CGPoint(x: -rx * 1.06, y: -0.52 * ry), control: CGPoint(x: -rx * 0.60, y: -ry * 0.98))
        headPath.addLine(to: CGPoint(x: -rx * 0.95, y: -0.34 * ry))
        headPath.addQuadCurve(to: CGPoint(x: -rx * 1.20, y: -0.18 * ry), control: CGPoint(x: -rx * 1.14, y: -0.26 * ry))
        headPath.addQuadCurve(to: CGPoint(x: -rx * 1.02, y: 0.06 * ry), control: CGPoint(x: -rx * 1.14, y: -0.04 * ry))
        headPath.addQuadCurve(to: CGPoint(x: 0, y: ry * 1.02), control: CGPoint(x: -rx * 0.96, y: ry * 0.80))
        headPath.closeSubpath()

        fillGradientPath(ctx, path: headPath, colors: [furPure, furIceLight, furShadow], locations: [0.0, 0.72, 1.0], start: CGPoint(x: 0, y: ry), end: CGPoint(x: 0, y: -ry), stroke: lineArt, lineWidth: 1.9)

        let fx = yaw * rx * 0.25

        // 3. Glowing Forehead Swirl
        drawForeheadSwirl(ctx, at: CGPoint(x: fx, y: ry * 0.44), size: rx * 0.28)

        // 4. Soft Rosy Cheek Blush
        let blushA: CGFloat = (expression == "happy" || expression == "yawn") ? 0.56 : CGFloat(0.16 + 0.18 * affection)
        ctx.setFillColor(NSColor(calibratedRed: 0.98, green: 0.62, blue: 0.74, alpha: blushA).cgColor)
        ctx.fillEllipse(in: CGRect(x: fx - rx * 0.62, y: -ry * 0.42, width: rx * 0.34, height: ry * 0.18))
        ctx.fillEllipse(in: CGRect(x: fx + rx * 0.28, y: -ry * 0.42, width: rx * 0.34, height: ry * 0.18))

        // 5. Huge Luminous Sapphire-Cyan Anime Eyes
        let dxLook = Double(lookPt.x - center.x), dyLook = Double(lookPt.y - center.y)
        let dLook = max(1.0, hypot(dxLook, dyLook))
        let gx = CGFloat(dxLook / dLook) * rx * 0.075
        let gy = CGFloat(dyLook / dLook) * ry * 0.075

        let eyeSpan = rx * (0.42 - 0.05 * absYaw)
        let leftEyeScale = 1.0 + 0.06 * yaw - 0.10 * max(0, -yaw)
        let rightEyeScale = 1.0 - 0.06 * yaw - 0.10 * max(0, yaw)
        let eyeY = -ry * 0.05

        drawLuminousEye(ctx, center: CGPoint(x: fx - eyeSpan, y: eyeY), radius: rx * 0.27 * leftEyeScale, gaze: CGPoint(x: gx, y: gy), expression: expression, blink: blink)
        drawLuminousEye(ctx, center: CGPoint(x: fx + eyeSpan, y: eyeY), radius: rx * 0.27 * rightEyeScale, gaze: CGPoint(x: gx, y: gy), expression: expression, blink: blink)

        // 6. Nose & Expressive Animated Mouth (`:3` / cute pink yawn / tiny `o` surprise!)
        let noseX = fx + yaw * rx * 0.04
        let noseY = -ry * 0.31
        ctx.setFillColor(NSColor(calibratedRed: 0.19, green: 0.25, blue: 0.36, alpha: 1.0).cgColor)
        ctx.fillEllipse(in: CGRect(x: noseX - 3.0, y: noseY - 1.9, width: 6.0, height: 4.0))

        let my = noseY - 5.2
        if expression == "yawn" {
            // Adorable animated pink yawn!
            let open = sin(microPhase * CGFloat.pi)
            let yw = rx * (0.12 + 0.14 * open)
            let yh = ry * (0.08 + 0.24 * open)
            let yRect = CGRect(x: noseX - yw, y: my - yh * 1.1, width: yw * 2, height: yh * 1.45)
            ctx.setFillColor(NSColor(calibratedRed: 0.94, green: 0.56, blue: 0.66, alpha: 0.95).cgColor)
            ctx.setStrokeColor(lineArt)
            ctx.setLineWidth(1.4)
            ctx.addEllipse(in: yRect)
            ctx.drawPath(using: .fillStroke)
        } else if expression == "surprised" || expression == "wide" {
            // Tiny surprised 'o'
            let oRect = CGRect(x: noseX - 3.2, y: my - 4.0, width: 6.4, height: 5.5)
            ctx.setFillColor(NSColor(calibratedRed: 0.94, green: 0.62, blue: 0.70, alpha: 0.90).cgColor)
            ctx.setStrokeColor(lineArt)
            ctx.setLineWidth(1.3)
            ctx.addEllipse(in: oRect)
            ctx.drawPath(using: .fillStroke)
        } else {
            ctx.setStrokeColor(NSColor(calibratedRed: 0.22, green: 0.29, blue: 0.40, alpha: 0.95).cgColor)
            ctx.setLineWidth(1.55)
            ctx.setLineCap(.round)
            let mw = rx * 0.14
            ctx.beginPath()
            ctx.move(to: CGPoint(x: noseX - mw * 1.4, y: my + 1.5))
            ctx.addQuadCurve(to: CGPoint(x: noseX, y: my + 2.0), control: CGPoint(x: noseX - mw * 0.7, y: my - 4.0))
            ctx.addQuadCurve(to: CGPoint(x: noseX + mw * 1.4, y: my + 1.5), control: CGPoint(x: noseX + mw * 0.7, y: my - 4.0))
            ctx.strokePath()
        }

        // 7. Wispy Whiskers
        ctx.setStrokeColor(lineArt.copy(alpha: 0.50) ?? lineArt)
        ctx.setLineWidth(1.0)
        for side in [-1.0, 1.0] {
            let sx = CGFloat(side)
            for row in [-1.0, 1.0] {
                let wy = -ry * 0.32 + CGFloat(row) * 3.6
                ctx.beginPath()
                ctx.move(to: CGPoint(x: fx + sx * rx * 0.70, y: wy))
                ctx.addQuadCurve(to: CGPoint(x: fx + sx * rx * 1.36, y: wy + CGFloat(row) * 2.8 - 1.4), control: CGPoint(x: fx + sx * rx * 1.05, y: wy + 1.4))
                ctx.strokePath()
            }
        }

        ctx.restoreGState()
    }

    private func drawFoxEar(_ ctx: CGContext, base: CGPoint, angle: CGFloat, length: CGFloat, width: CGFloat, isFar: Bool) {
        ctx.saveGState()
        ctx.translateBy(x: base.x, y: base.y)
        ctx.rotate(by: angle)

        let earPath = CGMutablePath()
        earPath.move(to: CGPoint(x: -width * 0.52, y: -width * 0.18))
        earPath.addQuadCurve(to: CGPoint(x: 0, y: length), control: CGPoint(x: -width * 0.62, y: length * 0.55))
        earPath.addQuadCurve(to: CGPoint(x: width * 0.52, y: -width * 0.18), control: CGPoint(x: width * 0.62, y: length * 0.55))
        earPath.closeSubpath()

        fillGradientPath(ctx, path: earPath, colors: [furCyanTip, isFar ? furFarTint : furPure], locations: [0.0, 0.72], start: CGPoint(x: 0, y: length), end: CGPoint(x: 0, y: 0), stroke: lineArt, lineWidth: 1.85)

        let innerPath = CGMutablePath()
        innerPath.move(to: CGPoint(x: -width * 0.28, y: width * 0.05))
        innerPath.addQuadCurve(to: CGPoint(x: 0, y: length * 0.72), control: CGPoint(x: -width * 0.34, y: length * 0.42))
        innerPath.addQuadCurve(to: CGPoint(x: width * 0.28, y: width * 0.05), control: CGPoint(x: width * 0.34, y: length * 0.42))
        innerPath.closeSubpath()

        fillGradientPath(ctx, path: innerPath, colors: [innerEarTop, innerEarBot], locations: [0.0, 1.0], start: CGPoint(x: 0, y: length * 0.72), end: CGPoint(x: 0, y: 0), stroke: NSColor.clear.cgColor, lineWidth: 0)
        ctx.restoreGState()
    }

    private func drawForeheadSwirl(_ ctx: CGContext, at center: CGPoint, size: CGFloat) {
        ctx.saveGState()
        ctx.translateBy(x: center.x, y: center.y)
        ctx.setStrokeColor(NSColor(calibratedRed: 0.72, green: 0.94, blue: 1.0, alpha: 0.92).cgColor)
        ctx.setLineWidth(1.75)
        ctx.setLineCap(.round)
        for sx in [-1.0, 1.0] {
            let sgn = CGFloat(sx)
            ctx.beginPath()
            ctx.move(to: CGPoint(x: 0, y: -size * 0.55))
            ctx.addCurve(to: CGPoint(x: sgn * size * 0.55, y: size * 0.35), control1: CGPoint(x: sgn * size * 0.65, y: -size * 0.25), control2: CGPoint(x: sgn * size * 0.85, y: size * 0.30))
            ctx.addQuadCurve(to: CGPoint(x: sgn * size * 0.10, y: size * 0.12), control: CGPoint(x: sgn * size * 0.25, y: size * 0.55))
            ctx.strokePath()
        }
        ctx.restoreGState()
    }

    private func drawLuminousEye(_ ctx: CGContext, center: CGPoint, radius r: CGFloat, gaze: CGPoint, expression: String, blink: Double) {
        ctx.saveGState()
        let lashColor = NSColor(calibratedRed: 0.10, green: 0.15, blue: 0.28, alpha: 1.0).cgColor

        if expression == "happy" {
            ctx.setStrokeColor(lashColor)
            ctx.setLineWidth(2.6)
            ctx.setLineCap(.round)
            ctx.beginPath()
            ctx.move(to: CGPoint(x: center.x - r * 0.9, y: center.y - r * 0.1))
            ctx.addQuadCurve(to: CGPoint(x: center.x + r * 0.9, y: center.y - r * 0.1), control: CGPoint(x: center.x, y: center.y + r * 0.85))
            ctx.strokePath()
            ctx.restoreGState()
            return
        }

        if expression == "sleepy" || blink > 0.72 {
            ctx.setStrokeColor(lashColor)
            ctx.setLineWidth(2.3)
            ctx.setLineCap(.round)
            ctx.beginPath()
            ctx.move(to: CGPoint(x: center.x - r * 0.88, y: center.y + r * 0.05))
            ctx.addQuadCurve(to: CGPoint(x: center.x + r * 0.88, y: center.y + r * 0.05), control: CGPoint(x: center.x, y: center.y - r * 0.35))
            ctx.strokePath()
            ctx.restoreGState()
            return
        }

        let wideScale: CGFloat = (expression == "surprised" || expression == "wide") ? 1.14 : 1.0
        let openFrac = max(0.18, CGFloat(1.0 - blink))
        let rx = r * 1.02 * wideScale
        let ry = r * 1.08 * wideScale * openFrac
        let eyeRect = CGRect(x: center.x - rx, y: center.y - ry, width: rx * 2, height: ry * 2)

        ctx.setFillColor(NSColor.white.cgColor)
        ctx.fillEllipse(in: eyeRect)

        ctx.saveGState()
        ctx.addEllipse(in: eyeRect)
        ctx.clip()

        let ic = CGPoint(x: center.x + gaze.x, y: center.y + gaze.y)
        let irisR = rx * 0.86
        let irisRect = CGRect(x: ic.x - irisR, y: ic.y - irisR * 1.02, width: irisR * 2, height: irisR * 2.04)
        ctx.addEllipse(in: irisRect)
        ctx.clip()

        let topIris = NSColor(calibratedRed: 0.06, green: 0.15, blue: 0.38, alpha: 1.0).cgColor
        let midIris = NSColor(calibratedRed: 0.10, green: 0.56, blue: 0.88, alpha: 1.0).cgColor
        let botIris = NSColor(calibratedRed: 0.50, green: 0.95, blue: 1.00, alpha: 1.0).cgColor
        if let grad = CGGradient(colorsSpace: colorSpace, colors: [topIris, midIris, botIris] as CFArray, locations: [0.0, 0.56, 1.0]) {
            ctx.drawLinearGradient(grad, start: CGPoint(x: ic.x, y: ic.y + irisR), end: CGPoint(x: ic.x, y: ic.y - irisR), options: [.drawsBeforeStartLocation, .drawsAfterEndLocation])
        }

        let pr = irisR * 0.45
        ctx.setFillColor(NSColor(calibratedRed: 0.05, green: 0.09, blue: 0.22, alpha: 0.96).cgColor)
        ctx.fillEllipse(in: CGRect(x: ic.x - pr, y: ic.y - pr * 0.95 + irisR * 0.06, width: pr * 2, height: pr * 1.9))

        ctx.setFillColor(NSColor(calibratedRed: 0.74, green: 0.99, blue: 1.0, alpha: 0.68).cgColor)
        ctx.fillEllipse(in: CGRect(x: ic.x - irisR * 0.46, y: ic.y - irisR * 0.82, width: irisR * 0.92, height: irisR * 0.36))

        ctx.setFillColor(NSColor.white.cgColor)
        let hl1 = irisR * 0.38
        ctx.fillEllipse(in: CGRect(x: ic.x - irisR * 0.56, y: ic.y + irisR * 0.20, width: hl1, height: hl1 * 0.92))
        let hl2 = irisR * 0.18
        ctx.fillEllipse(in: CGRect(x: ic.x + irisR * 0.28, y: ic.y - irisR * 0.38, width: hl2, height: hl2))
        ctx.restoreGState()

        ctx.setStrokeColor(lashColor)
        ctx.setLineWidth(2.45)
        ctx.setLineCap(.round)
        ctx.beginPath()
        ctx.move(to: CGPoint(x: center.x - rx * 1.02, y: center.y + ry * 0.08))
        ctx.addQuadCurve(to: CGPoint(x: center.x + rx * 1.02, y: center.y + ry * 0.08), control: CGPoint(x: center.x, y: center.y + ry * 1.32))
        ctx.strokePath()

        ctx.setLineWidth(1.1)
        ctx.setStrokeColor(lineArt.copy(alpha: 0.65) ?? lineArt)
        ctx.addEllipse(in: eyeRect)
        ctx.strokePath()

        ctx.restoreGState()
    }
}
