import AppKit
import Foundation
import SceneKit
import simd

/// Manifest for our 39-bone auto-rigged & smooth-skinned Tripo3D Spirit Fox-Kitten bundle.
private struct TripoRigManifest: Decodable {
    struct BoneDef: Decodable {
        let index: Int
        let name: String
        let rest_pos: [Double]
    }
    struct PartDef: Decodable {
        let id: Int
        let role: String
        let vertex_count: Int
        let index_count: Int
        let tex: String
        let stem: String
        let center: [Double]
    }
    let version: String
    let height_m: Double
    let bones: [BoneDef]
    let parts: [PartDef]
}

/// Ada v0.6.1 Native Transparent SceneKit 3D-Rendered-as-2D Cel-Shaded Engine.
///
/// Priority asset loading:
/// 1. `assets/ada_tripo_rigged/rig_manifest.json` -> Loads the user's actual 24-part segmented Tripo3D
///    Spirit Fox-Kitten with crisp hand-painted textures + **39-bone Metal GPU `SCNSkinner`**
///    (6 spine, head, 2 independent ears, 4x4 digitigrade legs, 14-link Verlet fox tail) + 2D cel shader!
/// 2. `assets/ada_fox_kitten.usdz` -> Auto-loads any external commissioned `.usdz` with 24 blendshapes.
/// 3. Built-in sculpted 3D Spirit Fox-Kitten fallback.
final class AdaScene3DView: SCNView {
    private let sceneObj = SCNScene()
    private let camNode = SCNNode()
    private let rigRoot = SCNNode()
    private let shadowNode = SCNNode()

    // 39-Bone Hardware-Skinned Tripo3D Model State
    private var tripoRoot = SCNNode()
    private var tripoBoneNodes: [SCNNode] = []
    private var tripoBoneIndex: [String: Int] = [:]
    private var tripoRestPos: [SIMD3<Float>] = []
    private var tripoEyeNodes: [SCNNode] = []
    private var tripoPartNodesByRole: [String: [SCNNode]] = [:]
    private(set) var activeModelLabel: String = "3D Cel"

    // External USDZ state
    private var externalModelRoot: SCNNode?
    private var externalBones: [String: SCNNode] = [:]
    private var externalMorphers: [SCNMorpher] = []
    private(set) var isUsingExternalUSDZ: Bool = false
    private(set) var isUsingTripoSkinned: Bool = false

    // Built-in sculpted fallback nodes
    private var spineNodes: [SCNNode] = []
    private var headPivot = SCNNode()
    private var tailNodes: [SCNNode] = []

    private var ppm: CGFloat = 285.0
    private var screenW_m: CGFloat = 5.3
    private var screenH_m: CGFloat = 3.4

    override var isOpaque: Bool { false }
    override func hitTest(_ point: NSPoint) -> NSView? { nil }

    // Stylized 2D Cel/Anime Lighting Shader (preserves hand-painted Tripo textures with soft anime cel ramp + icy rim!)
    private static let celLightingShader = """
    float ndotl = dot(_surface.normal, _light.direction);
    float band = smoothstep(-0.25, 0.30, ndotl);
    float3 ramp = mix(float3(0.84, 0.90, 0.96), float3(1.04, 1.04, 1.04), band);
    float ndotv = clamp(dot(_surface.normal, _surface.view), 0.0, 1.0);
    float rim = pow(1.0 - ndotv, 3.0) * 0.24;
    _lightingContribution.diffuse += (_light.intensity.rgb * ramp) + float3(0.58, 0.95, 1.0) * rim;
    """

