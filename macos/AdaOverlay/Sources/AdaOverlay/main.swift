import AppKit
import ApplicationServices
import CoreGraphics
import Foundation

final class AdaAppDelegate: NSObject, NSApplicationDelegate {
    private var window: NSWindow!
    private var rendererView: AdaRendererView!
    private var statusItem: NSStatusItem!
    private var statusMenuItem: NSMenuItem!
    private var visualMenuItem: NSMenuItem!
    private var axMenuItem: NSMenuItem!
    private var pinSpacesMenuItem: NSMenuItem!
    private let tracker = WindowTracker()
    private let bridge = BridgeClient()
    private var telemetryTimer: Timer?
    private var isGrabbing = false
    private var isHiddenByUser = false
    private var pinToAllSpaces = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        guard let screen = NSScreen.main else { return }
        let frame = screen.frame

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
        // Stay naturally anchored to Ada's desktop Space (NO teleporting across Spaces when swiping!)
        window.collectionBehavior = [.ignoresCycle]
        window.ignoresMouseEvents = true

        rendererView = AdaRendererView(frame: CGRect(origin: .zero, size: frame.size))
        rendererView.showDebugOverlay = CommandLine.arguments.contains("--debug")
        rendererView.onGrabChanged = { [weak self] grabbing in
            self?.isGrabbing = grabbing
        }
        window.contentView = rendererView
        window.orderFrontRegardless()

        setupMenuBar()
        setupMouseMonitors()

        bridge.onPose = { [weak self] pose in
            guard let self else { return }
            self.rendererView.pushPose(pose)
            self.updateClickThrough()
        }
        bridge.onConnectionState = { [weak self] connected in
            self?.statusMenuItem.title = connected
                ? "Ada v0.5.0-procedural-fox | Connected (60 Hz)"
                : "Ada v0.5.0-procedural-fox | Waiting for server..."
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
        statusMenuItem = NSMenuItem(title: "Ada v0.5.0-procedural-fox | Connecting...", action: nil, keyEquivalent: "")
        menu.addItem(statusMenuItem)
        menu.addItem(NSMenuItem.separator())

        let toggleDebug = NSMenuItem(title: "Toggle Debug Mode (MuJoCo + Parkour HUD)", action: #selector(toggleDebugAction), keyEquivalent: "d")
        toggleDebug.target = self
        menu.addItem(toggleDebug)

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

    private func accessibilityTitle() -> String {
        AXIsProcessTrusted() ? "Accessibility Shelves: Active" : "Enable Accessibility Shelves..."
    }

    private func visualScannerTitle() -> String {
        tracker.isVisualScannerActive ? "Visual UI Levelizer: Active (SCK)" : "Enable Visual UI Levelizer (Screen Recording)..."
    }

    private func setupMouseMonitors() {
        NSEvent.addGlobalMonitorForEvents(matching: [.mouseMoved, .leftMouseDragged, .leftMouseUp]) { [weak self] event in
            if event.type == .leftMouseUp {
                self?.isGrabbing = false
            }
            self?.updateClickThrough()
        }
        NSEvent.addLocalMonitorForEvents(matching: [.mouseMoved, .leftMouseDragged, .leftMouseUp]) { [weak self] event in
            if event.type == .leftMouseUp {
                self?.isGrabbing = false
            }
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
        let local = CGPoint(
            x: mouseScreen.x - window.frame.origin.x,
            y: mouseScreen.y - window.frame.origin.y
        )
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
        let cx = Double(mouse.x - frame.origin.x)
        let cy = Double(mouse.y - frame.origin.y)

        let packet = TelemetryPacket(
            screen: [Double(frame.width), Double(frame.height)],
            cursor: [cx, cy],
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

    @objc private func summonToCurrentSpaceAction() {
        guard !pinToAllSpaces else { return }
        // One-shot move to active Space, then immediately anchor to that Space again!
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

    @objc private func requestScreenRecordingAction() {
        _ = CGRequestScreenCaptureAccess()
    }

    @objc private func requestAccessibilityAction() {
        let opts = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary
        _ = AXIsProcessTrustedWithOptions(opts)
        axMenuItem.title = accessibilityTitle()
    }

    @objc private func toggleVisibilityAction() {
        isHiddenByUser.toggle()
        if isHiddenByUser {
            window.orderOut(nil)
        } else {
            window.orderFrontRegardless()
        }
    }

    @objc private func quitAction() {
        NSApp.terminate(nil)
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let delegate = AdaAppDelegate()
app.delegate = delegate
app.run()
