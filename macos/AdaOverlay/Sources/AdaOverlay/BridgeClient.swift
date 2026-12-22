import Foundation
import Network
import QuartzCore

struct SimLedgeDebug: Decodable {
    let id: Int
    let x1: Double
    let x2: Double
    let z: Double
    let vx: Double
    let vz: Double
    let kind: String
    let solid: Bool
}

struct SimWallDebug: Decodable {
    let id: Int
    let x: Double
    let z1: Double
    let z2: Double
    let kind: String
}

struct AdaDebugState: Decodable {
    let sim_ledges: [SimLedgeDebug]
    let sim_walls: [SimWallDebug]?
    let down_pts: [[Double]]
    let up_pts: [[Double]]
    let corner_pts: [[Double]]
    let plan_pts: [[Double]]?
    let goal: [Double]
    let final_target: [Double]
    let min_paw_z: Double
    let min_all_z: Double
    let px: Double
    let pz: Double
    let pitch: Double
    let vx: Double
    let vz: Double
    let cmd_vx: Double
    let drop_through: Bool
    let skill_name: String
    let obs_min: Double
    let obs_max: Double
    let act_norm: Double
    let act_max: Double
    let sck_active: Bool?
    let version: String?
}

struct AdaRig3D: Decodable {
    let coord_space: String?
    let root: [Double]
    let body_rot: [Double]
    let roll_pivot_y: Double?
    let spine: [[Double]]
    let spine_rolls: [Double]
    let neck: [[Double]]
    let head_rot: [Double]
    let eye_rot: [Double]
    let ear_l: [Double]
    let ear_r: [Double]
    let whisker_l: [Double]?
    let whisker_r: [Double]?
    let jaw: Double
    let tongue: Double
    let legs: [String: [[Double]]]
    let tail: [[Double]]
    let blendshapes: [String: Double]
    let loaf: Double
    let posture_id: String
}

struct AdaSfxEvent: Decodable {
    let name: String
    let vol: Double
}

struct AdaPose: Decodable {
    let bodies: [String: [Double]]
    let sites: [String: [Double]]
    let rig3d: AdaRig3D?
    let facing: Double
    let view_yaw: Double?
    let head_tilt: Double?
    let skill_id: Int?
    let pounce_stage: Int?
    let clamber: Bool?
    let wall_kick: Bool?
    let wall_kick_side: Double?
    let surface_z: Double?
    let h_above: Double?
    let vz: Double?
    let vx: Double?
    let land_impact: Double?
    let look: [Double]
    let ppm: Double
    let expression: String
    let ear_mode: String?
    let micro_anim: String?
    let micro_phase: Double?
    let blink: Double
    let state: String
    let grabbed: Bool
    let affection: Double?
    let contacts: [Bool]?
    let sfx: [AdaSfxEvent]?
    let debug: AdaDebugState?
}

struct TelemetryPacket: Encodable {
    let screen: [Double]
    let cursor: [Double]
    let grab: Bool
    let sck_active: Bool
    let call_target: [Double]?
    let click_pos: [Double]?
    let tap_ada: Bool?
    let scroll_y: Double?
    let space_enter: Double?
    let ledges: [DesktopLedgePayload]
    let walls: [DesktopWallPayload]
}

final class BridgeClient {
    private let host: NWEndpoint.Host
    private let port: NWEndpoint.Port
    private let queue = DispatchQueue(label: "ada.bridge.queue", qos: .userInteractive)
    private var conn: NWConnection?
    private var readBuffer = Data()
    private var isConnected = false
    private var reconnectScheduled = false
    private var lastPoseTime: CFTimeInterval = 0
    private var watchdog: DispatchSourceTimer?
    private var mainDispatchInFlight = false
    private var pendingPose: AdaPose?
    private var pendingSfx: [AdaSfxEvent] = []
    private let poseLock = NSLock()

    var onPose: ((AdaPose) -> Void)?
    var onConnectionState: ((Bool) -> Void)?

    init(host: String = "127.0.0.1", port: UInt16 = 47291) {
        self.host = NWEndpoint.Host(host)
        self.port = NWEndpoint.Port(rawValue: port)!
    }

    func start() {
        queue.async { [weak self] in
            self?.startWatchdog()
            self?.connect()
        }
    }

    private func startWatchdog() {
        watchdog?.cancel()
        let timer = DispatchSource.makeTimerSource(queue: queue)
        timer.schedule(deadline: .now() + 2.0, repeating: 1.5)
        timer.setEventHandler { [weak self] in
            guard let self else { return }
            let now = CACurrentMediaTime()
            // Auto-recover if TCP socket silently stalled or server restarted (zero forever freezes!)
            if self.isConnected && self.lastPoseTime > 0 && (now - self.lastPoseTime) > 2.8 {
                self.isConnected = false
                DispatchQueue.main.async { self.onConnectionState?(false) }
                self.connect()
            } else if !self.isConnected && !self.reconnectScheduled {
                self.connect()
            }
        }
        timer.resume()
        watchdog = timer
    }