    init(frame: NSRect, tripoBundleURL: URL? = nil, usdzURL: URL? = nil) {
        super.init(frame: frame, options: [SCNView.Option.preferredRenderingAPI.rawValue: SCNRenderingAPI.metal.rawValue])
        wantsLayer = true
        layer?.backgroundColor = NSColor.clear.cgColor
        backgroundColor = .clear
        antialiasingMode = .multisampling4X
        isPlaying = false
        rendersContinuously = false
        autoenablesDefaultLighting = false

        setupScene(frameSize: frame.size, tripoBundleURL: tripoBundleURL, usdzURL: usdzURL)
        self.scene = sceneObj
        self.pointOfView = camNode
    }

    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    private func setupScene(frameSize: CGSize, tripoBundleURL: URL?, usdzURL: URL?) {
        screenW_m = max(2.0, frameSize.width / ppm)
        screenH_m = max(1.5, frameSize.height / ppm)

        // Orthographic camera: 1.0m in 3D maps 1-to-1 pixel-accurately onto macOS UI ledges!
        let cam = SCNCamera()
        cam.usesOrthographicProjection = true
        cam.orthographicScale = Double(screenH_m * 0.5)
        cam.zNear = 0.05
        cam.zFar = 12.0
        camNode.camera = cam
        camNode.position = SCNVector3(screenW_m * 0.5, screenH_m * 0.5, 4.0)
        sceneObj.rootNode.addChildNode(camNode)

        // Bright clean anime studio lighting (flat-lit clarity + soft top-front key!)
        let keyLight = SCNNode()
        keyLight.light = SCNLight()
        keyLight.light?.type = .directional
        keyLight.light?.intensity = 650
        keyLight.light?.color = NSColor(calibratedRed: 1.0, green: 1.0, blue: 1.0, alpha: 1.0)
        keyLight.eulerAngles = SCNVector3(-0.42, 0.30, 0.0)
        sceneObj.rootNode.addChildNode(keyLight)

        let ambLight = SCNNode()
        ambLight.light = SCNLight()
        ambLight.light?.type = .ambient
        ambLight.light?.intensity = 560
        ambLight.light?.color = NSColor(calibratedRed: 0.94, green: 0.97, blue: 1.0, alpha: 1.0)
        sceneObj.rootNode.addChildNode(ambLight)

        // Soft ground contact shadow directly on the macOS UI shelf
        let shGeo = SCNPlane(width: 0.26, height: 0.065)
        shGeo.cornerRadius = 0.032
        let shMat = SCNMaterial()
        shMat.diffuse.contents = NSColor(calibratedRed: 0.07, green: 0.14, blue: 0.26, alpha: 0.30)
        shMat.lightingModel = .constant
        shMat.writesToDepthBuffer = false
        shGeo.materials = [shMat]
        shadowNode.geometry = shGeo
        sceneObj.rootNode.addChildNode(shadowNode)

        sceneObj.rootNode.addChildNode(rigRoot)

        // Priority 1: Load user's 39-bone skinned Tripo3D Spirit Fox-Kitten bundle!
        if let dir = tripoBundleURL, loadSkinnedTripoBundle(dir: dir) {
            isUsingTripoSkinned = true
            activeModelLabel = "Tripo3D 39-Bone Rig"
            return
        }
        // Priority 2: External USDZ
        if let url = usdzURL, FileManager.default.fileExists(atPath: url.path), loadExternalUSDZ(url: url) {
            isUsingExternalUSDZ = true
            activeModelLabel = "3D USDZ"
            return
        }
        // Priority 3: Minimal sculpted fallback
        buildMinimalFallback()
        activeModelLabel = "3D Cel"
    }

