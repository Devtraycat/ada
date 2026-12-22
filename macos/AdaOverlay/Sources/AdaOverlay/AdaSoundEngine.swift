import AVFoundation
import Foundation

/// Ada v0.9.0 Native Procedural Fox-Kitten Sound Engine (`AVAudioEngine`, 44.1 kHz, zero external audio assets!).
///
/// Synthesizes warm, expressive, non-intrusive animal vocalizations & foley inspired by
/// real foxes (including Minecraft fox-style hurt yelps & playful chirps!) and kittens:
///   - `hurt_yelp`   : Descending nasal fox damage/bump squeak-yelp (wall bump, hard fall, startle!)
///   - `chirp_play`  : Playful fox yip-chirp (pounce, bat cursor, arrival!)
///   - `alert_trill` : Curious feline-fox "mrrp?" trill (sound look, user call!)
///   - `scruff_eep`  : Tiny surprised "eep!" when picked up by the scruff
///   - `yawn`        : Sleepy breathy squeaky yawn
///   - `purr`        : Warm cozy 26 Hz feline purr rumble
///   - `sniff`       : Tiny double nose sniff
///   - `paw_step`    : Subtle dainty toe-bean footstep tap
///   - `land_thump`  : Soft cushioned landing thump
///   - `wall_kick`   : Crisp agile claw-tap & parkour pop
///   - `shake`       : Soft fur-shake flutter
final class AdaSoundEngine {
    private let engine = AVAudioEngine()
    private let mixer = AVAudioMixerNode()
    private var players: [AVAudioPlayerNode] = []
    private var nextPlayerIdx = 0
    private let format: AVAudioFormat
    private var started = false
    private let sr: Double = 44100.0

    var isMuted: Bool = false {
        didSet {
            mixer.outputVolume = isMuted ? 0.0 : masterVolume
        }
    }
    var masterVolume: Float = 0.52 {
        didSet {
            if !isMuted {
                mixer.outputVolume = masterVolume
            }
        }
    }

    init() {
        format = AVAudioFormat(standardFormatWithSampleRate: 44100.0, channels: 1)!
        engine.attach(mixer)
        engine.connect(mixer, to: engine.mainMixerNode, format: format)
        mixer.outputVolume = masterVolume

        // Pool of 6 lightweight player nodes for polyphonic footsteps + vocal overlaps
        for _ in 0..<6 {
            let p = AVAudioPlayerNode()
            engine.attach(p)
            engine.connect(p, to: mixer, format: format)
            players.append(p)
        }
        NotificationCenter.default.addObserver(
            forName: .AVAudioEngineConfigurationChange,
            object: engine,
            queue: .main
        ) { [weak self] _ in
            self?.started = false
        }
        startEngineIfNeeded()
    }

    private func startEngineIfNeeded() {
        if started && engine.isRunning { return }
        do {
            try engine.start()
            started = engine.isRunning
        } catch {
            started = false
        }
    }

