import AppKit
import ApplicationServices
import CoreGraphics
import Foundation

final class AdaAppDelegate: NSObject, NSApplicationDelegate {
    private var window: NSWindow!
    private var scene3DView: AdaScene3DView!
    private var rendererView: AdaRendererView!
    private var statusItem: NSStatusItem!
    private var statusMenuItem: NSMenuItem!
    private var visualMenuItem: NSMenuItem!
    private var axMenuItem: NSMenuItem!
    private var pinSpacesMenuItem: NSMenuItem!
    private var launchAtLoginMenuItem: NSMenuItem!
    private var rendererMenuItem: NSMenuItem!
    private var soundMenuItem: NSMenuItem!
    private let tracker = WindowTracker()
    private let bridge = BridgeClient()
    private let soundEngine = AdaSoundEngine()
    private var telemetryTimer: Timer?
    private var isGrabbing = false
    private var isHiddenByUser = false
    private var followSpaces = true
    private var pinToAllSpaces = false
    private var use3DRenderer = true
    private var pendingCallTarget: [Double]? = nil
    private var pendingClickPos: [Double]? = nil
    private var pendingTapAda = false
    private var pendingScrollY: Double = 0.0
    private var pendingSpaceEnter: Double? = nil
    private var followSpacesMenuItem: NSMenuItem!
    private var knownSpaceOrder: [String] = []
    private var currentSpaceIdx: Int = 0
    private var lastSpaceEnterTime: CFTimeInterval = 0.0
    private var appNapActivity: NSObjectProtocol?

    func applicationDidFinishLaunching(_ notification: Notification) {
        // Prevent macOS App Nap from suspending our 60 Hz overlay timers & TCP socket!
        appNapActivity = ProcessInfo.processInfo.beginActivity(
            options: [.userInitiatedAllowingIdleSystemSleep, .latencyCritical],
            reason: "Ada 60 Hz Live Desktop Pet Animation"
        )
        guard let screen = NSScreen.main else { return }
        let frame = screen.frame

        use3DRenderer = !CommandLine.arguments.contains("--2d")

        window = NSWindow(
            contentRect: frame,
            styleMask: [.borderless],
            backing: .buffered,
            defer: false
        )
        window.isOpaque = false
        window.backgroundColor = .clear
        window.hasShadow = false
        window.level = .floating
        // Naturally anchored to Ada's macOS Space (NO cross-Space teleportation!)
        window.collectionBehavior = [.ignoresCycle]
        window.ignoresMouseEvents = true

        // Container view hosting transparent 3D SceneKit view + crisp 2D Debug HUD / Sparkle / Hit overlay!
        let container = NSView(frame: CGRect(origin: .zero, size: frame.size))
        container.wantsLayer = true
        container.layer?.backgroundColor = NSColor.clear.cgColor

        // Resolve auto-rigged 45-bone Tripo3D bundle (bundled Ada.app Resources first, then CWD!)
        let cwdURL = URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
        let exeResURL = Bundle.main.executableURL?
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("Resources")
        let resourceRoot = [Bundle.main.resourceURL, exeResURL, cwdURL]
            .compactMap { $0 }
            .first { FileManager.default.fileExists(atPath: $0.appendingPathComponent("assets/ada_tripo_rigged/rig_manifest.json").path) }
            ?? cwdURL
        let tripoURL = resourceRoot.appendingPathComponent("assets/ada_tripo_rigged")
        let defaultModelURL = resourceRoot.appendingPathComponent("assets/ada_fox_kitten.usdz")
        scene3DView = AdaScene3DView(frame: container.bounds, tripoBundleURL: tripoURL, usdzURL: defaultModelURL)
        scene3DView.autoresizingMask = [.width, .height]
        scene3DView.isHidden = !use3DRenderer
        container.addSubview(scene3DView)

        rendererView = AdaRendererView(frame: container.bounds)
        rendererView.autoresizingMask = [.width, .height]
        rendererView.showDebugOverlay = CommandLine.arguments.contains("--debug")
        rendererView.suppress2DCharacter = use3DRenderer
        rendererView.onGrabChanged = { [weak self] grabbing in
            self?.isGrabbing = grabbing
        }
        rendererView.onTapAda = { [weak self] in
            self?.pendingTapAda = true
        }
        container.addSubview(rendererView)

        window.contentView = container
        window.orderFrontRegardless()

        setupMenuBar()
        setupMouseMonitors()
        setupSpaceObserver()

        bridge.onPose = { [weak self] pose in
            guard let self else { return }
            self.rendererView.pushPose(pose)
            if self.use3DRenderer {
                self.scene3DView.applyPose(pose, viewSize: self.window.frame.size)
            }
            if let sfxEvents = pose.sfx {
                for ev in sfxEvents {
                    self.soundEngine.play(name: ev.name, intensity: Float(ev.vol))
                }
            }
            self.updateClickThrough()
        }
        bridge.onConnectionState = { [weak self] connected in
            guard let self else { return }
            let mode = self.use3DRenderer ? self.scene3DView.activeModelLabel : "2D Vector"
            self.statusMenuItem.title = connected
                ? "Ada v1.0.3-hardened | \(mode) (60 Hz)"
                : "Ada v1.0.3-hardened | Waiting for server..."
        }
        bridge.start()

        telemetryTimer = Timer.scheduledTimer(withTimeInterval: 1.0 / 30.0, repeats: true) { [weak self] _ in
            self?.sendTelemetry()
        }
    }