    // MARK: - 39-Bone Metal GPU Skinned Tripo3D Loader (`assets/ada_tripo_rigged/`)
    private func loadSkinnedTripoBundle(dir: URL) -> Bool {
        let manifestURL = dir.appendingPathComponent("rig_manifest.json")
        guard
            let data = try? Data(contentsOf: manifestURL),
            let manifest = try? JSONDecoder().decode(TripoRigManifest.self, from: data),
            !manifest.bones.isEmpty,
            !manifest.parts.isEmpty
        else {
            return false
        }

        // Create 39 live bone SCNNodes + exact inverse bind matrices!
        var invBindValues: [NSValue] = []
        tripoBoneNodes.removeAll()
        tripoBoneIndex.removeAll()
        tripoRestPos.removeAll()

        for b in manifest.bones {
            let rx = Float(b.rest_pos[0]), ry = Float(b.rest_pos[1]), rz = Float(b.rest_pos[2])
            let bNode = SCNNode()
            bNode.name = b.name
            bNode.simdPosition = SIMD3<Float>(rx, ry, rz)
            tripoRoot.addChildNode(bNode)
            tripoBoneNodes.append(bNode)
            tripoBoneIndex[b.name] = b.index
            tripoRestPos.append(SIMD3<Float>(rx, ry, rz))

            let invMat = SCNMatrix4MakeTranslation(CGFloat(-rx), CGFloat(-ry), CGFloat(-rz))
            invBindValues.append(NSValue(scnMatrix4: invMat))
        }

        // Build hardware-skinned SCNGeometry + SCNSkinner for every one of the 24 Tripo3D parts!
        for part in manifest.parts {
            guard
                let posData = try? Data(contentsOf: dir.appendingPathComponent("\(part.stem)_pos.bin")),
                let nrmData = try? Data(contentsOf: dir.appendingPathComponent("\(part.stem)_nrm.bin")),
                let uvData = try? Data(contentsOf: dir.appendingPathComponent("\(part.stem)_uv.bin")),
                let idxData = try? Data(contentsOf: dir.appendingPathComponent("\(part.stem)_idx.bin")),
                let jIdxData = try? Data(contentsOf: dir.appendingPathComponent("\(part.stem)_jidx.bin")),
                let jWData = try? Data(contentsOf: dir.appendingPathComponent("\(part.stem)_jw.bin"))
            else {
                continue
            }

            let nv = part.vertex_count
            let posSrc = SCNGeometrySource(
                data: posData, semantic: .vertex, vectorCount: nv, usesFloatComponents: true,
                componentsPerVector: 3, bytesPerComponent: 4, dataOffset: 0, dataStride: 12
            )
            let nrmSrc = SCNGeometrySource(
                data: nrmData, semantic: .normal, vectorCount: nv, usesFloatComponents: true,
                componentsPerVector: 3, bytesPerComponent: 4, dataOffset: 0, dataStride: 12
            )
            let uvSrc = SCNGeometrySource(
                data: uvData, semantic: .texcoord, vectorCount: nv, usesFloatComponents: true,
                componentsPerVector: 2, bytesPerComponent: 4, dataOffset: 0, dataStride: 8
            )
            let elem = SCNGeometryElement(
                data: idxData, primitiveType: .triangles, primitiveCount: part.index_count / 3, bytesPerIndex: 4
            )
            let geo = SCNGeometry(sources: [posSrc, nrmSrc, uvSrc], elements: [elem])

            // Load hand-painted Tripo JPEG texture + soft stylized 2D cel shader!
            let mat = SCNMaterial()
            let texURL = dir.appendingPathComponent(part.tex)
            if let nsImg = NSImage(contentsOf: texURL) {
                mat.diffuse.contents = nsImg
            } else {
                mat.diffuse.contents = NSColor.white
            }
            mat.roughness.contents = 0.90
            mat.specular.contents = NSColor(white: 0.04, alpha: 1.0)
            mat.isDoubleSided = true
            mat.shaderModifiers = [.lightingModel: Self.celLightingShader]
            geo.materials = [mat]

            // Native Metal GPU 4-bone Linear Blend Skinning!
            let boneIdxSrc = SCNGeometrySource(
                data: jIdxData, semantic: .boneIndices, vectorCount: nv, usesFloatComponents: false,
                componentsPerVector: 4, bytesPerComponent: 2, dataOffset: 0, dataStride: 8
            )
            let boneWSrc = SCNGeometrySource(
                data: jWData, semantic: .boneWeights, vectorCount: nv, usesFloatComponents: true,
                componentsPerVector: 4, bytesPerComponent: 4, dataOffset: 0, dataStride: 16
            )

            let partNode = SCNNode(geometry: geo)
            partNode.name = "tripo_\(part.id)_\(part.role)"
            partNode.skinner = SCNSkinner(
                baseGeometry: geo,
                bones: tripoBoneNodes,
                boneInverseBindTransforms: invBindValues,
                boneWeights: boneWSrc,
                boneIndices: boneIdxSrc
            )
            tripoRoot.addChildNode(partNode)
            tripoPartNodesByRole[part.role, default: []].append(partNode)
            if part.role == "eye_l" || part.role == "eye_r" {
                tripoEyeNodes.append(partNode)
            }
        }

        rigRoot.addChildNode(tripoRoot)
        return true
    }