    func play(name: String, intensity: Float = 0.7) {
        guard !isMuted else { return }
        startEngineIfNeeded()
        guard started, engine.isRunning, !players.isEmpty else { return }

        let amp = max(0.08, min(1.0, intensity))
        // Subtle organic pitch jitter (±6%) so no two vocalizations ever sound robotic!
        let pitchJitter = Double.random(in: 0.94...1.06)

        let buf: AVAudioPCMBuffer?
        switch name {
        case "hurt_yelp":
            buf = makeFoxHurtYelp(amp: amp * 0.72, pitchMul: pitchJitter)
        case "chirp_play":
            buf = makeFoxChirpPlay(amp: amp * 0.56, pitchMul: pitchJitter)
        case "alert_trill":
            buf = makeAlertTrill(amp: amp * 0.52, pitchMul: pitchJitter)
        case "scruff_eep":
            buf = makeScruffEep(amp: amp * 0.58, pitchMul: pitchJitter)
        case "yawn":
            buf = makeFoxYawn(amp: amp * 0.45, pitchMul: pitchJitter)
        case "purr":
            buf = makeKittenPurr(amp: amp * 0.40)
        case "sniff":
            buf = makeSniff(amp: amp * 0.36)
        case "paw_step":
            buf = makePawStep(amp: amp * 0.24, pitchMul: Double.random(in: 0.88...1.15))
        case "land_thump":
            buf = makeLandThump(amp: amp * 0.52)
        case "wall_kick":
            buf = makeWallKick(amp: amp * 0.48, pitchMul: pitchJitter)
        case "shake":
            buf = makeShakeFluff(amp: amp * 0.36)
        default:
            buf = nil
        }

        guard let buffer = buf else { return }
        let player = players[nextPlayerIdx]
        nextPlayerIdx = (nextPlayerIdx + 1) % players.count
        if player.isPlaying {
            player.stop()
        }
        player.scheduleBuffer(buffer, at: nil, options: [], completionHandler: nil)
        player.play()
    }

    // MARK: - Procedural Organic Vocal & Foley Synthesizers (44.1 kHz Mono PCM)

