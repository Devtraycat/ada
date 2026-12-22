import AppKit
import Foundation
import SceneKit

/// Ada v0.6.0 Native Transparent SceneKit 3D-Rendered-as-2D Cel-Shaded Spirit Fox-Kitten View.
///
/// Architecture:
/// - Renders on a transparent borderless `NSWindow` with an **orthographic camera** so 1.0m in 3D maps
///   with zero perspective parallax onto `285.0 px` on macOS UI ledges & vertical parkour walls!
/// - Custom soft 2D cel/anime lighting shader (`SCNShaderModifierEntryPoint.lightingModel`) with icy
///   Fresnel rim-glow so the 3D body reads as a crisp hand-painted 2.5D anime creature (never shiny plastic!).
/// - **Automatic Custom `.usdz` Model Loader:** If `assets/ada_fox_kitten.usdz` (built from `ADA_3D_MODEL_SPEC.md`)
///   exists, loads it automatically and binds bones (`pelvis`, `spine_1..4`, `chest`, `head`, `tail_01..14`, legs)
///   + all 24 `SCNMorpher` blendshapes!
/// - **Built-in Sculpted 3D Spirit Fox-Kitten Rig:** Immediately playable out of the box with 6-segment soft spine,
///   chibi head, layered anime sapphire-cyan eyes (live slit<->round pupil `M13`, blink/happy/3rd-lid), independent
///   3D ears (`M15/M16`), whiskers, blep tongue (`M21`), yawn jaw, 4 digitigrade Z-legs + retractable ice claws,
///   and a lush 14-segment 3D Verlet plumed fox tail!
final class AdaScene3DView: SCNView {
    private let sceneObj = SCNScene()
    private let camNode = SCNNode()
    private let rigRoot = SCNNode()
    private let shadowNode = SCNNode()

    // Built-in sculpted 3D Spirit Fox-Kitten nodes
    private var spineNodes: [SCNNode] = []
    private var chestRuffNode = SCNNode()
    private var loafNode = SCNNode()
    private var headPivot = SCNNode()
    private var earLPivot = SCNNode()
    private var earRPivot = SCNNode()
    private var pupilLNode = SCNNode()
    private var pupilRNode = SCNNode()
    private var lidUpperL = SCNNode()
    private var lidUpperR = SCNNode()
    private var lidThirdL = SCNNode()
    private var lidThirdR = SCNNode()
    private var happyArcL = SCNNode()
    private var happyArcR = SCNNode()
    private var yawnMouthNode = SCNNode()
    private var blepTongueNode = SCNNode()
    private var whiskerLNode = SCNNode()
    private var whiskerRNode = SCNNode()
    private var tailNodes: [SCNNode] = []
    private var legSegNodes: [String: [SCNNode]] = [:]  // 3 tapered segments + paw + claw per leg

    // External commissioned USDZ support (exact bone names from ADA_3D_MODEL_SPEC.md!)
    private var externalModelRoot: SCNNode?
    private var externalBones: [String: SCNNode] = [:]
    private var externalMorphers: [SCNMorpher] = []
    private(set) var isUsingExternalUSDZ: Bool = false

    private var ppm: CGFloat = 285.0
    private var screenW_m: CGFloat = 5.3
    private var screenH_m: CGFloat = 3.4

    override var isOpaque: Bool { false }
    override func hitTest(_ point: NSPoint) -> NSView? { nil }  // Let parent overlay handle click-through cleanly!

    // Stylized 2D Cel/Toon Lighting Shader (soft 2-band anime ramp + luminous icy rim glow!)
    private static let celLightingShader = """
    float ndotl = dot(_surface.normal, _light.direction);
    float band = smoothstep(-0.18, 0.24, ndotl);
    float3 ramp = mix(float3(0.76, 0.87, 0.96), float3(1.0, 1.0, 1.0), band);
    float ndotv = clamp(dot(_surface.normal, _surface.view), 0.0, 1.0);
    float rim = pow(1.0 - ndotv, 2.8) * 0.34;
    _lightingContribution.diffuse += (_light.intensity.rgb * ramp) + float3(0.55, 0.94, 1.0) * rim;
    """