    // MARK: - External USDZ Loader (`assets/ada_fox_kitten.usdz`)
    private func loadExternalUSDZ(url: URL) -> Bool {
        guard let extScene = try? SCNScene(url: url, options: [.checkConsistency: true]) else { return false }
        let container = SCNNode()
        for child in extScene.rootNode.childNodes { container.addChildNode(child) }
        let (bMin, bMax) = container.boundingBox
        let rawH = max(0.01, CGFloat(bMax.y - bMin.y))
        let normScale: CGFloat = 0.35 / rawH
        let normWrapper = SCNNode()
        container.scale = SCNVector3(normScale, normScale, normScale)
        container.position = SCNVector3(
            -CGFloat(bMin.x + bMax.x) * 0.5 * normScale,
            -CGFloat(bMin.y) * normScale,
            -CGFloat(bMin.z + bMax.z) * 0.5 * normScale
        )
        normWrapper.addChildNode(container)
        container.enumerateHierarchy { node, _ in
            if let name = node.name, !name.isEmpty { self.externalBones[name.lowercased()] = node }
            if let morph = node.morpher { self.externalMorphers.append(morph) }
            if let geo = node.geometry {
                for mat in geo.materials { mat.shaderModifiers = [.lightingModel: Self.celLightingShader] }
            }
        }
        rigRoot.addChildNode(normWrapper)
        externalModelRoot = normWrapper
        return true
    }

    private func buildMinimalFallback() {
        let mat = SCNMaterial()
        mat.diffuse.contents = NSColor.white
        mat.shaderModifiers = [.lightingModel: Self.celLightingShader]
        for _ in 0..<6 {
            let n = SCNNode(geometry: SCNSphere(radius: 0.05))
            n.geometry?.materials = [mat]
            rigRoot.addChildNode(n)
            spineNodes.append(n)
        }
        let h = SCNNode(geometry: SCNSphere(radius: 0.075))
        h.geometry?.materials = [mat]
        headPivot.addChildNode(h)
        rigRoot.addChildNode(headPivot)
    }

    // MARK: - Math Helpers
    private func shortestArcQuat(from a: SIMD3<Float>, to b: SIMD3<Float>) -> simd_quatf {
        let la = simd_length(a), lb = simd_length(b)
        guard la > 1e-4, lb > 1e-4 else { return simd_quatf(ix: 0, iy: 0, iz: 0, r: 1) }
        let u = a / la, v = b / lb
        let d = simd_clamp(simd_dot(u, v), -1.0, 1.0)
        if d > 0.9999 { return simd_quatf(ix: 0, iy: 0, iz: 0, r: 1) }
        if d < -0.9999 { return simd_quatf(angle: .pi, axis: SIMD3<Float>(0, 0, 1)) }
        let axis = simd_normalize(simd_cross(u, v))
        return simd_quatf(angle: acos(d), axis: axis)
    }

    private func setBone(_ name: String, pos: SIMD3<Float>, rot: simd_quatf = simd_quatf(ix: 0, iy: 0, iz: 0, r: 1), scale: SIMD3<Float> = SIMD3<Float>(1, 1, 1)) {
        guard let idx = tripoBoneIndex[name], idx < tripoBoneNodes.count else { return }
        let n = tripoBoneNodes[idx]
        n.simdPosition = pos
        n.simdOrientation = rot
        n.simdScale = scale
    }