    private func allocBuffer(duration: Double) -> (AVAudioPCMBuffer, UnsafeMutablePointer<Float>, Int)? {
        let count = max(64, Int(duration * sr))
        guard let buf = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(count)),
              let ch = buf.floatChannelData?[0] else { return nil }
        buf.frameLength = AVAudioFrameCount(count)
        return (buf, ch, count)
    }

    /// Iconic Minecraft-fox-inspired damage/bump yelp: sharp descending nasal squeak-yelp with warm vocal formant!
    private func makeFoxHurtYelp(amp: Float, pitchMul: Double) -> AVAudioPCMBuffer? {
        let dur = 0.175
        guard let (buf, ch, n) = allocBuffer(duration: dur) else { return nil }
        var phase1 = 0.0
        var phase2 = 0.0
        var lp = 0.0
        for i in 0..<n {
            let t = Double(i) / sr
            let u = t / dur
            // Fast 7ms attack, sharp expressive yelp contour
            let env = min(1.0, t / 0.007) * pow(max(0.0, 1.0 - u), 1.55)
            // Classic fox hurt pitch bend: starts bright ~1520Hz, dips swiftly to ~690Hz with slight nasal vibrato!
            let f0 = (1520.0 * pow(0.46, pow(u, 0.78)) + 32.0 * sin(2.0 * .pi * 38.0 * t)) * pitchMul
            phase1 += 2.0 * .pi * f0 / sr
            phase2 += 2.0 * .pi * (f0 * 2.0) / sr
            // Soft vocal-fold blend (fundamental + 2nd + soft 3rd nasal formant + subtle breathy transient)
            let voice = 0.62 * sin(phase1) + 0.28 * sin(phase2) + 0.14 * sin(phase1 * 3.0)
            let noise = Double.random(in: -1.0...1.0) * 0.12 * exp(-u * 6.0)
            let raw = (voice + noise) * env
            // Gentle 1-pole warmth smoothing
            lp = lp + 0.42 * (raw - lp)
            ch[i] = Float(lp) * amp
        }
        return buf
    }

    /// Playful fox yip-chirp (pounce, play, arrival!)
    private func makeFoxChirpPlay(amp: Float, pitchMul: Double) -> AVAudioPCMBuffer? {
        let dur = 0.145
        guard let (buf, ch, n) = allocBuffer(duration: dur) else { return nil }
        var phase = 0.0
        for i in 0..<n {
            let t = Double(i) / sr
            let u = t / dur
            let env = sin(.pi * pow(u, 0.75)) * exp(-u * 1.2)
            // Cheerful rising-then-lilting arc: 820Hz -> 1540Hz -> 1080Hz
            let f0 = (820.0 + 720.0 * sin(.pi * min(1.0, u * 1.15))) * pitchMul
            phase += 2.0 * .pi * f0 / sr
            let sig = (0.72 * sin(phase) + 0.22 * sin(phase * 2.0) + 0.08 * sin(phase * 3.0)) * env
            ch[i] = Float(sig) * amp
        }
        return buf
    }

    /// Curious feline-fox "mrrp?" rising trill!
    private func makeAlertTrill(amp: Float, pitchMul: Double) -> AVAudioPCMBuffer? {
        let dur = 0.18
        guard let (buf, ch, n) = allocBuffer(duration: dur) else { return nil }
        var phase = 0.0
        for i in 0..<n {
            let t = Double(i) / sr
            let u = t / dur
            let env = min(1.0, t / 0.014) * pow(max(0.0, 1.0 - u), 0.9)
            let trill = 0.72 + 0.28 * sin(2.0 * .pi * 29.0 * t)
            let f0 = (560.0 + 620.0 * pow(u, 1.15)) * pitchMul
            phase += 2.0 * .pi * f0 / sr
            let sig = (0.76 * sin(phase) + 0.20 * sin(phase * 2.0)) * env * trill
            ch[i] = Float(sig) * amp
        }
        return buf
    }

    /// Tiny surprised "eep!" when picked up by the scruff!
    private func makeScruffEep(amp: Float, pitchMul: Double) -> AVAudioPCMBuffer? {
        let dur = 0.115
        guard let (buf, ch, n) = allocBuffer(duration: dur) else { return nil }
        var phase = 0.0
        for i in 0..<n {
            let t = Double(i) / sr
            let u = t / dur
            let env = min(1.0, t / 0.008) * pow(max(0.0, 1.0 - u), 1.4)
            let f0 = (880.0 + 680.0 * pow(u, 0.7)) * pitchMul
            phase += 2.0 * .pi * f0 / sr
            let sig = (0.70 * sin(phase) + 0.24 * sin(phase * 2.0) + 0.08 * sin(phase * 3.0)) * env
            ch[i] = Float(sig) * amp
        }
        return buf
    }

    /// Cute sleepy squeaky fox yawn
    private func makeFoxYawn(amp: Float, pitchMul: Double) -> AVAudioPCMBuffer? {
        let dur = 0.44
        guard let (buf, ch, n) = allocBuffer(duration: dur) else { return nil }
        var phase = 0.0
        var lp = 0.0
        for i in 0..<n {
            let t = Double(i) / sr
            let u = t / dur
            let env = sin(.pi * u) * pow(max(0.0, 1.0 - u * 0.45), 1.1)
            let f0 = (1040.0 * (1.0 - 0.52 * u)) * pitchMul
            phase += 2.0 * .pi * f0 / sr
            let breath = Double.random(in: -1.0...1.0) * 0.16
            let raw = (0.65 * sin(phase) + 0.18 * sin(phase * 2.0) + breath) * env
            lp = lp + 0.22 * (raw - lp)
            ch[i] = Float(lp) * amp
        }
        return buf
    }

    /// Warm cozy 26 Hz feline purr rumble
    private func makeKittenPurr(amp: Float) -> AVAudioPCMBuffer? {
        let dur = 0.72
        guard let (buf, ch, n) = allocBuffer(duration: dur) else { return nil }
        var lp = 0.0
        for i in 0..<n {
            let t = Double(i) / sr
            let u = t / dur
            let env = sin(.pi * u)
            let pulse = 0.45 + 0.55 * max(0.0, sin(2.0 * .pi * 26.0 * t))
            let base = 0.55 * sin(2.0 * .pi * 92.0 * t) + 0.30 * sin(2.0 * .pi * 184.0 * t) + 0.25 * Double.random(in: -1.0...1.0)
            let raw = base * pulse * env
            lp = lp + 0.09 * (raw - lp)
            ch[i] = Float(lp) * amp
        }
        return buf
    }

    /// Tiny double nose sniff
    private func makeSniff(amp: Float) -> AVAudioPCMBuffer? {
        let dur = 0.18
        guard let (buf, ch, n) = allocBuffer(duration: dur) else { return nil }
        var prev = 0.0
        var lp = 0.0
        for i in 0..<n {
            let t = Double(i) / sr
            let p1 = (t < 0.055) ? sin(.pi * (t / 0.055)) : 0.0
            let p2 = (t > 0.095 && t < 0.155) ? sin(.pi * ((t - 0.095) / 0.060)) : 0.0
            let env = p1 + 0.85 * p2
            let w = Double.random(in: -1.0...1.0)
            let hp = w - prev * 0.82
            prev = w
            lp = lp + 0.38 * (hp - lp)
            ch[i] = Float(lp * env) * amp
        }
        return buf
    }

    /// Subtle soft toe-bean footstep tap
    private func makePawStep(amp: Float, pitchMul: Double) -> AVAudioPCMBuffer? {
        let dur = 0.036
        guard let (buf, ch, n) = allocBuffer(duration: dur) else { return nil }
        var phase = 0.0
        for i in 0..<n {
            let t = Double(i) / sr
            let u = t / dur
            let env = min(1.0, t / 0.003) * exp(-u * 6.5)
            let f0 = (195.0 - 120.0 * u) * pitchMul
            phase += 2.0 * .pi * f0 / sr
            let tap = 0.78 * sin(phase) + 0.22 * Double.random(in: -1.0...1.0) * exp(-u * 12.0)
            ch[i] = Float(tap * env) * amp
        }
        return buf
    }

    /// Cushioned landing thump
    private func makeLandThump(amp: Float) -> AVAudioPCMBuffer? {
        let dur = 0.095
        guard let (buf, ch, n) = allocBuffer(duration: dur) else { return nil }
        var phase = 0.0
        for i in 0..<n {
            let t = Double(i) / sr
            let u = t / dur
            let env = min(1.0, t / 0.005) * exp(-u * 5.2)
            let f0 = 155.0 - 105.0 * pow(u, 0.7)
            phase += 2.0 * .pi * f0 / sr
            let sig = (0.85 * sin(phase) + 0.15 * Double.random(in: -1.0...1.0) * exp(-u * 9.0)) * env
            ch[i] = Float(sig) * amp
        }
        return buf
    }

    /// Agile parkour wall-kick claw tap + spring pop
    private func makeWallKick(amp: Float, pitchMul: Double) -> AVAudioPCMBuffer? {
        let dur = 0.095
        guard let (buf, ch, n) = allocBuffer(duration: dur) else { return nil }
        var phase = 0.0
        var prev = 0.0
        for i in 0..<n {
            let t = Double(i) / sr
            let u = t / dur
            let env = min(1.0, t / 0.004) * exp(-u * 4.8)
            let f0 = (260.0 + 380.0 * u) * pitchMul
            phase += 2.0 * .pi * f0 / sr
            let w = Double.random(in: -1.0...1.0)
            let scratch = (w - prev * 0.85) * exp(-u * 10.0) * 0.45
            prev = w
            ch[i] = Float((0.58 * sin(phase) + scratch) * env) * amp
        }
        return buf
    }

    /// Soft fur-shake flutter
    private func makeShakeFluff(amp: Float) -> AVAudioPCMBuffer? {
        let dur = 0.36
        guard let (buf, ch, n) = allocBuffer(duration: dur) else { return nil }
        var lp = 0.0
        for i in 0..<n {
            let t = Double(i) / sr
            let u = t / dur
            let env = sin(.pi * u) * (0.45 + 0.55 * abs(sin(2.0 * .pi * 14.0 * t)))
            let raw = Double.random(in: -1.0...1.0) * env
            lp = lp + 0.20 * (raw - lp)
            ch[i] = Float(lp) * amp
        }
        return buf
    }
}