    init(frame: NSRect, modelURL: URL? = nil) {
        super.init(frame: frame, options: [SCNView.Option.preferredRenderingAPI.rawValue: SCNRenderingAPI.metal.rawValue])
        wantsLayer = true
        layer?.backgroundColor = NSColor.clear.cgColor
        backgroundColor = .clear
        antialiasingMode = .multisampling4X
        isPlaying = false
        rendersContinuously = false
        autoenablesDefaultLighting = false

        setupScene(frameSize: frame.size, modelURL: modelURL)
        self.scene = sceneObj
        self.pointOfView = camNode
    }

    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    private func setupScene(frameSize: CGSize, modelURL: URL?) {
        screenW_m = max(2.0, frameSize.width / ppm)
        screenH_m = max(1.5, frameSize.height / ppm)

        // Orthographic camera mapped 1:1 with macOS screen coordinates!
        let cam = SCNCamera()
        cam.usesOrthographicProjection = true
        cam.orthographicScale = Double(screenH_m * 0.5)
        cam.zNear = 0.05
        cam.zFar = 12.0
        camNode.camera = cam
        camNode.position = SCNVector3(screenW_m * 0.5, screenH_m * 0.5, 4.0)
        sceneObj.rootNode.addChildNode(camNode)

        // Soft studio anime lighting (key upper-left + cool sky ambient)
        let keyLight = SCNNode()
        keyLight.light = SCNLight()
        keyLight.light?.type = .directional
        keyLight.light?.intensity = 880
        keyLight.light?.color = NSColor(calibratedRed: 0.98, green: 0.99, blue: 1.0, alpha: 1.0)
        keyLight.eulerAngles = SCNVector3(-0.55, 0.38, 0.0)
        sceneObj.rootNode.addChildNode(keyLight)

        let ambLight = SCNNode()
        ambLight.light = SCNLight()
        ambLight.light?.type = .ambient
        ambLight.light?.intensity = 340
        ambLight.light?.color = NSColor(calibratedRed: 0.84, green: 0.93, blue: 1.0, alpha: 1.0)
        sceneObj.rootNode.addChildNode(ambLight)

        // Soft ground contact shadow disc directly on UI surface
        let shGeo = SCNPlane(width: 0.24, height: 0.06)
        shGeo.cornerRadius = 0.03
        let shMat = SCNMaterial()
        shMat.diffuse.contents = NSColor(calibratedRed: 0.08, green: 0.16, blue: 0.28, alpha: 0.28)
        shMat.lightingModel = .constant
        shMat.writesToDepthBuffer = false
        shGeo.materials = [shMat]
        shadowNode.geometry = shGeo
        sceneObj.rootNode.addChildNode(shadowNode)

        sceneObj.rootNode.addChildNode(rigRoot)

        // Attempt automatic custom USDZ model load first!
        if let url = modelURL, FileManager.default.fileExists(atPath: url.path), loadExternalUSDZ(url: url) {
            isUsingExternalUSDZ = true
        } else {
            buildSculptedSpiritFoxRig()
            isUsingExternalUSDZ = false
        }
    }

    // MARK: - Stylized Material Factory
    private func makeCelMaterial(
        color: NSColor,
        emission: NSColor? = nil,
        roughness: CGFloat = 0.88,
        useCel: Bool = true
    ) -> SCNMaterial {
        let m = SCNMaterial()
        m.diffuse.contents = color
        m.roughness.contents = roughness
        m.specular.contents = NSColor(white: 0.06, alpha: 1.0)
        if let em = emission {
            m.emission.contents = em
        }
        if useCel {
            m.shaderModifiers = [.lightingModel: Self.celLightingShader]
        }
        return m
    }

    // MARK: - Automatic External USDZ Model Binder (`assets/ada_fox_kitten.usdz`)
    private func loadExternalUSDZ(url: URL) -> Bool {
        guard let extScene = try? SCNScene(url: url, options: [.checkConsistency: true]) else {
            return false
        }
        let container = SCNNode()
        for child in extScene.rootNode.childNodes {
            container.addChildNode(child)
        }
        // Auto-normalize external USDZ scale & ground feet to Y=0 (handles Meshy/Blender cm or meter exports!)
        let (bMin, bMax) = container.boundingBox
        let rawH = max(0.01, CGFloat(bMax.y - bMin.y))
        let targetH: CGFloat = 0.34
        let normScale = targetH / rawH
        let normWrapper = SCNNode()
        container.scale = SCNVector3(normScale, normScale, normScale)
        let cx = CGFloat(bMin.x + bMax.x) * 0.5 * normScale
        let cz = CGFloat(bMin.z + bMax.z) * 0.5 * normScale
        let minY = CGFloat(bMin.y) * normScale
        container.position = SCNVector3(-cx, -minY, -cz)
        normWrapper.addChildNode(container)

        // Apply stylized 2D cel shader & collect bones + morphers recursively
        container.enumerateHierarchy { node, _ in
            if let name = node.name, !name.isEmpty {
                self.externalBones[name.lowercased()] = node
            }
            if let morph = node.morpher {
                self.externalMorphers.append(morph)
            }
            if let geo = node.geometry {
                for mat in geo.materials {
                    mat.shaderModifiers = [.lightingModel: Self.celLightingShader]
                }
            }
        }
        rigRoot.addChildNode(normWrapper)
        externalModelRoot = normWrapper
        return true
    }