    // MARK: - 60 FPS Live Animation Update
    func applyPose(_ pose: AdaPose, viewSize: CGSize) {
        ppm = CGFloat(pose.ppm)
        screenW_m = max(2.0, viewSize.width / ppm)
        screenH_m = max(1.5, viewSize.height / ppm)
        camNode.camera?.orthographicScale = Double(screenH_m * 0.5)
        camNode.position = SCNVector3(screenW_m * 0.5, screenH_m * 0.5, 4.0)

        guard let rig = pose.rig3d else { return }

        // 1. Real height-reactive contact shadow directly on the macOS UI shelf!
        let rootX = Float(rig.root.first ?? 2.5)
        let rootBaseY = Float((rig.root.count > 2 ? rig.root[2] : 0.142) - 0.142)
        let surfY = Float(pose.surface_z ?? 0.0)
        let hAbove = CGFloat(pose.h_above ?? 0.0)
        let fade = pose.grabbed ? 0.0 : exp(-3.2 * hAbove)
        shadowNode.isHidden = fade < 0.04
        shadowNode.position = SCNVector3(CGFloat(rootX), CGFloat(surfY) + 0.002, -0.22)
        let sScale = 0.65 + 0.35 * fade
        shadowNode.scale = SCNVector3(sScale, sScale, 1.0)
        shadowNode.opacity = fade

        // 2. Drive the 39-Bone Hardware-Skinned Tripo3D Spirit Fox-Kitten!
        if isUsingTripoSkinned {
            applyToTripoSkinnedRig(rig: rig, pose: pose, rootX: rootX, rootBaseY: rootBaseY)
            needsDisplay = true
            return
        }

        // 3. External USDZ fallback
        if isUsingExternalUSDZ, let extRoot = externalModelRoot {
            let bPitch = CGFloat(rig.body_rot.count > 0 ? rig.body_rot[0] : 0.0)
            let bYaw = CGFloat(rig.body_rot.count > 1 ? rig.body_rot[1] : 0.0)
            let bRoll = CGFloat(rig.body_rot.count > 2 ? rig.body_rot[2] : 0.0)
            extRoot.position = SCNVector3(CGFloat(rootX), CGFloat(rootBaseY), 0.0)
            extRoot.eulerAngles = SCNVector3(bRoll, -bYaw, -bPitch)
            needsDisplay = true
            return
        }
    }

