import AppKit
import Foundation
import SceneKit
import simd

/// Manifest for our 43-bone seamless auto-rigged Tripo3D Spirit Fox-Kitten bundle.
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

/// Ada v0.7.0 Native Transparent SceneKit 43-Bone Seamless Cel-Shaded Engine.
///
/// Key architectural fixes over v0.6.1:
/// 1. Loads all 43 seam-welded anatomical bones (6 spine, 2 real neck bones `neck_1`/`neck_2`,
///    head, 2 independent ears, 2 animated whisker pads, 4x4 digitigrade Z-legs, 14-bone Verlet tail).
/// 2. Consumes canonical-local 3D joint coordinates directly from Python's IK solver — ZERO
///    double-rotation projection bugs and ZERO rubber-noodle leg interpolation!
/// 3. Pivots body roll/pitch cleanly around center-of-mass (`rollPivotNode`) so side-lying (D16/D17),
///    supine belly-up (D18), roll-over (G07), and cat righting (F06–F08) rest naturally on shelves.
/// 4. Animates blinks (M10/M11), squints (M12), and wide eyes by crisp vertical eye squash around
///    each eye's true center instead of ghostly opacity fading.
final class AdaScene3DView: SCNView {
    private let sceneObj = SCNScene()
    private let camNode = SCNNode()
    private let rigRoot = SCNNode()
    private let worldRoot = SCNNode()
    private let rollPivotNode = SCNNode()
    private let shadowNode = SCNNode()

    // 43-Bone Hardware-Skinned Seamless Tripo3D Model State
    private var tripoRoot = SCNNode()
    private var tripoBoneNodes: [SCNNode] = []
    private var tripoBoneIndex: [String: Int] = [:]
    private var tripoRestPos: [SIMD3<Float>] = []
    private var tripoEyeNodes: [(node: SCNNode, center: SIMD3<Float>)] = []
    private var tripoPartNodesByRole: [String: [SCNNode]] = [:]
    private var tripoMaterialsByRole: [String: [SCNMaterial]] = [:]
    private(set) var activeModelLabel: String = "3D Cel"

    // External USDZ state
    private var externalModelRoot: SCNNode?
    private var externalBones: [String: SCNNode] = [:]
    private var externalMorphers: [SCNMorpher] = []
    private(set) var isUsingExternalUSDZ: Bool = false
    private(set) var isUsingTripoSkinned: Bool = false

    // Minimal fallback nodes
    private var spineNodes: [SCNNode] = []
    private var headPivot = SCNNode()

    private var ppm: CGFloat = 285.0
    private var screenW_m: CGFloat = 5.3
    private var screenH_m: CGFloat = 3.4
    private var lastTintKey: Int = -1

    override var isOpaque: Bool { false }
    override func hitTest(_ point: NSPoint) -> NSView? { nil }

    // Studio 3-Tone Anime Cel Lighting + Per-Pixel Internal Limb Crease Contour + Chin/Belly AO!
    // Separates every limb, fold, knee, hock, ear, and tail tuft cleanly even on pure snow-white fur.
    private static let celLightingShader = """
    float ndotl = dot(_surface.normal, _light.direction);
    float hiBand = smoothstep(0.06, 0.24, ndotl);
    float shBand = smoothstep(-0.36, -0.06, ndotl);
    float upAO = smoothstep(-0.85, 0.25, _surface.normal.y);
    float3 shadowCol = float3(0.71, 0.80, 0.91);
    float3 midCol    = float3(0.92, 0.96, 1.00);
    float3 hiCol     = float3(1.04, 1.04, 1.04);
    float3 ramp = mix(shadowCol, midCol, shBand * (0.68 + 0.32 * upAO));
    ramp = mix(ramp, hiCol, hiBand);

    float ndotv = clamp(abs(dot(_surface.normal, _surface.view)), 0.0, 1.0);
    // Crisp internal anime crease ink along every grazing 3D limb contour!
    float creaseInk = 1.0 - smoothstep(0.14, 0.37, ndotv);
    float3 inkTint = float3(0.24, 0.34, 0.48);

    float rim = pow(1.0 - ndotv, 3.2) * max(0.0, ndotl + 0.35) * 0.22;
    float3 lit = mix(_light.intensity.rgb * ramp, inkTint, creaseInk * 0.58) + float3(0.55, 0.94, 1.0) * rim;
    _lightingContribution.diffuse += lit;
    """