    private func setupMenuBar() {
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        statusItem.button?.title = "Ada"

        let menu = NSMenu()
        statusMenuItem = NSMenuItem(title: "Ada v1.0.3-hardened | Connecting...", action: nil, keyEquivalent: "")
        menu.addItem(statusMenuItem)
        menu.addItem(NSMenuItem.separator())

        let callItem = NSMenuItem(title: "Call Ada to Cursor", action: #selector(callAdaToCursorAction), keyEquivalent: "")
        callItem.target = self
        menu.addItem(callItem)

        soundMenuItem = NSMenuItem(title: soundTitle(), action: #selector(toggleSoundAction), keyEquivalent: "")
        soundMenuItem.target = self
        menu.addItem(soundMenuItem)

        let toggleDebug = NSMenuItem(title: "Toggle Debug Mode (Catalog + Parkour HUD)", action: #selector(toggleDebugAction), keyEquivalent: "")
        toggleDebug.target = self
        menu.addItem(toggleDebug)

        rendererMenuItem = NSMenuItem(title: rendererTitle(), action: #selector(toggleRendererAction), keyEquivalent: "")
        rendererMenuItem.target = self
        menu.addItem(rendererMenuItem)

        followSpacesMenuItem = NSMenuItem(title: "Follow Across Spaces (Walk-In)", action: #selector(toggleFollowSpacesAction), keyEquivalent: "")
        followSpacesMenuItem.target = self
        followSpacesMenuItem.state = .on
        menu.addItem(followSpacesMenuItem)

        let summonItem = NSMenuItem(title: "Bring Ada to This Space", action: #selector(summonToCurrentSpaceAction), keyEquivalent: "")
        summonItem.target = self
        menu.addItem(summonItem)

        pinSpacesMenuItem = NSMenuItem(title: "Pin to All Spaces", action: #selector(togglePinSpacesAction), keyEquivalent: "")
        pinSpacesMenuItem.target = self
        pinSpacesMenuItem.state = .off
        menu.addItem(pinSpacesMenuItem)

        launchAtLoginMenuItem = NSMenuItem(title: "Launch at Login", action: #selector(toggleLaunchAtLoginAction), keyEquivalent: "")
        launchAtLoginMenuItem.target = self
        launchAtLoginMenuItem.state = isLaunchAtLoginEnabled() ? .on : .off
        menu.addItem(launchAtLoginMenuItem)

        menu.addItem(NSMenuItem.separator())

        visualMenuItem = NSMenuItem(title: visualScannerTitle(), action: #selector(requestScreenRecordingAction), keyEquivalent: "")
        visualMenuItem.target = self
        menu.addItem(visualMenuItem)

        axMenuItem = NSMenuItem(title: accessibilityTitle(), action: #selector(requestAccessibilityAction), keyEquivalent: "")
        axMenuItem.target = self
        menu.addItem(axMenuItem)

        let toggleVis = NSMenuItem(title: "Hide / Show Ada", action: #selector(toggleVisibilityAction), keyEquivalent: "")
        toggleVis.target = self
        menu.addItem(toggleVis)

        menu.addItem(NSMenuItem.separator())
        let quit = NSMenuItem(title: "Quit Ada", action: #selector(quitAction), keyEquivalent: "")
        quit.target = self
        menu.addItem(quit)

        statusItem.menu = menu
    }

    private func rendererTitle() -> String {
        use3DRenderer ? "Switch to 2D Vector Renderer" : "Switch to 3D Cel-Shaded Renderer"
    }

    private func soundTitle() -> String {
        soundEngine.isMuted ? "Unmute Fox-Kitten Sounds" : "Mute Fox-Kitten Sounds"
    }

    private func accessibilityTitle() -> String {
        AXIsProcessTrusted() ? "Accessibility Shelves: Active" : "Enable Accessibility Shelves..."
    }

    private func visualScannerTitle() -> String {
        tracker.isVisualScannerActive ? "Visual UI Levelizer: Active (SCK)" : "Enable Visual UI Levelizer (Screen Recording)..."
    }

    private func setupMouseMonitors() {
        NSEvent.addGlobalMonitorForEvents(matching: [.mouseMoved, .leftMouseDragged, .leftMouseUp, .leftMouseDown, .scrollWheel]) { [weak self] event in
            guard let self else { return }
            if event.type == .leftMouseUp {
                self.isGrabbing = false
                self.rendererView.cancelInteractionIfNeeded()
            } else if event.type == .leftMouseDown, !self.isHiddenByUser, let screen = NSScreen.main {
                let mouse = NSEvent.mouseLocation
                let local = CGPoint(x: mouse.x - screen.frame.origin.x, y: mouse.y - screen.frame.origin.y)
                if !self.rendererView.adaHitRect().contains(local) {
                    self.pendingClickPos = [Double(local.x), Double(local.y)]
                }
            } else if event.type == .scrollWheel, !self.isHiddenByUser {
                self.pendingScrollY += Double(event.scrollingDeltaY)
            }
            self.updateClickThrough()
        }
        NSEvent.addLocalMonitorForEvents(matching: [.mouseMoved, .leftMouseDragged, .leftMouseUp, .scrollWheel]) { [weak self] event in
            guard let self else { return event }
            if event.type == .leftMouseUp {
                self.isGrabbing = false
            } else if event.type == .scrollWheel, !self.isHiddenByUser {
                self.pendingScrollY += Double(event.scrollingDeltaY)
            }
            self.updateClickThrough()
            return event
        }
    }

    private func setupSpaceObserver() {
        let initialFp = currentSpaceFingerprint()
        knownSpaceOrder = [initialFp]
        currentSpaceIdx = 0
        NSWorkspace.shared.notificationCenter.addObserver(
            self,
            selector: #selector(activeSpaceDidChange),
            name: NSWorkspace.activeSpaceDidChangeNotification,
            object: nil
        )
    }

    private func currentSpaceFingerprint() -> String {
        let ownPID = ProcessInfo.processInfo.processIdentifier
        let opts: CGWindowListOption = [.optionOnScreenOnly, .excludeDesktopElements]
        guard let list = CGWindowListCopyWindowInfo(opts, kCGNullWindowID) as? [[String: Any]] else {
            return "space_empty"
        }
        var ids: [Int] = []
        for info in list {
            let layer = info[kCGWindowLayer as String] as? Int ?? 0
            let pid = info[kCGWindowOwnerPID as String] as? Int32 ?? 0
            if layer != 0 || pid == ownPID { continue }
            if let wid = info[kCGWindowNumber as String] as? Int {
                ids.append(wid)
            }
        }
        if ids.isEmpty { return "space_empty" }
        return ids.sorted().prefix(4).map(String.init).joined(separator: ",")
    }

    @objc private func activeSpaceDidChange() {
        guard followSpaces, !pinToAllSpaces, !isHiddenByUser else { return }
        let now = CACurrentMediaTime()
        if now - lastSpaceEnterTime < 0.40 { return }
        lastSpaceEnterTime = now

        // Move Ada's overlay window cleanly onto the newly active Space!
        window.collectionBehavior = [.moveToActiveSpace, .ignoresCycle]
        window.orderFrontRegardless()

        // Wait 0.24s so macOS finishes Space transition & WindowTracker captures new Space's windows!
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.24) { [weak self] in
            guard let self else { return }
            if !self.pinToAllSpaces {
                self.window.collectionBehavior = [.ignoresCycle]
            }
            let fp = self.currentSpaceFingerprint()
            let enterSide: Double
            if let idx = self.knownSpaceOrder.firstIndex(of: fp) {
                if idx < self.currentSpaceIdx {
                    // Moved LEFT to an earlier Space (e.g., Desktop 2 -> Desktop 1): Ada walks in from RIGHT!
                    enterSide = 1.0
                } else if idx > self.currentSpaceIdx {
                    // Moved RIGHT to a later Space (e.g., Desktop 1 -> Desktop 2): Ada walks in from LEFT!
                    enterSide = -1.0
                } else {
                    enterSide = -1.0
                }
                self.currentSpaceIdx = idx
            } else {
                // Newly visited Space (e.g., Desktop 1 -> Desktop 2): Ada walks in from LEFT!
                self.knownSpaceOrder.append(fp)
                self.currentSpaceIdx = self.knownSpaceOrder.count - 1
                enterSide = -1.0
            }
            self.pendingSpaceEnter = enterSide
        }
    }

    @objc private func toggleFollowSpacesAction() {
        followSpaces.toggle()
        followSpacesMenuItem.state = followSpaces ? .on : .off
    }

    private func updateClickThrough() {
        guard !isHiddenByUser else {
            window.ignoresMouseEvents = true
            return
        }
        if isGrabbing {
            window.ignoresMouseEvents = false
            return
        }
        let mouseScreen = NSEvent.mouseLocation
        let local = CGPoint(x: mouseScreen.x - window.frame.origin.x, y: mouseScreen.y - window.frame.origin.y)
        window.ignoresMouseEvents = !rendererView.adaHitRect().contains(local)
    }

    private func sendTelemetry() {
        guard let screen = NSScreen.main else { return }
        axMenuItem.title = accessibilityTitle()
        visualMenuItem.title = visualScannerTitle()

        let frame = screen.frame
        let snap = tracker.snapshot(screen: screen)
        rendererView.debugLedges = snap.ledges
        rendererView.debugWalls = snap.walls

        let mouse = NSEvent.mouseLocation
        let callTgt = pendingCallTarget
        pendingCallTarget = nil
        let clickPos = pendingClickPos
        pendingClickPos = nil
        let tapAda = pendingTapAda ? true : nil
        pendingTapAda = false
        let scrollY = abs(pendingScrollY) > 0.05 ? pendingScrollY : nil
        pendingScrollY = 0.0
        let spaceEnter = pendingSpaceEnter
        pendingSpaceEnter = nil
        let packet = TelemetryPacket(
            screen: [Double(frame.width), Double(frame.height)],
            cursor: [Double(mouse.x - frame.origin.x), Double(mouse.y - frame.origin.y)],
            grab: isGrabbing,
            sck_active: snap.visualScannerActive,
            call_target: callTgt,
            click_pos: clickPos,
            tap_ada: tapAda,
            scroll_y: scrollY,
            space_enter: spaceEnter,
            ledges: snap.ledges,
            walls: snap.walls
        )
        bridge.send(packet)
    }

    @objc private func callAdaToCursorAction() {
        guard let screen = NSScreen.main else { return }
        let frame = screen.frame
        let mouse = NSEvent.mouseLocation
        pendingCallTarget = [Double(mouse.x - frame.origin.x), Double(mouse.y - frame.origin.y)]
    }

    @objc private func toggleSoundAction() {
        soundEngine.isMuted.toggle()
        soundMenuItem.title = soundTitle()
    }

    @objc private func toggleDebugAction() {
        rendererView.showDebugOverlay.toggle()
    }

    @objc private func toggleRendererAction() {
        use3DRenderer.toggle()
        scene3DView.isHidden = !use3DRenderer
        rendererView.suppress2DCharacter = use3DRenderer
        rendererMenuItem.title = rendererTitle()
        rendererView.needsDisplay = true
    }

    @objc private func summonToCurrentSpaceAction() {
        guard !pinToAllSpaces else { return }
        window.collectionBehavior = [.moveToActiveSpace, .ignoresCycle]
        window.orderFrontRegardless()
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.15) { [weak self] in
            guard let self, !self.pinToAllSpaces else { return }
            self.window.collectionBehavior = [.ignoresCycle]
        }
    }

    @objc private func togglePinSpacesAction() {
        pinToAllSpaces.toggle()
        pinSpacesMenuItem.state = pinToAllSpaces ? .on : .off
        window.collectionBehavior = pinToAllSpaces
            ? [.canJoinAllSpaces, .fullScreenAuxiliary, .ignoresCycle]
            : [.ignoresCycle]
    }

    private var launchAgentURL: URL {
        FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/LaunchAgents/com.batuhangurdu.ada.plist")
    }

    private func isLaunchAtLoginEnabled() -> Bool {
        FileManager.default.fileExists(atPath: launchAgentURL.path)
    }

    private func resolveLaunchProgramArguments() -> [String] {
        let fm = FileManager.default
        let bundlePath = Bundle.main.bundlePath
        if bundlePath.hasSuffix(".app"),
           fm.isExecutableFile(atPath: (bundlePath as NSString).appendingPathComponent("Contents/MacOS/Ada")) {
            return ["/usr/bin/open", "-a", bundlePath]
        }
        let installedApp = "/Applications/Ada.app"
        if fm.isExecutableFile(atPath: "\(installedApp)/Contents/MacOS/Ada") {
            return ["/usr/bin/open", "-a", installedApp]
        }
        if let exePath = Bundle.main.executablePath {
            return [exePath]
        }
        return ["/usr/bin/open", "-a", installedApp]
    }

    private func setLaunchAtLogin(_ enable: Bool) {
        let fm = FileManager.default
        let url = launchAgentURL
        if !enable {
            try? fm.removeItem(at: url)
            return
        }
        let dir = url.deletingLastPathComponent()
        try? fm.createDirectory(at: dir, withIntermediateDirectories: true)
        let plist: [String: Any] = [
            "Label": "com.batuhangurdu.ada",
            "ProgramArguments": resolveLaunchProgramArguments(),
            "RunAtLoad": true,
            "KeepAlive": false,
            "LimitLoadToSessionType": "Aqua",
            "ProcessType": "Interactive",
        ]
        if let data = try? PropertyListSerialization.data(fromPropertyList: plist, format: .xml, options: 0) {
            try? data.write(to: url, options: .atomic)
        }
    }

    @objc private func toggleLaunchAtLoginAction() {
        let next = !isLaunchAtLoginEnabled()
        setLaunchAtLogin(next)
        launchAtLoginMenuItem.state = isLaunchAtLoginEnabled() ? .on : .off
    }

    @objc private func requestScreenRecordingAction() { _ = CGRequestScreenCaptureAccess() }

    @objc private func requestAccessibilityAction() {
        let opts = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary
        _ = AXIsProcessTrustedWithOptions(opts)
        axMenuItem.title = accessibilityTitle()
    }

    @objc private func toggleVisibilityAction() {
        isHiddenByUser.toggle()
        if isHiddenByUser { window.orderOut(nil) } else { window.orderFrontRegardless() }
    }

    @objc private func quitAction() { NSApp.terminate(nil) }
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let delegate = AdaAppDelegate()
app.delegate = delegate
app.run()