    private func connect() {
        reconnectScheduled = false
        conn?.stateUpdateHandler = nil
        conn?.cancel()
        readBuffer.removeAll(keepingCapacity: true)

        let params = NWParameters.tcp
        if let tcp = params.defaultProtocolStack.transportProtocol as? NWProtocolTCP.Options {
            tcp.noDelay = true
        }
        let connection = NWConnection(host: host, port: port, using: params)
        self.conn = connection

        connection.stateUpdateHandler = { [weak self] state in
            guard let self, self.conn === connection else { return }
            switch state {
            case .ready:
                self.isConnected = true
                self.lastPoseTime = CACurrentMediaTime()
                DispatchQueue.main.async { self.onConnectionState?(true) }
                self.receiveLoop(connection)
            case .waiting, .failed, .cancelled:
                self.isConnected = false
                DispatchQueue.main.async { self.onConnectionState?(false) }
                self.scheduleReconnect()
            default:
                break
            }
        }
        connection.start(queue: queue)
    }

    private func scheduleReconnect() {
        guard !reconnectScheduled else { return }
        reconnectScheduled = true
        queue.asyncAfter(deadline: .now() + 0.8) { [weak self] in
            guard let self else { return }
            self.reconnectScheduled = false
            if !self.isConnected {
                self.connect()
            }
        }
    }

    private func receiveLoop(_ connection: NWConnection) {
        connection.receive(minimumIncompleteLength: 1, maximumLength: 65536) { [weak self] data, _, isComplete, error in
            guard let self, self.conn === connection else { return }
            if let data, !data.isEmpty {
                self.readBuffer.append(data)
                if self.readBuffer.count > 524_288 {
                    self.readBuffer.removeFirst(self.readBuffer.count - 65_536)
                }
                self.drainLines()
            }
            if isComplete || error != nil {
                self.isConnected = false
                DispatchQueue.main.async { self.onConnectionState?(false) }
                self.scheduleReconnect()
                return
            }
            self.receiveLoop(connection)
        }
    }

    private func drainLines() {
        let newline = UInt8(0x0A)
        let decoder = JSONDecoder()
        var latestPose: AdaPose?
        var mergedSfx: [AdaSfxEvent] = []

        while let idx = readBuffer.firstIndex(of: newline) {
            let lineData = readBuffer.subdata(in: 0..<idx)
            readBuffer.removeSubrange(0...idx)
            if lineData.isEmpty { continue }
            if let pose = try? decoder.decode(AdaPose.self, from: lineData) {
                latestPose = pose
                if let sfx = pose.sfx, !sfx.isEmpty {
                    mergedSfx.append(contentsOf: sfx)
                }
            }
        }

        guard let latest = latestPose else { return }
        lastPoseTime = CACurrentMediaTime()

        // Coalesce onto main thread so main queue NEVER backs up or freezes even under heavy load!
        var shouldDispatch = false
        poseLock.lock()
        pendingPose = latest
        if !mergedSfx.isEmpty {
            pendingSfx.append(contentsOf: mergedSfx)
        }
        if !mainDispatchInFlight {
            mainDispatchInFlight = true
            shouldDispatch = true
        }
        poseLock.unlock()

        if shouldDispatch {
            DispatchQueue.main.async { [weak self] in
                guard let self else { return }
                self.poseLock.lock()
                let poseOut = self.pendingPose
                let sfxOut = self.pendingSfx
                self.pendingPose = nil
                self.pendingSfx.removeAll(keepingCapacity: true)
                self.mainDispatchInFlight = false
                self.poseLock.unlock()
                guard var p = poseOut else { return }
                if !sfxOut.isEmpty {
                    p = AdaPose(
                        bodies: p.bodies, sites: p.sites, rig3d: p.rig3d,
                        facing: p.facing, view_yaw: p.view_yaw, head_tilt: p.head_tilt,
                        skill_id: p.skill_id, pounce_stage: p.pounce_stage, clamber: p.clamber,
                        wall_kick: p.wall_kick, wall_kick_side: p.wall_kick_side,
                        surface_z: p.surface_z, h_above: p.h_above, vz: p.vz, vx: p.vx,
                        land_impact: p.land_impact, look: p.look, ppm: p.ppm,
                        expression: p.expression, ear_mode: p.ear_mode, micro_anim: p.micro_anim,
                        micro_phase: p.micro_phase, blink: p.blink, state: p.state,
                        grabbed: p.grabbed, affection: p.affection, contacts: p.contacts,
                        sfx: sfxOut, debug: p.debug
                    )
                }
                self.onPose?(p)
            }
        }
    }

    func send(_ packet: TelemetryPacket) {
        queue.async { [weak self] in
            guard let self, self.isConnected, let conn = self.conn else { return }
            guard var data = try? JSONEncoder().encode(packet) else { return }
            data.append(0x0A)
            conn.send(content: data, completion: .contentProcessed { _ in })
        }
    }
}
