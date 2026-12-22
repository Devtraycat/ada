import Foundation
import Network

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
    let root: [Double]
    let body_rot: [Double]
    let spine: [[Double]]
    let spine_rolls: [Double]
    let neck: [[Double]]
    let head_rot: [Double]
    let eye_rot: [Double]
    let ear_l: [Double]
    let ear_r: [Double]
    let jaw: Double
    let tongue: Double
    let legs: [String: [[Double]]]
    let tail: [[Double]]
    let blendshapes: [String: Double]
    let loaf: Double
    let posture_id: String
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
    let debug: AdaDebugState?
}

struct TelemetryPacket: Encodable {
    let screen: [Double]
    let cursor: [Double]
    let grab: Bool
    let sck_active: Bool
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

    var onPose: ((AdaPose) -> Void)?
    var onConnectionState: ((Bool) -> Void)?

    init(host: String = "127.0.0.1", port: UInt16 = 47291) {
        self.host = NWEndpoint.Host(host)
        self.port = NWEndpoint.Port(rawValue: port)!
    }

    func start() {
        queue.async { [weak self] in
            self?.connect()
        }
    }

    private func connect() {
        conn?.cancel()
        readBuffer.removeAll(keepingCapacity: true)

        let params = NWParameters.tcp
        if let tcp = params.defaultProtocolStack.transportProtocol as? NWProtocolTCP.Options {
            tcp.noDelay = true
        }
        let connection = NWConnection(host: host, port: port, using: params)
        self.conn = connection

        connection.stateUpdateHandler = { [weak self] state in
            guard let self else { return }
            switch state {
            case .ready:
                self.isConnected = true
                DispatchQueue.main.async { self.onConnectionState?(true) }
                self.receiveLoop(connection)
            case .failed, .cancelled:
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
        queue.asyncAfter(deadline: .now() + 1.0) { [weak self] in
            guard let self, !self.isConnected else { return }
            self.connect()
        }
    }

    private func receiveLoop(_ connection: NWConnection) {
        connection.receive(minimumIncompleteLength: 1, maximumLength: 65536) { [weak self] data, _, isComplete, error in
            guard let self else { return }
            if let data, !data.isEmpty {
                self.readBuffer.append(data)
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
        while let idx = readBuffer.firstIndex(of: newline) {
            let lineData = readBuffer.subdata(in: 0..<idx)
            readBuffer.removeSubrange(0...idx)
            if lineData.isEmpty { continue }
            if let pose = try? decoder.decode(AdaPose.self, from: lineData) {
                DispatchQueue.main.async { [weak self] in
                    self?.onPose?(pose)
                }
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