    // MARK: - Built-In Sculpted 3D Spirit Fox-Kitten Rig (Volumetric Anime 2.5D!)
    private func buildSculptedSpiritFoxRig() {
        let furWhite = makeCelMaterial(color: NSColor(calibratedRed: 0.99, green: 1.0, blue: 1.0, alpha: 1.0))
        let furIce = makeCelMaterial(color: NSColor(calibratedRed: 0.89, green: 0.96, blue: 1.0, alpha: 1.0))
        let furCyan = makeCelMaterial(
            color: NSColor(calibratedRed: 0.64, green: 0.92, blue: 0.99, alpha: 1.0),
            emission: NSColor(calibratedRed: 0.14, green: 0.34, blue: 0.42, alpha: 1.0)
        )
        let innerPink = makeCelMaterial(color: NSColor(calibratedRed: 0.96, green: 0.80, blue: 0.87, alpha: 1.0))
        let swirlGlow = makeCelMaterial(
            color: NSColor(calibratedRed: 0.88, green: 0.99, blue: 1.0, alpha: 1.0),
            emission: NSColor(calibratedRed: 0.45, green: 0.85, blue: 0.96, alpha: 1.0),
            useCel: false
        )
        let darkNose = makeCelMaterial(color: NSColor(calibratedRed: 0.22, green: 0.31, blue: 0.42, alpha: 1.0))
        let eyeIris = makeCelMaterial(
            color: NSColor(calibratedRed: 0.16, green: 0.64, blue: 0.90, alpha: 1.0),
            emission: NSColor(calibratedRed: 0.08, green: 0.32, blue: 0.48, alpha: 1.0),
            useCel: false
        )
        let eyePupil = makeCelMaterial(color: NSColor(calibratedRed: 0.06, green: 0.11, blue: 0.22, alpha: 1.0), useCel: false)
        let whiteGloss = makeCelMaterial(color: .white, emission: NSColor(white: 0.85, alpha: 1.0), useCel: false)
        let thirdLidMat = makeCelMaterial(color: NSColor(calibratedRed: 0.92, green: 0.86, blue: 0.92, alpha: 0.85), useCel: false)
        let mouthPink = makeCelMaterial(color: NSColor(calibratedRed: 0.95, green: 0.56, blue: 0.66, alpha: 1.0), useCel: false)
        let clawIce = makeCelMaterial(
            color: NSColor(calibratedRed: 0.72, green: 0.96, blue: 1.0, alpha: 0.92),
            emission: NSColor(calibratedRed: 0.22, green: 0.55, blue: 0.70, alpha: 1.0),
            useCel: false
        )

        // 1. 6-Segment Sculpted Soft Torso Spine (pelvis -> spine_1..4 -> chest!)
        let spineRadii: [CGFloat] = [0.052, 0.048, 0.046, 0.049, 0.053, 0.055]
        for r in spineRadii {
            let sph = SCNSphere(radius: r)
            sph.segmentCount = 24
            sph.materials = [furWhite]
            let n = SCNNode(geometry: sph)
            n.scale = SCNVector3(1.12, 0.96, 0.95)
            rigRoot.addChildNode(n)
            spineNodes.append(n)
        }

        // Fluffy layered chest ruff!
        let ruffGeo = SCNSphere(radius: 0.050)
        ruffGeo.materials = [furWhite]
        chestRuffNode = SCNNode(geometry: ruffGeo)
        chestRuffNode.scale = SCNVector3(0.95, 1.05, 1.05)
        for i in -1...1 {
            let tuft = SCNCone(topRadius: 0.0, bottomRadius: 0.018, height: 0.046)
            tuft.materials = [furWhite]
            let tn = SCNNode(geometry: tuft)
            tn.position = SCNVector3(0.022, -0.028, CGFloat(i) * 0.024)
            tn.eulerAngles = SCNVector3(0, 0, CGFloat.pi - 0.25)
            chestRuffNode.addChildNode(tn)
        }
        rigRoot.addChildNode(chestRuffNode)

        // Cozy Loaf Sculpted Pill (blends in cleanly for D12/D13/D20/D27!)
        let loafGeo = SCNSphere(radius: 0.095)
        loafGeo.segmentCount = 28
        loafGeo.materials = [furWhite]
        loafNode = SCNNode(geometry: loafGeo)
        loafNode.scale = SCNVector3(1.15, 0.72, 0.92)
        loafNode.isHidden = true
        rigRoot.addChildNode(loafNode)

        // 2. Sculpted Chibi Spirit Fox-Kitten Head (Local +X forward, +Y up, +Z left!)
        let cranium = SCNSphere(radius: 0.078)
        cranium.segmentCount = 32
        cranium.materials = [furWhite]
        let craniumNode = SCNNode(geometry: cranium)
        craniumNode.scale = SCNVector3(1.04, 0.92, 1.12)
        headPivot.addChildNode(craniumNode)

        // Cute sculpted fox cheek fluff tufts (L & R!)
        for side: CGFloat in [-1.0, 1.0] {
            let cheek = SCNCone(topRadius: 0.002, bottomRadius: 0.024, height: 0.045)
            cheek.materials = [furWhite]
            let cn = SCNNode(geometry: cheek)
            cn.position = SCNVector3(0.014, -0.022, side * 0.076)
            cn.eulerAngles = SCNVector3(side * 1.25, 0.0, -0.25)
            headPivot.addChildNode(cn)
        }

        // Forehead luminous spirit swirl badge!
        let swirlGeo = SCNTorus(ringRadius: 0.014, pipeRadius: 0.0032)
        swirlGeo.materials = [swirlGlow]
        let swirlN = SCNNode(geometry: swirlGeo)
        swirlN.position = SCNVector3(0.074, 0.032, 0.0)
        swirlN.eulerAngles = SCNVector3(0, 0, CGFloat.pi * 0.5)
        headPivot.addChildNode(swirlN)

        // Dainty nose + cute `:3` muzzle cushion
        let muzzle = SCNSphere(radius: 0.028)
        muzzle.materials = [furWhite]
        let muzzleN = SCNNode(geometry: muzzle)
        muzzleN.position = SCNVector3(0.064, -0.022, 0.0)
        muzzleN.scale = SCNVector3(0.85, 0.72, 1.15)
        headPivot.addChildNode(muzzleN)

        let nose = SCNSphere(radius: 0.009)
        nose.materials = [darkNose]
        let noseN = SCNNode(geometry: nose)
        noseN.position = SCNVector3(0.088, -0.012, 0.0)
        noseN.scale = SCNVector3(0.75, 0.72, 1.10)
        headPivot.addChildNode(noseN)

        // Dynamic pink Yawn Mouth & Blep Tongue (M21!)
        let yawnGeo = SCNSphere(radius: 0.020)
        yawnGeo.materials = [mouthPink]
        yawnMouthNode = SCNNode(geometry: yawnGeo)
        yawnMouthNode.position = SCNVector3(0.076, -0.036, 0.0)
        yawnMouthNode.scale = SCNVector3(0.7, 0.01, 0.85)
        headPivot.addChildNode(yawnMouthNode)

        let blepGeo = SCNCapsule(capRadius: 0.006, height: 0.022)
        blepGeo.materials = [mouthPink]
        blepTongueNode = SCNNode(geometry: blepGeo)
        blepTongueNode.position = SCNVector3(0.086, -0.030, 0.0)
        blepTongueNode.eulerAngles = SCNVector3(0, 0, 1.25)
        blepTongueNode.isHidden = true
        headPivot.addChildNode(blepTongueNode)

        // Layered 3D Anime Sapphire-Cyan Eyes (L = +Z, R = -Z) with dynamic slit<->round pupil (M13) & lids!
        for isLeft in [true, false] {
            let s: CGFloat = isLeft ? 1.0 : -1.0
            let eyeRoot = SCNNode()
            eyeRoot.position = SCNVector3(0.064, 0.002, s * 0.036)
            eyeRoot.eulerAngles = SCNVector3(0, -s * 0.34, 0)

            let irisGeo = SCNSphere(radius: 0.022)
            irisGeo.materials = [eyeIris]
            let irisN = SCNNode(geometry: irisGeo)
            irisN.scale = SCNVector3(0.45, 1.02, 0.96)
            eyeRoot.addChildNode(irisN)

            let pupGeo = SCNSphere(radius: 0.014)
            pupGeo.materials = [eyePupil]
            let pupN = SCNNode(geometry: pupGeo)
            pupN.position = SCNVector3(0.005, 0.0, 0.0)
            pupN.scale = SCNVector3(0.45, 1.02, 0.65)
            eyeRoot.addChildNode(pupN)

            // Twin crisp white anime catchlights!
            let spec1 = SCNNode(geometry: SCNSphere(radius: 0.0052))
            spec1.geometry?.materials = [whiteGloss]
            spec1.position = SCNVector3(0.010, 0.008, -s * 0.006)
            eyeRoot.addChildNode(spec1)

            let spec2 = SCNNode(geometry: SCNSphere(radius: 0.0028))
            spec2.geometry?.materials = [whiteGloss]
            spec2.position = SCNVector3(0.010, -0.007, s * 0.005)
            eyeRoot.addChildNode(spec2)

            // Upper eyelid (blinks M10/M11 & sleepy M12)
            let lidGeo = SCNSphere(radius: 0.024)
            lidGeo.materials = [furWhite]
            let lidN = SCNNode(geometry: lidGeo)
            lidN.position = SCNVector3(0.001, 0.016, 0.0)
            lidN.scale = SCNVector3(0.52, 0.05, 1.04)
            eyeRoot.addChildNode(lidN)

            // 3rd eyelid nictitating membrane (M14!)
            let lid3Geo = SCNSphere(radius: 0.023)
            lid3Geo.materials = [thirdLidMat]
            let lid3N = SCNNode(geometry: lid3Geo)
            lid3N.position = SCNVector3(0.002, -0.004, -s * 0.018)
            lid3N.scale = SCNVector3(0.48, 0.85, 0.01)
            eyeRoot.addChildNode(lid3N)

            // Happy `^ ^` crescent arc
            let arcGeo = SCNTorus(ringRadius: 0.014, pipeRadius: 0.0032)
            arcGeo.materials = [darkNose]
            let arcN = SCNNode(geometry: arcGeo)
            arcN.position = SCNVector3(0.011, 0.002, 0.0)
            arcN.eulerAngles = SCNVector3(0, 0, CGFloat.pi * 0.5)
            arcN.isHidden = true
            eyeRoot.addChildNode(arcN)

            headPivot.addChildNode(eyeRoot)
            if isLeft {
                pupilLNode = pupN; lidUpperL = lidN; lidThirdL = lid3N; happyArcL = arcN
            } else {
                pupilRNode = pupN; lidUpperR = lidN; lidThirdR = lid3N; happyArcR = arcN
            }
        }

        // Delicate 3D Whiskers (M17!)
        for isLeft in [true, false] {
            let s: CGFloat = isLeft ? 1.0 : -1.0
            let wPivot = SCNNode()
            wPivot.position = SCNVector3(0.062, -0.020, s * 0.042)
            for idx in -1...1 {
                let wGeo = SCNCylinder(radius: 0.0012, height: 0.058)
                wGeo.materials = [darkNose]
                let wn = SCNNode(geometry: wGeo)
                wn.position = SCNVector3(0.0, CGFloat(idx) * 0.006, s * 0.028)
                wn.eulerAngles = SCNVector3(s * (CGFloat.pi * 0.5 + CGFloat(idx) * 0.14), 0.0, 0.12)
                wPivot.addChildNode(wn)
            }
            headPivot.addChildNode(wPivot)
            if isLeft { whiskerLNode = wPivot } else { whiskerRNode = wPivot }
        }

        // Big Expressive Independent 3D Fox-Kitten Ears (L & R, glowing icy-cyan tips + pink hollow!)
        for isLeft in [true, false] {
            let s: CGFloat = isLeft ? 1.0 : -1.0
            let ep = SCNNode()
            ep.position = SCNVector3(-0.006, 0.056, s * 0.044)

            let outerEar = SCNCone(topRadius: 0.004, bottomRadius: 0.034, height: 0.112)
            outerEar.materials = [furWhite]
            let oeNode = SCNNode(geometry: outerEar)
            oeNode.position = SCNVector3(0.0, 0.052, 0.0)
            oeNode.scale = SCNVector3(0.68, 1.0, 1.0)
            ep.addChildNode(oeNode)

            let tipCone = SCNCone(topRadius: 0.002, bottomRadius: 0.016, height: 0.042)
            tipCone.materials = [furCyan]
            let tipNode = SCNNode(geometry: tipCone)
            tipNode.position = SCNVector3(0.0, 0.092, 0.0)
            tipNode.scale = SCNVector3(0.68, 1.0, 1.0)
            ep.addChildNode(tipNode)

            let innerCone = SCNCone(topRadius: 0.002, bottomRadius: 0.022, height: 0.072)
            innerCone.materials = [innerPink]
            let inNode = SCNNode(geometry: innerCone)
            inNode.position = SCNVector3(0.011, 0.044, 0.0)
            inNode.scale = SCNVector3(0.45, 1.0, 0.85)
            ep.addChildNode(inNode)

            headPivot.addChildNode(ep)
            if isLeft { earLPivot = ep } else { earRPivot = ep }
        }
        rigRoot.addChildNode(headPivot)

        // 3. 4 Articulated 3D Digitigrade Z-Legs (upper, lower, hock/wrist, icy-cyan paw + retractable claws!)
        for lname in ["fl", "fr", "bl", "br"] {
            let isHind = lname.hasPrefix("b")
            var parts: [SCNNode] = []
            let radii: [CGFloat] = isHind ? [0.022, 0.014, 0.011] : [0.018, 0.013, 0.011]
            for (idx, r) in radii.enumerated() {
                let cap = SCNCapsule(capRadius: r, height: 0.06)
                cap.materials = [idx == 2 ? furIce : furWhite]
                let n = SCNNode(geometry: cap)
                rigRoot.addChildNode(n)
                parts.append(n)
            }
            // Dainty icy-cyan paw pad
            let pawGeo = SCNSphere(radius: 0.017)
            pawGeo.materials = [furCyan]
            let pawN = SCNNode(geometry: pawGeo)
            pawN.scale = SCNVector3(1.22, 0.72, 0.92)
            rigRoot.addChildNode(pawN)
            parts.append(pawN)

            // Retractable ice claw cluster
            let clawGeo = SCNCone(topRadius: 0.0, bottomRadius: 0.005, height: 0.020)
            clawGeo.materials = [clawIce]
            let clawN = SCNNode(geometry: clawGeo)
            clawN.isHidden = true
            rigRoot.addChildNode(clawN)
            parts.append(clawN)

            legSegNodes[lname] = parts
        }

        // 4. Lush 14-Segment Tapered 3D Verlet Plumed Fox Tail (`tail_01..14`!)
        for i in 0..<14 {
            let frac = CGFloat(i + 1) / 14.0
            // Signature thick fox plume envelope (slim base -> very lush fluffy mid -> tapered glowing cyan tip!)
            let r = 0.016 + 0.036 * sin(pow(frac, 0.72) * CGFloat.pi)
            let sph = SCNSphere(radius: r)
            sph.segmentCount = 18
            sph.materials = [frac > 0.76 ? furCyan : (frac > 0.50 ? furIce : furWhite)]
            let n = SCNNode(geometry: sph)
            rigRoot.addChildNode(n)
            tailNodes.append(n)
        }
    }

