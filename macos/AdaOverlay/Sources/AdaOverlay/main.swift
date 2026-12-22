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
    private var rendererMenuItem: NSMenuItem!
    private let tracker = WindowTracker()
    private let bridge = BridgeClient()
    private var telemetryTimer: Timer?
    private var isGrabbing = false
    private var isHiddenByUser = false
    private var pinToAllSpaces = false
    private var use3DRenderer = true

    func applicationDidFinishLaunching(_ notification: Notification) {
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

        // Resolve auto-rigged 39-bone Tripo3D bundle (`assets/ada_tripo_rigged`) or custom USDZ
        let cwdURL = URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
        let tripoURL = cwdURL.appendingPathComponent("assets/ada_tripo_rigged")
        let defaultModelURL = cwdURL.appendingPathComponent("assets/ada_fox_kitten.usdz")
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
        container.addSubview(rendererView)

        window.contentView = container
        window.orderFrontRegardless()

        setupMenuBar()
        setupMouseMonitors()

        bridge.onPose = { [weak self] pose in
            guard let self else { return }
            self.rendererView.pushPose(pose)
            if self.use3DRenderer {
                self.scene3DView.applyPose(pose, viewSize: self.window.frame.size)
            }
            self.updateClickThrough()
        }
        bridge.onConnectionState = { [weak self] connected in
            guard let self else { return }
            let mode = self.use3DRenderer ? self.scene3DView.activeModelLabel : "2D Vector"
            self.statusMenuItem.title = connected
                ? "Ada v0.6.1-tripo-rigged | \(mode) (60 Hz)"
                : "Ada v0.6.1-tripo-rigged | Waiting for server..."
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
        statusMenuItem = NSMenuItem(title: "Ada v0.6.1-tripo-rigged | Connecting...", action: nil, keyEquivalent: "")
        menu.addItem(statusMenuItem)
        menu.addItem(NSMenuItem.separator())

        let toggleDebug = NSMenuItem(title: "Toggle Debug Mode (Catalog + Parkour HUD)", action: #selector(toggleDebugAction), keyEquivalent: "d")
        toggleDebug.target = self
        menu.addItem(toggleDebug)

        rendererMenuItem = NSMenuItem(title: rendererTitle(), action: #selector(toggleRendererAction), keyEquivalent: "r")
        rendererMenuItem.target = self
        menu.addItem(rendererMenuItem)

        let summonItem = NSMenuItem(title: "Bring Ada to This Space", action: #selector(summonToCurrentSpaceAction), keyEquivalent: "b")
        summonItem.target = self
        menu.addItem(summonItem)

        pinSpacesMenuItem = NSMenuItem(title: "Pin to All Spaces", action: #selector(togglePinSpacesAction), keyEquivalent: "")
        pinSpacesMenuItem.target = self
        pinSpacesMenuItem.state = .off
        menu.addItem(pinSpacesMenuItem)

        menu.addItem(NSMenuItem.separator())

        visualMenuItem = NSMenuItem(title: visualScannerTitle(), action: #selector(requestScreenRecordingAction), keyEquivalent: "")
        visualMenuItem.target = self
        menu.addItem(visualMenuItem)

        axMenuItem = NSMenuItem(title: accessibilityTitle(), action: #selector(requestAccessibilityAction), keyEquivalent: "")
        axMenuItem.target = self
        menu.addItem(axMenuItem)

        let toggleVis = NSMenuItem(title: "Hide / Show Ada", action: #selector(toggleVisibilityAction), keyEquivalent: "h")
        toggleVis.target = self
        menu.addItem(toggleVis)

        menu.addItem(NSMenuItem.separator())
        let quit = NSMenuItem(title: "Quit Ada", action: #selector(quitAction), keyEquivalent: "q")
        quit.target = self
        menu.addItem(quit)

        statusItem.menu = menu
    }

    private func rendererTitle() -> String {
        use3DRenderer ? "Switch to 2D Vector Renderer" : "Switch to 3D Cel-Shaded Renderer"
    }

    private func accessibilityTitle() -> String {
        AXIsProcessTrusted() ? "Accessibility Shelves: Active" : "Enable Accessibility Shelves..."
    }

    private func visualScannerTitle() -> String {
        tracker.isVisualScannerActive ? "Visual UI Levelizer: Active (SCK)" : "Enable Visual UI Levelizer (Screen Recording)..."
    }

    private func setupMouseMonitors() {
        NSEvent.addGlobalMonitorForEvents(matching: [.mouseMoved, .leftMouseDragged, .leftMouseUp]) { [weak self] event in
            if event.type == .leftMouseUp { self?.isGrabbing = false }
            self?.updateClickThrough()
        }
        NSEvent.addLocalMonitorForEvents(matching: [.mouseMoved, .leftMouseDragged, .leftMouseUp]) { [weak self] event in
            if event.type == .leftMouseUp { self?.isGrabbing = false }
            self?.updateClickThrough()
            return event
        }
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
        let packet = TelemetryPacket(
            screen: [Double(frame.width), Double(frame.height)],
            cursor: [Double(mouse.x - frame.origin.x), Double(mouse.y - frame.origin.y)],
            grab: isGrabbing,
            sck_active: snap.visualScannerActive,
            ledges: snap.ledges,
            walls: snap.walls
        )
        bridge.send(packet)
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