    private func applyToTripoSkinnedRig(rig: AdaRig3D, pose: AdaPose, rootX: Float, rootBaseY: Float) {
        let f: Float = pose.facing >= 0 ? 1.0 : -1.0
        let bs = rig.blendshapes
        let micro = pose.micro_anim ?? "none"
        let mph = Float(pose.micro_phase ?? 0.0)
        let bPitch = Float(rig.body_rot.count > 0 ? rig.body_rot[0] : 0.0)
        let bYaw = Float(rig.body_rot.count > 1 ? rig.body_rot[1] : 0.0)
        let bRoll = Float(rig.body_rot.count > 2 ? rig.body_rot[2] : 0.0)

        // Place & orient whole character cleanly in macOS world!
        // Keep a charming ~22-deg 3/4 bias in front view so BOTH eyes AND the lush fox tail shine together!
        let frontBias: Float = (abs(bYaw - Float.pi * 0.5) < 0.35) ? (f * 0.36) : 0.0
        let scYaw = -bYaw + frontBias
        let puffBody = Float(bs["fur_puff_body"] ?? 0.0)
        let breath = Float(bs["breath_expand"] ?? 0.0)
        let vz = Float(pose.vz ?? 0.0)
        let impact = Float(pose.land_impact ?? 0.0)
        let clampedRootPitch = simd_clamp(bPitch, -0.42, 0.42)

        // Subtle Disney Squash & Stretch + 1.15x crisp display presence (~120 pt tall!)
        let baseScale: Float = 1.15
        var sqX: Float = baseScale
        var sqY: Float = baseScale
        if (pose.pounce_stage ?? 0) == 1 || micro == "wiggle" {
            sqX = baseScale * 1.07; sqY = baseScale * 0.90
        } else if impact > 0.12 {
            sqX = baseScale * (1.0 + 0.11 * impact); sqY = baseScale * (1.0 - 0.11 * impact)
        } else if !pose.grabbed && abs(vz) > 0.85 {
            let st = min(0.11, abs(vz) * 0.036)
            sqX = baseScale * (1.0 + st * 0.6); sqY = baseScale * (1.0 - st * 0.4)
        }

        tripoRoot.simdPosition = SIMD3<Float>(rootX, rootBaseY, 0.0)
        tripoRoot.simdEulerAngles = SIMD3<Float>(bRoll, scYaw, -clampedRootPitch)
        tripoRoot.simdScale = SIMD3<Float>(sqX, sqY, baseScale * (1.0 + 0.04 * breath))

        // Helper: convert world rig point `[wx, wy_depth, wz_up]` -> character local canonical space (+X fwd, +Y up, +Z right)
        func toLocal(_ arr: [Double]) -> SIMD3<Float> {
            guard arr.count >= 3 else { return .zero }
            let dx = Float(arr[0]) - rootX
            let dy = Float(arr[2]) - rootBaseY
            let dz = Float(arr[1])
            // Project onto character's local +X forward axis using facing `f`
            return SIMD3<Float>(dx * f, dy, dz)
        }

        // 1. 6-Bone Soft Spine (`pelvis`, `spine_1..4`, `chest`) — relative delta from rest!
        let spineNames = ["pelvis", "spine_1", "spine_2", "spine_3", "spine_4", "chest"]
        let restPelvisY = tripoRestPos[tripoBoneIndex["pelvis"] ?? 0].y
        let restChestY = tripoRestPos[tripoBoneIndex["chest"] ?? 5].y
        let livePelvis = rig.spine.first.map { toLocal($0) } ?? SIMD3<Float>(-0.06, restPelvisY, 0)
        let liveChest = rig.spine.last.map { toLocal($0) } ?? SIMD3<Float>(0.06, restChestY, 0)

        let dPelvisY = simd_clamp(livePelvis.y - 0.142, -0.078, 0.050)
        let dChestY = simd_clamp(liveChest.y - 0.152, -0.072, 0.080)
        let wiggleZ: Float = (micro == "wiggle") ? sin(mph * Float.pi * 6.0) * 0.018 : 0.0

        var liveSpinePos: [SIMD3<Float>] = []
        for i in 0..<6 {
            let bname = spineNames[i]
            let rpos = tripoRestPos[tripoBoneIndex[bname] ?? i]
            let u = Float(i) / 5.0
            let archDz: Float = rig.spine.count > i
                ? simd_clamp((toLocal(rig.spine[i]).y - (livePelvis.y * (1 - u) + liveChest.y * u)), -0.04, 0.05)
                : 0.0
            let spRoll = Float(rig.spine_rolls.count > i ? rig.spine_rolls[i] : 0.0) - bRoll
            let pos = SIMD3<Float>(
                rpos.x,
                max(0.035, rpos.y + dPelvisY * (1 - u) + dChestY * u + archDz + 0.004 * breath),
                rpos.z + wiggleZ * (1 - u)
            )
            let pAng = atan2((dChestY - dPelvisY), 0.12) * 0.45
            let rot = simd_quatf(angle: spRoll, axis: SIMD3<Float>(1, 0, 0))
                * simd_quatf(angle: pAng, axis: SIMD3<Float>(0, 0, 1))
            let sc = 1.0 + 0.14 * puffBody + 0.03 * breath
            setBone(bname, pos: pos, rot: rot, scale: SIMD3<Float>(sc, sc, sc))
            liveSpinePos.append(pos)
        }

        // 2. Head Bone (`head`) + Independent 3D Ears (`ear_l`, `ear_r`)!
        let rHead = tripoRestPos[tripoBoneIndex["head"] ?? 6]
        let hPitch = Float(rig.head_rot.count > 0 ? rig.head_rot[0] : 0.0)
        let hYaw = Float(rig.head_rot.count > 1 ? rig.head_rot[1] : 0.0)
        let hRoll = Float(rig.head_rot.count > 2 ? rig.head_rot[2] : 0.0)
        let shake = (micro == "shake") ? sin(mph * Float.pi * 6.0) * 0.28 * (1.0 - mph) : 0.0
        let purrBob: Float = (micro == "purr") ? sin(mph * Float.pi * 4.0) * 0.004 : 0.0
        let groomDip: Float = (micro == "groom_chest") ? -0.025 * (0.5 + 0.5 * sin(mph * Float.pi * 2.0)) : 0.0

        let headPos = SIMD3<Float>(rHead.x, max(0.08, rHead.y + dChestY * 0.88 + purrBob + groomDip), rHead.z)
        let headRot = simd_quatf(angle: hYaw * 0.55, axis: SIMD3<Float>(0, 1, 0))
            * simd_quatf(angle: -hPitch * 0.75, axis: SIMD3<Float>(0, 0, 1))
            * simd_quatf(angle: hRoll + shake, axis: SIMD3<Float>(1, 0, 0))
        setBone("head", pos: headPos, rot: headRot)

        // Ears follow head + independent 3D swivel (M16) & twitch (M15)!
        let headDelta = headPos - rHead
        for (ename, arr, sideSign) in [("ear_l", rig.ear_l, Float(-1.0)), ("ear_r", rig.ear_r, Float(1.0))] {
            let rEar = tripoRestPos[tripoBoneIndex[ename] ?? 7]
            let ep = Float(arr.first ?? 0.0)
            let ey = Float(arr.last ?? 0.0)
            let earPos = rHead + headDelta + headRot.act(rEar - rHead)
            let earLocalRot = simd_quatf(angle: ey * 0.45, axis: SIMD3<Float>(0, 1, 0))
                * simd_quatf(angle: sideSign * ep * 0.45, axis: SIMD3<Float>(1, 0, 0))
                * simd_quatf(angle: ep * 0.35, axis: SIMD3<Float>(0, 0, 1))
            setBone(ename, pos: earPos, rot: headRot * earLocalRot)
        }

        // Subtle Blink (M10/M11) & Happy Squint (M12) on separated Tripo eye parts!
        let blink = Float(bs["eye_blink_l"] ?? 0.0)
        let eyeFade = max(0.18, 1.0 - blink * 0.82)
        for en in tripoEyeNodes {
            en.opacity = CGFloat(eyeFade)
        }

        // 3. All 4 Digitigrade Legs (`fl`, `fr`, `bl`, `br`: 4 smooth skinned bones each!)
        let isLoaf = rig.loaf > 0.65 && !pose.grabbed
        for (lname, pts) in rig.legs {
            guard pts.count == 4 else { continue }
            let jNames = ["\(lname)_upper", "\(lname)_knee", "\(lname)_hock", "\(lname)_paw"]
            let isFront = lname.hasPrefix("f")
            let restPts = jNames.map { tripoRestPos[tripoBoneIndex[$0] ?? 0] }
            let hipShiftY = isFront ? dChestY * 0.65 : dPelvisY * 0.70

            // Compute live local delta for each of the 4 leg joints relative to rest pose!
            let p0 = toLocal(pts[0]), p3 = toLocal(pts[3])
            let pawDX = simd_clamp((p3.x - p0.x) - (restPts[3].x - restPts[0].x), -0.095, 0.095)
            let pawDY = simd_clamp(p3.y - restPts[3].y, -0.06, 0.14)

            var liveJ: [SIMD3<Float>] = []
            for k in 0..<4 {
                let frac = Float(k) / 3.0
                var dx = pawDX * frac
                var dy = hipShiftY * (1.0 - frac) + pawDY * frac
                var dz: Float = 0.0

                // Expressive front-left paw micro animations (groom_paw, groom_ear, bat_cursor!)
                if lname == "fl" && !pose.grabbed {
                    if micro == "groom" {
                        let cyc = sin(mph * Float.pi * 2.0)
                        dx += (0.045 + cyc * 0.012) * frac
                        dy += (0.125 + abs(cyc) * 0.020) * frac
                    } else if micro == "groom_ear" {
                        let ang = mph * Float.pi * 2.0
                        dx += (0.020 + cos(ang) * 0.016) * frac
                        dy += (0.185 + sin(ang) * 0.020) * frac
                    } else if micro == "bat" {
                        let sw = sin(mph * Float.pi)
                        dx += 0.085 * sw * frac
                        dy += 0.115 * sw * frac
                    }
                } else if isLoaf {
                    // Tuck paws softly under body during loaf/donut!
                    dx *= 0.25
                    dy = min(dy, -0.02 * frac)
                    dz = (lname.hasSuffix("l") ? 0.016 : -0.016) * frac
                }

                // Mid-joint knee/hock bend outward naturally
                if k == 1 || k == 2 {
                    let liftArch = max(0.0, pawDY) * 0.35
                    dx -= (isFront ? 0.012 : 0.018) * (liftArch / 0.04)
                }
                liveJ.append(SIMD3<Float>(restPts[k].x + dx, max(0.0, restPts[k].y + dy), restPts[k].z + dz))
            }

            for k in 0..<4 {
                let rVec = (k < 3) ? (restPts[k + 1] - restPts[k]) : (restPts[3] - restPts[2])
                let lVec = (k < 3) ? (liveJ[k + 1] - liveJ[k]) : (liveJ[3] - liveJ[2])
                let q = shortestArcQuat(from: rVec, to: lVec)
                let sc: Float = isLoaf && k >= 2 ? 0.72 : 1.0
                setBone(jNames[k], pos: liveJ[k], rot: q, scale: SIMD3<Float>(sc, sc, sc))
            }
        }

        // 4. Lush 14-Bone Verlet Plumed Fox Tail (`tail_01..14`)!
        let puffTail = Float(bs["fur_puff_tail"] ?? 0.25)
        let tRest0 = tripoRestPos[tripoBoneIndex["tail_01"] ?? 25]
        let tLive0 = rig.tail.first.map { toLocal($0) } ?? tRest0
        let tailBaseOffset = SIMD3<Float>(0, dPelvisY * 0.85, wiggleZ)

        var liveTail: [SIMD3<Float>] = []
        let nTail = min(14, rig.tail.count)
        for i in 0..<nTail {
            let bname = String(format: "tail_%02d", i + 1)
            let rpos = tripoRestPos[tripoBoneIndex[bname] ?? (25 + i)]
            let frac = Float(i) / 13.0
            let lp = toLocal(rig.tail[i])
            // Blend smoothly between sculpted Tripo rest curve and live 14-link Verlet offset!
            let liveRel = lp - tLive0
            let restRel = rpos - tRest0
            let blendedRel = simd_mix(restRel, liveRel, SIMD3<Float>(repeating: 0.68 * (0.35 + 0.65 * frac)))
            let pos = tRest0 + tailBaseOffset + blendedRel
            liveTail.append(pos)
        }

        let tScale = 1.0 + 0.22 * max(0.0, puffTail - 0.25)
        for i in 0..<nTail {
            let bname = String(format: "tail_%02d", i + 1)
            let rIdx = tripoBoneIndex[bname] ?? (25 + i)
            let rNext = tripoBoneIndex[String(format: "tail_%02d", min(14, i + 2))] ?? rIdx
            let rPrev = tripoBoneIndex[String(format: "tail_%02d", max(1, i))] ?? rIdx
            let rVec = (i < nTail - 1) ? (tripoRestPos[rNext] - tripoRestPos[rIdx]) : (tripoRestPos[rIdx] - tripoRestPos[rPrev])
            let lVec = (i < nTail - 1) ? (liveTail[i + 1] - liveTail[i]) : (liveTail[i] - liveTail[max(0, i - 1)])
            let q = shortestArcQuat(from: rVec, to: lVec)
            setBone(bname, pos: liveTail[i], rot: q, scale: SIMD3<Float>(tScale, tScale, tScale))
        }
    }
}