    // Per-Limb Inverted-Hull Ink Shell Extrusion (1.7mm along XYZ-welded smooth normals!)
    private static let outlineExtrudeShader = """
    _geometry.position.xyz += normalize(_geometry.normal) * 0.0017;
    """

    init(frame: NSRect, tripoBundleURL: URL? = nil, usdzURL: URL? = nil) {
        super.init(frame: frame, options: [SCNView.Option.preferredRenderingAPI.rawValue: SCNRenderingAPI.metal.rawValue])
        wantsLayer = true
        layer?.backgroundColor = NSColor.clear.cgColor
        backgroundColor = .clear
        antialiasingMode = .multisampling4X
        isPlaying = true
        rendersContinuously = true
        preferredFramesPerSecond = 60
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

        let cam = SCNCamera()
        cam.usesOrthographicProjection = true
        cam.orthographicScale = Double(screenH_m * 0.5)
        cam.zNear = 0.05
        cam.zFar = 12.0
        camNode.camera = cam
        camNode.position = SCNVector3(screenW_m * 0.5, screenH_m * 0.5, 4.0)
        sceneObj.rootNode.addChildNode(camNode)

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

        let shGeo = SCNPlane(width: 0.25, height: 0.062)
        shGeo.cornerRadius = 0.031
        let shMat = SCNMaterial()
        shMat.diffuse.contents = NSColor(calibratedRed: 0.07, green: 0.14, blue: 0.26, alpha: 0.30)
        shMat.lightingModel = .constant
        shMat.writesToDepthBuffer = false
        shGeo.materials = [shMat]
        shadowNode.geometry = shGeo
        sceneObj.rootNode.addChildNode(shadowNode)

        sceneObj.rootNode.addChildNode(rigRoot)
        rigRoot.addChildNode(worldRoot)
        worldRoot.addChildNode(rollPivotNode)

        if let dir = tripoBundleURL, loadSkinnedTripoBundle(dir: dir) {
            isUsingTripoSkinned = true
            activeModelLabel = "Tripo3D 45-Bone Seamless"
            return
        }
        if let url = usdzURL, FileManager.default.fileExists(atPath: url.path), loadExternalUSDZ(url: url) {
            isUsingExternalUSDZ = true
            activeModelLabel = "3D USDZ"
            return
        }
        buildMinimalFallback()
        activeModelLabel = "3D Cel"
    }

    // MARK: - 43-Bone Metal GPU Skinned Seamless Tripo3D Loader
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

        var invBindValues: [NSValue] = []
        tripoBoneNodes.removeAll()
        tripoBoneIndex.removeAll()
        tripoRestPos.removeAll()
        tripoEyeNodes.removeAll()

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
            tripoMaterialsByRole[part.role, default: []].append(mat)

            // Per-Limb Depth-Tested Inverted-Hull Anime Ink Shell!
            // Separates overlapping front/far legs, tail, head, ears, chest ruff & torso cleanly in 3D!
            let outlineRoles: Set<String> = [
                "head", "ear_l", "ear_r", "chest_ruff", "torso",
                "leg_fl", "leg_fr", "leg_bl", "leg_br", "tail"
            ]
            if outlineRoles.contains(part.role) {
                let outGeo = SCNGeometry(sources: [posSrc, nrmSrc, uvSrc], elements: [elem])
                let outMat = SCNMaterial()
                outMat.lightingModel = .constant
                outMat.diffuse.contents = NSColor(calibratedRed: 0.18, green: 0.27, blue: 0.39, alpha: 1.0)
                outMat.cullMode = .front
                outMat.isDoubleSided = false
                outMat.readsFromDepthBuffer = true
                outMat.writesToDepthBuffer = true
                outMat.shaderModifiers = [.geometry: Self.outlineExtrudeShader]
                outGeo.materials = [outMat]

                let outNode = SCNNode(geometry: outGeo)
                outNode.name = "ink_\(part.id)_\(part.role)"
                outNode.skinner = SCNSkinner(
                    baseGeometry: outGeo,
                    bones: tripoBoneNodes,
                    boneInverseBindTransforms: invBindValues,
                    boneWeights: boneWSrc,
                    boneIndices: boneIdxSrc
                )
                tripoRoot.addChildNode(outNode)
            }