    // MARK: - Helper to orient a 3D capsule cleanly between two 3D points
    private func placeCapsule(_ node: SCNNode, from a: SCNVector3, to b: SCNVector3) {
        let dx = b.x - a.x, dy = b.y - a.y, dz = b.z - a.z
        let len = max(0.008, sqrt(dx * dx + dy * dy + dz * dz))
        node.position = SCNVector3((a.x + b.x) * 0.5, (a.y + b.y) * 0.5, (a.z + b.z) * 0.5)
        if let cap = node.geometry as? SCNCapsule {
            cap.height = CGFloat(len) + cap.capRadius * 1.4
        }
        node.look(at: b, up: SCNVector3(0, 1, 0), localFront: SCNVector3(0, 1, 0))
    }

    // Convert Python world `[x, y_depth, z_up]` -> SceneKit `[x, y_up, z_depth]`
    private func toSCN(_ pt: [Double]) -> SCNVector3 {
        guard pt.count >= 3 else { return SCNVector3Zero }
        return SCNVector3(CGFloat(pt[0]), CGFloat(pt[2]), CGFloat(pt[1]))
    }

    // MARK: - 60 FPS Live Pose Application
    func applyPose(_ pose: AdaPose, viewSize: CGSize) {
        ppm = CGFloat(pose.ppm)
        screenW_m = max(2.0, viewSize.width / ppm)
        screenH_m = max(1.5, viewSize.height / ppm)
        camNode.camera?.orthographicScale = Double(screenH_m * 0.5)
        camNode.position = SCNVector3(screenW_m * 0.5, screenH_m * 0.5, 4.0)

        guard let rig = pose.rig3d else { return }

        // 1. Update contact shadow directly on UI surface below Ada!
        let rootX = CGFloat(rig.root.first ?? 2.5)
        let surfY = CGFloat(pose.surface_z ?? 0.0)
        let hAbove = CGFloat(pose.h_above ?? 0.0)
        let fade = pose.grabbed ? 0.0 : exp(-3.2 * hAbove)
        shadowNode.isHidden = fade < 0.04
        shadowNode.position = SCNVector3(rootX, surfY + 0.002, -0.18)
        let sScale = 0.65 + 0.35 * fade
        shadowNode.scale = SCNVector3(sScale, sScale, 1.0)
        shadowNode.opacity = fade

        // 2. If user supplied a custom USDZ model, drive its bones & 24 blendshapes directly!
        if isUsingExternalUSDZ, let extRoot = externalModelRoot {
            applyToExternalUSDZ(extRoot: extRoot, rig: rig, pose: pose)
            needsDisplay = true
            return
        }

        // 3. Drive Built-In Sculpted 3D Spirit Fox-Kitten Rig!
        let bs = rig.blendshapes
        let puffBody = CGFloat(bs["fur_puff_body"] ?? 0.0)
        let puffTail = CGFloat(bs["fur_puff_tail"] ?? 0.0)
        let breathExp = CGFloat(bs["breath_expand"] ?? 0.0)
        let isLoaf = rig.loaf > 0.65 && !pose.grabbed

        // 3a. 6-Segment Soft Spine + Chest Ruff
        let spCount = min(spineNodes.count, rig.spine.count)
        for i in 0..<spCount {
            let p = toSCN(rig.spine[i])
            spineNodes[i].position = p
            let puffS = 1.0 + 0.22 * puffBody + 0.04 * breathExp
            spineNodes[i].scale = SCNVector3(1.12 * puffS, 0.96 * puffS, 0.95 * puffS)
            spineNodes[i].isHidden = isLoaf
        }
        if let chestPt = rig.spine.last {
            chestRuffNode.position = toSCN(chestPt)
            chestRuffNode.isHidden = isLoaf
        }

        // Loaf body pill for D12/D13/D20/D27
        loafNode.isHidden = !isLoaf
        if isLoaf, let p0 = rig.spine.first, let pLast = rig.spine.last {
            let a = toSCN(p0), b = toSCN(pLast)
            loafNode.position = SCNVector3((a.x + b.x) * 0.5, surfY + 0.068, (a.z + b.z) * 0.5)
        }

        // 3b. Head Orientation (3D yaw/pitch/roll + shake + purr bob!)
        if let headArr = rig.neck.last {
            var hp = toSCN(headArr)
            let micro = pose.micro_anim ?? "none"
            let mph = CGFloat(pose.micro_phase ?? 0.0)
            if micro == "purr" { hp.y += sin(mph * CGFloat.pi * 4.0) * 0.004 }
            if micro == "groom_chest" { hp.y -= sin(mph * CGFloat.pi * 2.0) * 0.010 }
            headPivot.position = hp

            let bodyYaw = CGFloat(rig.body_rot.count > 1 ? rig.body_rot[1] : 0.0)
            let bodyRoll = CGFloat(rig.body_rot.count > 2 ? rig.body_rot[2] : 0.0)
            let hPitch = CGFloat(rig.head_rot.count > 0 ? rig.head_rot[0] : 0.0)
            let hYaw = CGFloat(rig.head_rot.count > 1 ? rig.head_rot[1] : 0.0)
            let hRoll = CGFloat(rig.head_rot.count > 2 ? rig.head_rot[2] : 0.0)
            let shake = (micro == "shake") ? sin(mph * CGFloat.pi * 6.0) * 0.30 * (1.0 - mph) : 0.0

            // Map bodyYaw (0=+X right, pi/2=+Z front camera, pi=-X left) smoothly to SceneKit Y-rotation!
            headPivot.eulerAngles = SCNVector3(hRoll + bodyRoll * 0.25 + shake, -bodyYaw + hYaw * 0.65, -hPitch)
        }

        // 3c. Independent 3D Ears (M15/M16!)
        let elP = CGFloat(rig.ear_l.first ?? 0.0), elY = CGFloat(rig.ear_l.last ?? 0.0)
        let erP = CGFloat(rig.ear_r.first ?? 0.0), erY = CGFloat(rig.ear_r.last ?? 0.0)
        earLPivot.eulerAngles = SCNVector3(-0.24 - elP * 0.45, elY * 0.55, elP * 0.55)
        earRPivot.eulerAngles = SCNVector3(0.24 + erP * 0.45, erY * 0.55, erP * 0.55)

        // 3d. Eyes (Dynamic slit<->round pupil M13, blink M10/M11, 3rd lid M14, happy `^ ^`, yawn, blep M21!)
        let pupD = CGFloat(bs["pupil_dilate"] ?? 0.5)
        let pupW = 0.22 + 0.72 * pupD  // 0.22 thin slit -> 0.94 huge excited round pupil!
        pupilLNode.scale = SCNVector3(0.45, 1.02, pupW)
        pupilRNode.scale = SCNVector3(0.45, 1.02, pupW)

        let blink = CGFloat(bs["eye_blink_l"] ?? 0.0)
        let happy = CGFloat(bs["eye_happy_l"] ?? 0.0) > 0.5
        let lid3 = CGFloat(bs["eye_third_lid"] ?? 0.0)

        happyArcL.isHidden = !happy
        happyArcR.isHidden = !happy
        let lidScaleY = happy ? 1.06 : max(0.05, blink * 1.08)
        lidUpperL.scale = SCNVector3(0.52, lidScaleY, 1.04)
        lidUpperR.scale = SCNVector3(0.52, lidScaleY, 1.04)
        lidUpperL.position = SCNVector3(0.001, 0.018 * (1.0 - min(1.0, lidScaleY)), 0.0)
        lidUpperR.position = SCNVector3(0.001, 0.018 * (1.0 - min(1.0, lidScaleY)), 0.0)

        lidThirdL.scale = SCNVector3(0.48, 0.85, max(0.01, lid3 * 0.95))
        lidThirdR.scale = SCNVector3(0.48, 0.85, max(0.01, lid3 * 0.95))

        // Yawn & Blep tongue & Whiskers
        let yawn = CGFloat(bs["mouth_yawn"] ?? 0.0)
        yawnMouthNode.isHidden = yawn < 0.05
        yawnMouthNode.scale = SCNVector3(0.75, max(0.02, yawn * 1.15), 0.85)
        blepTongueNode.isHidden = (bs["mouth_blep"] ?? 0.0) < 0.3 && (bs["mouth_lick"] ?? 0.0) < 0.3

        let wFwd = CGFloat(bs["whiskers_forward"] ?? 0.15)
        let wBack = CGFloat(bs["whiskers_back"] ?? 0.0)
        let wSweep = (wFwd - wBack) * 0.38
        whiskerLNode.eulerAngles = SCNVector3(0, -wSweep, 0)
        whiskerRNode.eulerAngles = SCNVector3(0, wSweep, 0)

        // 3e. 4 Articulated 3D Digitigrade Z-Legs + Retractable Ice Claws!
        let clawsF = (bs["claws_out_front"] ?? 0.0) > 0.35
        let clawsB = (bs["claws_out_back"] ?? 0.0) > 0.35
        let micro = pose.micro_anim ?? "none"
        let mph = CGFloat(pose.micro_phase ?? 0.0)
        let fSign: CGFloat = pose.facing >= 0 ? 1.0 : -1.0

        for (lname, pts) in rig.legs {
            guard let parts = legSegNodes[lname], parts.count == 5, pts.count == 4 else { continue }
            var p0 = toSCN(pts[0]), p1 = toSCN(pts[1]), p2 = toSCN(pts[2]), p3 = toSCN(pts[3])

            // Expressive front-paw micro overrides (groom_paw, groom_ear, bat_cursor!)
            if lname == "fl" && !pose.grabbed {
                if micro == "groom" {
                    let cyc = sin(mph * CGFloat.pi * 2.0)
                    p3 = SCNVector3(headPivot.position.x + fSign * 0.04 + cyc * 0.012, headPivot.position.y - 0.024 + abs(cyc) * 0.018, 0.06)
                    p1 = SCNVector3((p0.x + p3.x) * 0.5, (p0.y + p3.y) * 0.5 - 0.015, 0.05)
                    p2 = SCNVector3((p1.x + p3.x) * 0.5, (p1.y + p3.y) * 0.5, 0.055)
                } else if micro == "groom_ear" {
                    let ang = mph * CGFloat.pi * 2.0
                    p3 = SCNVector3(headPivot.position.x + cos(ang) * 0.018, headPivot.position.y + 0.025 + sin(ang) * 0.022, 0.065)
                    p1 = SCNVector3((p0.x + p3.x) * 0.5, (p0.y + p3.y) * 0.5, 0.055)
                    p2 = SCNVector3((p1.x + p3.x) * 0.5, (p1.y + p3.y) * 0.5, 0.060)
                } else if micro == "bat" {
                    let sw = sin(mph * CGFloat.pi)
                    p3 = SCNVector3(p3.x + fSign * 0.09 * sw, headPivot.position.y - 0.008 * sw, 0.06)
                    p1 = SCNVector3((p0.x + p3.x) * 0.5, (p0.y + p3.y) * 0.5, 0.05)
                    p2 = SCNVector3((p1.x + p3.x) * 0.5, (p1.y + p3.y) * 0.5, 0.055)
                }
            }

            let hideLeg = isLoaf && !(lname == "fl" && (micro == "groom" || micro == "groom_ear" || micro == "bat"))
            for part in parts { part.isHidden = hideLeg }
            if !hideLeg {
                placeCapsule(parts[0], from: p0, to: p1)
                placeCapsule(parts[1], from: p1, to: p2)
                placeCapsule(parts[2], from: p2, to: p3)
                parts[3].position = SCNVector3(p3.x + fSign * 0.008, p3.y + 0.010, p3.z)
                let showClaw = lname.hasPrefix("f") ? clawsF : clawsB
                parts[4].isHidden = !showClaw
                parts[4].position = SCNVector3(p3.x + fSign * 0.024, p3.y + 0.008, p3.z)
                parts[4].eulerAngles = SCNVector3(0, 0, -fSign * CGFloat.pi * 0.5)
            }
        }

        // 3f. Lush 14-Segment 3D Verlet Fox Tail!
        let tCount = min(tailNodes.count, rig.tail.count)
        let tailScale = 1.0 + 0.35 * puffTail
        for i in 0..<tCount {
            tailNodes[i].position = toSCN(rig.tail[i])
            tailNodes[i].scale = SCNVector3(tailScale, tailScale, tailScale)
        }

        needsDisplay = true
    }