            if part.role == "eye_l" || part.role == "eye_r" {
                let c = SIMD3<Float>(
                    Float(part.center.count > 0 ? part.center[0] : 0.13),
                    Float(part.center.count > 1 ? part.center[1] : 0.23),
                    Float(part.center.count > 2 ? part.center[2] : 0.0)
                )
                tripoEyeNodes.append((partNode, c))
            }
        }

        rollPivotNode.addChildNode(tripoRoot)
        return true
    }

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
        guard la > 1e-5, lb > 1e-5 else { return simd_quatf(ix: 0, iy: 0, iz: 0, r: 1) }
        let u = a / la, v = b / lb
        let d = simd_clamp(simd_dot(u, v), -1.0, 1.0)
        if d > 0.9999 { return simd_quatf(ix: 0, iy: 0, iz: 0, r: 1) }
        if d < -0.9999 { return simd_quatf(angle: .pi, axis: SIMD3<Float>(0, 0, 1)) }
        let axis = simd_normalize(simd_cross(u, v))
        return simd_quatf(angle: acos(d), axis: axis)
    }

    private func v3(_ arr: [Double], fallback: SIMD3<Float> = .zero) -> SIMD3<Float> {
        guard arr.count >= 3 else { return fallback }
        return SIMD3<Float>(Float(arr[0]), Float(arr[1]), Float(arr[2]))
    }

    private func restPos(_ name: String) -> SIMD3<Float> {
        guard let idx = tripoBoneIndex[name], idx < tripoRestPos.count else { return .zero }
        return tripoRestPos[idx]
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

        SCNTransaction.begin()
        SCNTransaction.disableActions = true
        defer { SCNTransaction.commit() }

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

        if isUsingTripoSkinned {
            applyToTripo43BoneRig(rig: rig, pose: pose, rootX: rootX, rootBaseY: rootBaseY)
            return
        }

        if isUsingExternalUSDZ, let extRoot = externalModelRoot {
            let bPitch = CGFloat(rig.body_rot.count > 0 ? rig.body_rot[0] : 0.0)
            let bYaw = CGFloat(rig.body_rot.count > 1 ? rig.body_rot[1] : 0.0)
            let bRoll = CGFloat(rig.body_rot.count > 2 ? rig.body_rot[2] : 0.0)
            extRoot.position = SCNVector3(CGFloat(rootX), CGFloat(rootBaseY), 0.0)
            extRoot.eulerAngles = SCNVector3(bRoll, -bYaw, -bPitch)
            return
        }
    }

    private func applyToTripo43BoneRig(rig: AdaRig3D, pose: AdaPose, rootX: Float, rootBaseY: Float) {
        let f: Float = pose.facing >= 0 ? 1.0 : -1.0
        let bs = rig.blendshapes
        let micro = pose.micro_anim ?? "none"
        let mph = Float(pose.micro_phase ?? 0.0)
        let bPitch = Float(rig.body_rot.count > 0 ? rig.body_rot[0] : 0.0)
        let bYaw = Float(rig.body_rot.count > 1 ? rig.body_rot[1] : 0.0)
        let bRoll = Float(rig.body_rot.count > 2 ? rig.body_rot[2] : 0.0)

        // Place world root & pivot roll/pitch cleanly around Center-of-Mass (`rollPivotY`)!
        // Keep a subtle 18-deg 3/4 turn in front view so BOTH eyes AND the lush fox tail read crisply.
        let frontBias: Float = (abs(bYaw - Float.pi * 0.5) < 0.30) ? (f * 0.30) : 0.0
        let scYaw = -bYaw + frontBias
        let puffBody = Float(bs["fur_puff_body"] ?? 0.0)
        let breath = Float(bs["breath_expand"] ?? 0.0)
        let bellySag = Float(bs["belly_sag"] ?? 0.0)
        let vz = Float(pose.vz ?? 0.0)
        let impact = Float(pose.land_impact ?? 0.0)
        let clampedRootPitch = simd_clamp(bPitch, -1.35, 0.70)

        let baseScale: Float = 1.15
        var sqX: Float = baseScale
        var sqY: Float = baseScale
        if (pose.pounce_stage ?? 0) == 1 || micro == "wiggle" {
            sqX = baseScale * 1.05; sqY = baseScale * 0.93
        } else if impact > 0.14 {
            sqX = baseScale * (1.0 + 0.09 * impact); sqY = baseScale * (1.0 - 0.09 * impact)
        } else if !pose.grabbed && abs(vz) > 0.90 {
            let st = min(0.09, abs(vz) * 0.030)
            sqX = baseScale * (1.0 + st * 0.5); sqY = baseScale * (1.0 - st * 0.35)
        }

        let rollPivotY = Float(rig.roll_pivot_y ?? 0.095)
        // When rolled onto side (D16/D17) or supine (D18), keep flank resting flush on shelf (Y=0)!
        let rollSinkFix = abs(sin(bRoll)) * 0.014
        worldRoot.simdPosition = SIMD3<Float>(rootX, rootBaseY - rollSinkFix, 0.0)
        worldRoot.simdOrientation = simd_quatf(angle: scYaw, axis: SIMD3<Float>(0, 1, 0))
        worldRoot.simdScale = SIMD3<Float>(sqX, sqY, baseScale * (1.0 + 0.035 * breath))

        rollPivotNode.simdPosition = SIMD3<Float>(0, rollPivotY, 0)
        rollPivotNode.simdOrientation = simd_quatf(angle: -clampedRootPitch, axis: SIMD3<Float>(0, 0, 1))
            * simd_quatf(angle: bRoll, axis: SIMD3<Float>(1, 0, 0))
        tripoRoot.simdPosition = SIMD3<Float>(0, -rollPivotY, 0)

        // Dynamic Camera-Relative Near-vs-Far Limb Depth Tinting!
        // When walking/sitting in profile or 3/4 view, far-side legs & far ear take a crisp cool glacial shadow
        // while near-side limbs stay snow-white — instantly readable 3D limb separation!
        let camLocalZ = cos(scYaw) // >0 => +Z (right side) faces camera; <0 => -Z (left side) faces camera
        let sideStrength = min(1.0, abs(camLocalZ) * 1.35)
        // Quantize material tint/glow updates so we don't thrash Metal uniform commits 1,440x/sec!
        let spiritGlow = Float(bs["spirit_glow"] ?? 0.85)
        let rightIsNear = camLocalZ >= 0.0
        let sideBucket = Int((sideStrength * 12.0).rounded())
        let glowBucket = Int((spiritGlow * 20.0).rounded())
        let tintKey = (rightIsNear ? 1 : 0) * 10000 + sideBucket * 100 + glowBucket
        if tintKey != lastTintKey {
            lastTintKey = tintKey
            let nearTint = NSColor(calibratedRed: 1.00, green: 1.00, blue: 1.00, alpha: 1.0)
            let farTint = NSColor(
                calibratedRed: CGFloat(1.0 - 0.21 * sideStrength),
                green: CGFloat(1.0 - 0.14 * sideStrength),
                blue: CGFloat(1.0 - 0.05 * sideStrength),
                alpha: 1.0
            )
            let torsoTint = NSColor(calibratedRed: 0.94, green: 0.965, blue: 0.995, alpha: 1.0)
            let glowIntensity = CGFloat(simd_clamp((spiritGlow - 0.32) * 0.12, 0.008, 0.16))
            let glowColor = NSColor(
                calibratedRed: 0.24 * glowIntensity,
                green: 0.86 * glowIntensity,
                blue: 1.00 * glowIntensity,
                alpha: 1.0
            )
            let dimGlowColor = NSColor(
                calibratedRed: 0.18 * glowIntensity * 0.45,
                green: 0.72 * glowIntensity * 0.45,
                blue: 0.92 * glowIntensity * 0.45,
                alpha: 1.0
            )
            for (role, mats) in tripoMaterialsByRole {
                let tint: NSColor
                if role == "leg_fr" || role == "leg_br" || role == "ear_r" {
                    tint = rightIsNear ? nearTint : farTint
                } else if role == "leg_fl" || role == "leg_bl" || role == "ear_l" {
                    tint = rightIsNear ? farTint : nearTint
                } else if role == "torso" {
                    tint = torsoTint
                } else {
                    tint = nearTint
                }
                let isSpiritPart = (role == "tail" || role == "chest_ruff" || role == "ear_l" || role == "ear_r" || role == "head")
                for m in mats {
                    m.multiply.contents = tint
                    m.emission.contents = isSpiritPart ? glowColor : dimGlowColor
                }
            }
        }

        // ====================================================================
        // 1. 6-Bone Curved 3D Spine (`pelvis`, `spine_1..4`, `chest`)
        //    Consumed DIRECTLY in canonical local space (+X fwd, +Y up, +Z right)!
        // ====================================================================
        let spineNames = ["pelvis", "spine_1", "spine_2", "spine_3", "spine_4", "chest"]
        var liveSpine: [SIMD3<Float>] = []
        for i in 0..<6 {
            let rpos = restPos(spineNames[i])
            let lpos = (rig.spine.count > i) ? v3(rig.spine[i], fallback: rpos) : rpos
            liveSpine.append(lpos)
        }

        var spineQuats: [simd_quatf] = []
        for i in 0..<6 {
            let bname = spineNames[i]
            let rCur = restPos(bname)
            let rNext = (i < 5) ? restPos(spineNames[i + 1]) : rCur
            let rPrev = (i > 0) ? restPos(spineNames[i - 1]) : rCur
            let rVec = (i < 5) ? (rNext - rCur) : (rCur - rPrev)
            let lVec = (i < 5) ? (liveSpine[i + 1] - liveSpine[i]) : (liveSpine[i] - liveSpine[i - 1])

            let spRoll = Float(rig.spine_rolls.count > i ? rig.spine_rolls[i] : 0.0)
            let tangQ = shortestArcQuat(from: rVec, to: lVec)
            let rollQ = simd_quatf(angle: spRoll, axis: SIMD3<Float>(1, 0, 0))
            let q = tangQ * rollQ
            spineQuats.append(q)

            // Subtle breathing expansion & belly sag on mid-spine (spine_2..3) + piloerection puff!
            let midW: Float = (i >= 1 && i <= 4) ? sin(Float(i) / 5.0 * Float.pi) : 0.0
            let scY = 1.0 + 0.12 * puffBody + 0.03 * breath * midW + 0.06 * bellySag * midW
            let scZ = 1.0 + 0.14 * puffBody + 0.035 * breath * midW + 0.09 * bellySag * midW
            let scX = 1.0 + 0.04 * puffBody
            setBone(bname, pos: liveSpine[i], rot: q, scale: SIMD3<Float>(scX, scY, scZ))
        }

        // ====================================================================
        // 2. Real 2-Bone S-Curved Neck (`neck_1`, `neck_2`) + Head + Ears + Whiskers!
        //    Uses full chest->neck_2 and neck_1->head chords (ZERO tiny-segment angle jitter!)
        // ====================================================================
        let rChest = restPos("chest")
        let rN1 = restPos("neck_1")
        let rN2 = restPos("neck_2")
        let rHead = restPos("head")

        let lChest = liveSpine[5]
        let lN1 = (rig.neck.count > 0) ? v3(rig.neck[0], fallback: rN1) : rN1
        let lN2 = (rig.neck.count > 1) ? v3(rig.neck[1], fallback: rN2) : rN2
        let lHead = (rig.neck.count > 2) ? v3(rig.neck[2], fallback: rHead) : rHead

        let hPitch = Float(rig.head_rot.count > 0 ? rig.head_rot[0] : 0.0)
        let hYaw = Float(rig.head_rot.count > 1 ? rig.head_rot[1] : 0.0)
        let hRoll = Float(rig.head_rot.count > 2 ? rig.head_rot[2] : 0.0)
        let shake = (micro == "shake") ? sin(mph * Float.pi * 6.0) * 0.24 * (1.0 - mph) : 0.0
        let purrBob: Float = (micro == "purr") ? sin(mph * Float.pi * 4.0) * 0.0025 : 0.0

        // Smooth long-chord tangent rotations + cascading yaw/pitch/roll from chest -> neck_1 -> neck_2 -> head!
        let n1TangQ = shortestArcQuat(from: rN2 - rChest, to: lN2 - lChest)
        let n1YawQ = simd_quatf(angle: hYaw * 0.28, axis: SIMD3<Float>(0, 1, 0))
            * simd_quatf(angle: -hPitch * 0.20, axis: SIMD3<Float>(0, 0, 1))
            * simd_quatf(angle: (hRoll + shake) * 0.24, axis: SIMD3<Float>(1, 0, 0))
        setBone("neck_1", pos: lN1, rot: n1TangQ * n1YawQ)

        let n2TangQ = shortestArcQuat(from: rHead - rN1, to: lHead - lN1)
        let n2YawQ = simd_quatf(angle: hYaw * 0.58, axis: SIMD3<Float>(0, 1, 0))
            * simd_quatf(angle: -hPitch * 0.45, axis: SIMD3<Float>(0, 0, 1))
            * simd_quatf(angle: (hRoll + shake) * 0.52, axis: SIMD3<Float>(1, 0, 0))
        setBone("neck_2", pos: lN2, rot: n2TangQ * n2YawQ)

        let headPos = SIMD3<Float>(lHead.x, lHead.y + purrBob, lHead.z)
        let headRot = simd_quatf(angle: hYaw * 0.90, axis: SIMD3<Float>(0, 1, 0))
            * simd_quatf(angle: -hPitch * 0.85, axis: SIMD3<Float>(0, 0, 1))
            * simd_quatf(angle: hRoll + shake, axis: SIMD3<Float>(1, 0, 0))
        setBone("head", pos: headPos, rot: headRot)

        // Independent 3D Ears (`ear_l`, `ear_r`) anchored strictly to deformed head!
        for (ename, arr, sideSign) in [("ear_l", rig.ear_l, Float(-1.0)), ("ear_r", rig.ear_r, Float(1.0))] {
            let rEar = restPos(ename)
            let ep = Float(arr.first ?? 0.0)
            let ey = Float(arr.last ?? 0.0)
            let earPos = headPos + headRot.act(rEar - rHead)
            let earLocalRot = simd_quatf(angle: ey * 0.42, axis: SIMD3<Float>(0, 1, 0))
                * simd_quatf(angle: sideSign * ep * 0.45, axis: SIMD3<Float>(1, 0, 0))
                * simd_quatf(angle: ep * 0.32, axis: SIMD3<Float>(0, 0, 1))
            setBone(ename, pos: earPos, rot: headRot * earLocalRot)
        }

        // Animated Whiskers (`whisker_l`, `whisker_r` — M17!) anchored strictly to deformed cheek pads!
        let wFwdL = Float(rig.whisker_l?.first ?? Double(bs["whiskers_forward"] ?? 0.15))
        let wFwdR = Float(rig.whisker_r?.first ?? Double(bs["whiskers_forward"] ?? 0.15))
        for (wname, wAmt, sideSign) in [("whisker_l", wFwdL, Float(-1.0)), ("whisker_r", wFwdR, Float(1.0))] {
            let rW = restPos(wname)
            let wPos = headPos + headRot.act(rW - rHead)
            // Positive wAmt sweeps whiskers forward (+X); negative sweeps back toward cheeks!
            let wRot = simd_quatf(angle: sideSign * wAmt * 0.38, axis: SIMD3<Float>(0, 1, 0))
            setBone(wname, pos: wPos, rot: headRot * wRot)
        }

        // Hardware-Skinned Eyes (`eye_l`, `eye_r`): crisp vertical blink/squint/wide + subtle gaze tracking (M10–M13)!
        let blinkL = Float(bs["eye_blink_l"] ?? 0.0)
        let blinkR = Float(bs["eye_blink_r"] ?? 0.0)
        let squint = Float(bs["eye_squint"] ?? 0.0)
        let happy = Float(bs["eye_happy_l"] ?? 0.0)
        let wide = Float(bs["eye_wide"] ?? 0.0)
        let eyePitch = Float(rig.eye_rot.count > 0 ? rig.eye_rot[0] : 0.0)
        let eyeYaw = Float(rig.eye_rot.count > 1 ? rig.eye_rot[1] : 0.0)
        let eyeLookQ = simd_quatf(angle: eyeYaw * 0.14, axis: SIMD3<Float>(0, 1, 0))
            * simd_quatf(angle: -eyePitch * 0.12, axis: SIMD3<Float>(0, 0, 1))

        // Section 10 Eyelid Blending Rule: min(1, blink + 0.5*happy + 0.5*squint); blink > 0.10 zeroes eye_wide!
        for (ename, bVal) in [("eye_l", blinkL), ("eye_r", blinkR)] {
            let rEye = restPos(ename)
            let effWide: Float = (bVal > 0.10) ? 0.0 : wide
            let closeAmt = simd_clamp(bVal + 0.50 * happy + 0.50 * squint, 0.0, 0.94)
            let eyeScaleY = simd_clamp((1.0 - closeAmt * 0.88) * (1.0 + effWide * 0.08), 0.10, 1.10)
            let eyePos = headPos + headRot.act(rEye - rHead)
            setBone(ename, pos: eyePos, rot: headRot * eyeLookQ, scale: SIMD3<Float>(1.0, eyeScaleY, 1.0))
        }
        for (en, _) in tripoEyeNodes {
            en.simdTransform = matrix_identity_float4x4
            en.opacity = 1.0
        }

        // ====================================================================
        // 3. All 4 True Digitigrade IK Legs (`fl`, `fr`, `bl`, `br`: 4 exact IK joints each!)
        //    Grounded paws plant flat on the surface; raised arms use twist-free propagation!
        // ====================================================================
        let pawContacts = pose.contacts ?? [true, true, true, true]
        let legOrder = ["fl": 0, "fr": 1, "bl": 2, "br": 3]
        let identQ = simd_quatf(ix: 0, iy: 0, iz: 0, r: 1)

        for (lname, pts) in rig.legs {
            guard pts.count == 4 else { continue }
            let jNames = ["\(lname)_upper", "\(lname)_knee", "\(lname)_hock", "\(lname)_paw"]
            let restPts = jNames.map { restPos($0) }
            let liveJ = (0..<4).map { v3(pts[$0], fallback: restPts[$0]) }
            let isFront = lname.hasPrefix("f")
            let anchorQ = isFront ? spineQuats[5] : spineQuats[0]
            let contactIdx = legOrder[lname] ?? 0
            let isGroundedPaw = (contactIdx < pawContacts.count) ? pawContacts[contactIdx] : false

            // Propagate segment orientations cleanly down the limb chain (eliminates helical twist on raised paws!)
            var prevQ = identQ
            for k in 0..<4 {
                let rVec = (k < 3) ? (restPts[k + 1] - restPts[k]) : (restPts[3] - restPts[2])
                let lVec = (k < 3) ? (liveJ[k + 1] - liveJ[k]) : (liveJ[3] - liveJ[2])
                let segQ: simd_quatf
                if k == 0 {
                    segQ = shortestArcQuat(from: rVec, to: lVec)
                    prevQ = segQ
                } else if k < 3 {
                    let prevRestDir = prevQ.act(rVec)
                    segQ = shortestArcQuat(from: prevRestDir, to: lVec) * prevQ
                    prevQ = segQ
                } else {
                    // Plant grounded paw pads flat against the shelf surface; let raised/aerial paws follow wrist smoothly!
                    let rawPawQ = shortestArcQuat(from: prevQ.act(rVec), to: lVec) * prevQ
                    segQ = isGroundedPaw ? simd_slerp(rawPawQ, identQ, 0.72) : rawPawQ
                }
                // Gently inherit body spine torsion at the top socket so leg-to-torso seam flows like silk!
                let q = (k == 0) ? simd_slerp(segQ, anchorQ, 0.22) : segQ
                setBone(jNames[k], pos: liveJ[k], rot: q)
            }
        }

        // ====================================================================
        // 4. Lush 14-Bone Parallel-Transport Twist-Free Fox Tail (`tail_01..14`)
        //    Propagates local orientation smoothly from pelvis -> tip (ZERO twist flips or jitter!)
        // ====================================================================
        let puffTail = Float(bs["fur_puff_tail"] ?? 0.25)
        let nTail = min(14, rig.tail.count)
        if nTail >= 2 {
            var liveTail: [SIMD3<Float>] = []
            for i in 0..<nTail {
                let bname = String(format: "tail_%02d", i + 1)
                liveTail.append(v3(rig.tail[i], fallback: restPos(bname)))
            }

            let tScale = 1.0 + 0.18 * max(0.0, puffTail - 0.25)
            var curQ = spineQuats[0]
            for i in 0..<nTail {
                let bname = String(format: "tail_%02d", i + 1)
                let rCur = restPos(bname)
                let rNext = restPos(String(format: "tail_%02d", min(14, i + 2)))
                let rPrev = restPos(String(format: "tail_%02d", max(1, i)))
                let rVec = (i < nTail - 1) ? (rNext - rCur) : (rCur - rPrev)
                let lVec = (i < nTail - 1) ? (liveTail[i + 1] - liveTail[i]) : (liveTail[i] - liveTail[max(0, i - 1)])
                // Parallel transport: rotate from curQ's predicted direction to actual live direction!
                let predVec = curQ.act(rVec)
                let stepQ = shortestArcQuat(from: predVec, to: lVec)
                curQ = simd_normalize(stepQ * curQ)
                let tipFrac = Float(i) / Float(max(1, nTail - 1))
                let sc = 1.0 + (tScale - 1.0) * tipFrac
                setBone(bname, pos: liveTail[i], rot: curQ, scale: SIMD3<Float>(sc, sc, sc))
            }
        }
    }
}