    private func findBone(_ candidates: [String]) -> SCNNode? {
        for c in candidates {
            if let exact = externalBones[c] { return exact }
        }
        for c in candidates {
            if let match = externalBones.first(where: { $0.key.contains(c) })?.value { return match }
        }
        return nil
    }

    private func applyToExternalUSDZ(extRoot: SCNNode, rig: AdaRig3D, pose: AdaPose) {
        let rootX = CGFloat(rig.root.first ?? 2.5)
        let rootY = CGFloat(rig.root.count > 2 ? rig.root[2] : 0.14) - 0.142
        let bPitch = CGFloat(rig.body_rot.count > 0 ? rig.body_rot[0] : 0.0)
        let bYaw = CGFloat(rig.body_rot.count > 1 ? rig.body_rot[1] : 0.0)
        let bRoll = CGFloat(rig.body_rot.count > 2 ? rig.body_rot[2] : 0.0)
        extRoot.position = SCNVector3(rootX, rootY, 0.0)
        extRoot.eulerAngles = SCNVector3(bRoll, -bYaw, -bPitch)

        if let headBone = findBone(["head", "neck_2"]), rig.head_rot.count == 3 {
            headBone.eulerAngles = SCNVector3(CGFloat(rig.head_rot[2]), CGFloat(rig.head_rot[1]), CGFloat(-rig.head_rot[0]))
        }
        if let earL = findBone(["ear_l_base", "ear_l", "leftear"]), rig.ear_l.count == 2 {
            earL.eulerAngles = SCNVector3(CGFloat(-rig.ear_l[0]), CGFloat(rig.ear_l[1]), 0)
        }
        if let earR = findBone(["ear_r_base", "ear_r", "rightear"]), rig.ear_r.count == 2 {
            earR.eulerAngles = SCNVector3(CGFloat(rig.ear_r[0]), CGFloat(rig.ear_r[1]), 0)
        }
        // Apply all 24 standard blendshapes onto every SCNMorpher in the USDZ!
        for morph in externalMorphers {
            for (idx, target) in morph.targets.enumerated() {
                if let tname = target.name?.lowercased(), let w = rig.blendshapes[tname] {
                    morph.setWeight(CGFloat(w), forTargetAt: idx)
                }
            }
        }
    }
}
