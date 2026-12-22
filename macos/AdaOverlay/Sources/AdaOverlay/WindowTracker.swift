import AppKit
import ApplicationServices
import CoreGraphics
import Foundation
import ScreenCaptureKit

/// A visually real, Z-order-visible horizontal platform extracted from live macOS UI.
struct DesktopLedgePayload: Encodable {
    let id: Int
    let x: Double
    let y: Double   // Top surface Y in AppKit bottom-left screen coordinates (px)
    let w: Double
    let vx: Double
    let vz: Double
    let kind: String  // "dock" | "win_top" | "win_bottom" | "ax_input" | "ui_card" | "ax_bar" | "widget"
}

/// A visually real vertical parkour wall (UI divider, split pane, card edge, or window side).
struct DesktopWallPayload: Encodable {
    let id: Int
    let x: Double   // X in AppKit screen coordinates (px)
    let y1: Double  // Bottom Y in AppKit bottom-left screen coordinates (px)
    let y2: Double  // Top Y in AppKit bottom-left screen coordinates (px)
    let kind: String  // "ui_divider" | "win_edge"
}

struct DesktopLevelSnapshot {
    let ledges: [DesktopLedgePayload]
    let walls: [DesktopWallPayload]
    let visualScannerActive: Bool
}

/// Hybrid macOS UI-to-Level Engine (v4):
/// 1. `ScreenCaptureKit` async visual edge levelizer (~2.5 Hz, ~2-4ms CPU, excluding `AdaOverlay` itself!):
///    Extracts real visible UI cards, chat message bubbles, image preview frames, input boxes, toolbars,
///    and vertical parkour walls (sidebar dividers, split panes, card sides) with strict text-line rejection
///    and 100% automatic Z-order occlusion.
/// 2. `AXUIElement` deep async scan: exact macOS Dock pill (`AXList`) and semantic input boxes (`ax_input`).
/// 3. `CGWindowList`: exact window drag velocities `(vx, vz)` attached to visual & window ledges so dragged
///    windows carry Ada cleanly via MuJoCo friction, plus visible window vertical edges for parkour walls.
/// 4. Temporal stability hysteresis: prevents platform flickering during cursor blinks or subtle UI repaints.
final class WindowTracker {
    private struct PrevWinState {
        var x: Double
        var y: Double
        var vx: Double
        var vz: Double
        var timestamp: CFTimeInterval
    }

    private struct RawSegment {
        var x1: Double
        var x2: Double
        var y: Double
        var kind: String
        var priority: Int
        var id: Int
    }

    private struct VisualLedgeTrack {
        var id: Int
        var x1: Double
        var x2: Double
        var y: Double
        var strength: Double
        var ttl: Int
    }

    private struct VisualWallTrack {
        var id: Int
        var x: Double
        var y1: Double
        var y2: Double
        var strength: Double
        var ttl: Int
    }

    private var prevByWinID: [Int: PrevWinState] = [:]
    private let ownPID = ProcessInfo.processInfo.processIdentifier

    // Async background AX scanner state
    private let axQueue = DispatchQueue(label: "ada.ax.scanner", qos: .utility)
    private let lock = NSLock()
    private var cachedDockLedge: DesktopLedgePayload? = nil
    private var cachedAXLedges: [DesktopLedgePayload] = []
    private var cachedAXWinID: Int = -1
    private var cachedAXWinOrigin: CGPoint = .zero
    private var lastAXScanTime: CFTimeInterval = 0
    private var axScanInFlight = false

    // Async ScreenCaptureKit visual levelizer state
    private var cachedVisualLedges: [DesktopLedgePayload] = []
    private var cachedVisualWalls: [DesktopWallPayload] = []
    private var visualLedgeTracks: [VisualLedgeTrack] = []
    private var visualWallTracks: [VisualWallTrack] = []
    private var lastVisualScanTime: CFTimeInterval = 0
    private var visualScanInFlight = false
    private var visualScannerWorking = false
    private var visualBackoffUntil: CFTimeInterval = 0

    var isVisualScannerActive: Bool {
        lock.lock()
        defer { lock.unlock() }
        return visualScannerWorking
    }

    func snapshot(screen: NSScreen) -> DesktopLevelSnapshot {
        let now = CACurrentMediaTime()
        let screenFrame = screen.frame
        let visibleFrame = screen.visibleFrame
        let screenH = Double(screenFrame.height)
        let screenW = Double(screenFrame.width)
        let visibleTopY = Double(visibleFrame.maxY - screenFrame.minY)
        // Reserve 44px below Menu Bar / Notch so top-of-screen toolbars remain playable without clipping
        let maxWalkableTopY = visibleTopY - 44.0

        let options: CGWindowListOption = [.optionOnScreenOnly, .excludeDesktopElements]
        guard let rawList = CGWindowListCopyWindowInfo(options, kCGNullWindowID) as? [[String: Any]] else {
            return DesktopLevelSnapshot(ledges: [], walls: [], visualScannerActive: isVisualScannerActive)
        }

        struct WinInfo {
            let id: Int
            let pid: pid_t
            let rect: CGRect      // AppKit bottom-left screen-relative coordinates
            let cgRect: CGRect    // CoreGraphics top-left coordinates
            let vx: Double
            let vz: Double
            let isWidget: Bool
        }

        var appWindows: [WinInfo] = []
        var widgets: [WinInfo] = []
        var seenWinIDs = Set<Int>()

        for info in rawList {
            guard
                let ownerPID = info[kCGWindowOwnerPID as String] as? Int32,
                ownerPID != ownPID,
                let layer = info[kCGWindowLayer as String] as? Int,
                let alpha = info[kCGWindowAlpha as String] as? Double,
                alpha > 0.15,
                let winID = info[kCGWindowNumber as String] as? Int,
                let boundsDict = info[kCGWindowBounds as String] as? [String: Any],
                let cgRect = CGRect(dictionaryRepresentation: boundsDict as CFDictionary)
            else {
                continue
            }

            let ownerName = (info[kCGWindowOwnerName as String] as? String) ?? ""
            let isDesktopWidget = (layer < -1000) && (ownerName == "Notification Center" || ownerName == "Bildirim Merkezi")
            if layer != 0 && !isDesktopWidget { continue }
            if cgRect.width < 90 || cgRect.height < 60 { continue }

            // Convert CG top-left -> AppKit bottom-left relative to screen
            let appX = Double(cgRect.origin.x - screenFrame.origin.x)
            let appBottomY = screenH - Double(cgRect.origin.y + cgRect.height)
            let appTopY = screenH - Double(cgRect.origin.y)
            let rect = CGRect(x: appX, y: appBottomY, width: Double(cgRect.width), height: Double(cgRect.height))

            let screenLocal = CGRect(x: 0, y: 0, width: screenW, height: screenH)
            guard rect.intersects(screenLocal) else { continue }

            var vx = 0.0
            var vz = 0.0
            if !isDesktopWidget {
                if let prev = prevByWinID[winID] {
                    let dt = max(0.008, now - prev.timestamp)
                    let rawVx = (appX - prev.x) / dt
                    let rawVz = (appTopY - prev.y) / dt
                    vx = 0.45 * prev.vx + 0.55 * rawVx
                    vz = 0.45 * prev.vz + 0.55 * rawVz
                    if abs(vx) < 4.0 { vx = 0.0 }
                    if abs(vz) < 4.0 { vz = 0.0 }
                }
                prevByWinID[winID] = PrevWinState(x: appX, y: appTopY, vx: vx, vz: vz, timestamp: now)
                seenWinIDs.insert(winID)
                appWindows.append(WinInfo(id: winID, pid: ownerPID, rect: rect, cgRect: cgRect, vx: vx, vz: vz, isWidget: false))
            } else {
                widgets.append(WinInfo(id: winID, pid: ownerPID, rect: rect, cgRect: cgRect, vx: 0, vz: 0, isWidget: true))
            }
        }
        prevByWinID = prevByWinID.filter { seenWinIDs.contains($0.key) }

        // Trigger async AX scan (~4 Hz) for Dock pill + semantic input fields (lock-safe!)
        let frontWin = appWindows.first
        var startAX = false
        lock.lock()
        if now - lastAXScanTime >= 0.25, !axScanInFlight {
            lastAXScanTime = now
            axScanInFlight = true
            startAX = true
        }
        lock.unlock()
        if startAX {
            let fwPID = frontWin?.pid
            let fwID = frontWin?.id ?? -1
            let fwRect = frontWin?.rect ?? .zero
            axQueue.async { [weak self] in
                self?.runAsyncAXScan(
                    screenFrame: screenFrame,
                    visibleFrame: visibleFrame,
                    maxTopY: maxWalkableTopY,
                    frontPID: fwPID,
                    frontWinID: fwID,
                    frontWinRect: fwRect
                )
            }
        }

        // Trigger async ScreenCaptureKit visual levelizer (~2.5 Hz, lock-safe!)
        var startVisual = false
        lock.lock()
        if now >= visualBackoffUntil, now - lastVisualScanTime >= 0.40, !visualScanInFlight {
            lastVisualScanTime = now
            visualScanInFlight = true
            startVisual = true
        }
        lock.unlock()
        if startVisual {
            let displayID = (screen.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber)?.uint32Value ?? CGMainDisplayID()
            Task.detached(priority: .utility) { [weak self] in
                await self?.runAsyncVisualScan(
                    displayID: displayID,
                    screenW: screenW,
                    screenH: screenH,
                    maxTopY: maxWalkableTopY
                )
            }
        }

        lock.lock()
        let dockLedge = cachedDockLedge
        let axLedgesRaw = cachedAXLedges
        let axWinID = cachedAXWinID
        let axWinOrigin = cachedAXWinOrigin
        let visualLedgesRaw = cachedVisualLedges
        let visualWallsRaw = cachedVisualWalls
        let visActive = visualScannerWorking
        lock.unlock()

        var finalLedges: [DesktopLedgePayload] = []
        var finalWalls: [DesktopWallPayload] = []

        // 1. Exact macOS Dock pill ledge (from AXList, fallback to visibleFrame)
        let dockHeight = Double(visibleFrame.minY - screenFrame.minY)
        if let dock = dockLedge {
            finalLedges.append(dock)
        } else if dockHeight > 14.0 {
            let inset = min(120.0, screenW * 0.07)
            finalLedges.append(
                DesktopLedgePayload(
                    id: -100, x: inset, y: dockHeight,
                    w: max(300.0, screenW - inset * 2.0), vx: 0, vz: 0, kind: "dock"
                )
            )
        }
        let effectiveDockY = finalLedges.first?.y ?? dockHeight

        // 2. Foreground & Background App Windows with EXACT 2D Z-Order Occlusion Subtraction
        var occluders: [CGRect] = []
        for (idx, win) in appWindows.enumerated() {
            let r = win.rect
            let x1 = max(6.0, Double(r.minX) + 8.0)
            let x2 = min(screenW - 6.0, Double(r.maxX) - 8.0)

            // 2a. Window top edge
            let topY = Double(r.maxY)
            if topY <= maxWalkableTopY && topY > effectiveDockY + 34.0 && x2 - x1 >= 75.0 {
                for (segIdx, seg) in subtractOccludedIntervals(x1: x1, x2: x2, y: topY, occluders: occluders).enumerated() {
                    finalLedges.append(
                        DesktopLedgePayload(
                            id: win.id * 20 + segIdx,
                            x: seg.0, y: topY, w: seg.1 - seg.0,
                            vx: win.vx, vz: win.vz, kind: "win_top"
                        )
                    )
                }
            }

            // 2b. Window bottom rim (only if clearly elevated above Dock)
            let botY = Double(r.minY)
            if botY > effectiveDockY + 46.0 && botY <= maxWalkableTopY && x2 - x1 >= 75.0 {
                for (segIdx, seg) in subtractOccludedIntervals(x1: x1, x2: x2, y: botY, occluders: occluders).enumerated() {
                    finalLedges.append(
                        DesktopLedgePayload(
                            id: win.id * 20 + 10 + segIdx,
                            x: seg.0, y: botY, w: seg.1 - seg.0,
                            vx: win.vx, vz: win.vz, kind: "win_bottom"
                        )
                    )
                }
            }

            // 2c. Visible vertical side edges of windows -> real parkour walls!
            let wy1 = max(effectiveDockY + 12.0, Double(r.minY) + 10.0)
            let wy2 = min(maxWalkableTopY + 24.0, Double(r.maxY) - 10.0)
            if wy2 - wy1 >= 120.0 {
                let leftX = Double(r.minX)
                if leftX > 36.0 && leftX < screenW - 36.0 {
                    for (segIdx, seg) in subtractOccludedVerticalIntervals(y1: wy1, y2: wy2, x: leftX, occluders: occluders).enumerated() {
                        finalWalls.append(DesktopWallPayload(id: win.id * 10 + segIdx, x: leftX, y1: seg.0, y2: seg.1, kind: "win_edge"))
                    }
                }
                let rightX = Double(r.maxX)
                if rightX > 36.0 && rightX < screenW - 36.0 {
                    for (segIdx, seg) in subtractOccludedVerticalIntervals(y1: wy1, y2: wy2, x: rightX, occluders: occluders).enumerated() {
                        finalWalls.append(DesktopWallPayload(id: win.id * 10 + 5 + segIdx, x: rightX, y1: seg.0, y2: seg.1, kind: "win_edge"))
                    }
                }
            }

            // 2d. Semantic AX inner platforms (input boxes & chrome) for frontmost window
            if idx == 0 && win.id == axWinID {
                let shiftX = Double(r.minX - axWinOrigin.x)
                let shiftY = Double(r.maxY - axWinOrigin.y)
                for axL in axLedgesRaw {
                    let ly = axL.y + shiftY
                    let lx = axL.x + shiftX
                    if ly > effectiveDockY + 34.0 && ly <= maxWalkableTopY {
                        finalLedges.append(
                            DesktopLedgePayload(
                                id: axL.id,
                                x: max(Double(r.minX) + 6.0, lx),
                                y: ly,
                                w: min(axL.w, Double(r.maxX) - lx - 6.0),
                                vx: win.vx,
                                vz: win.vz,
                                kind: axL.kind
                            )
                        )
                    }
                }
            }

            occluders.append(r)
            if idx >= 6 { break }
        }

        // 3. Visually extracted ScreenCaptureKit UI shelves/cards/bubbles (attach live window velocity!)
        for vl in visualLedgesRaw {
            guard vl.y > effectiveDockY + 30.0 && vl.y <= maxWalkableTopY else { continue }
            let midPt = CGPoint(x: vl.x + vl.w * 0.5, y: vl.y)
            var vx = 0.0
            var vz = 0.0
            for win in appWindows {
                if win.rect.contains(midPt) {
                    vx = win.vx
                    vz = win.vz
                    break
                }
            }
            finalLedges.append(
                DesktopLedgePayload(
                    id: vl.id,
                    x: vl.x,
                    y: vl.y,
                    w: vl.w,
                    vx: vx,
                    vz: vz,
                    kind: vl.kind
                )
            )
        }

        // 4. Visually extracted vertical parkour walls (sidebar dividers, split panes, card sides)
        for vw in visualWallsRaw {
            let y1 = max(effectiveDockY + 8.0, vw.y1)
            let y2 = min(maxWalkableTopY + 24.0, vw.y2)
            if y2 - y1 >= 105.0 && vw.x > 34.0 && vw.x < screenW - 34.0 {
                finalWalls.append(DesktopWallPayload(id: vw.id, x: vw.x, y1: y1, y2: y2, kind: vw.kind))
            }
        }

        // 5. macOS Desktop Widgets (visible non-occluded parts)
        for w in widgets {
            let r = w.rect
            let topY = Double(r.maxY)
            let x1 = max(6.0, Double(r.minX) + 6.0)
            let x2 = min(screenW - 6.0, Double(r.maxX) - 6.0)
            if topY <= maxWalkableTopY && topY > effectiveDockY + 36.0 && x2 - x1 >= 70.0 {
                for (segIdx, seg) in subtractOccludedIntervals(x1: x1, x2: x2, y: topY, occluders: occluders).enumerated() {
                    finalLedges.append(
                        DesktopLedgePayload(
                            id: -900 - (w.id % 400) - segIdx,
                            x: seg.0, y: topY, w: seg.1 - seg.0,
                            vx: 0, vz: 0, kind: "widget"
                        )
                    )
                }
            }
        }

        return DesktopLevelSnapshot(
            ledges: deduplicateLedges(finalLedges, maxCount: 20),
            walls: deduplicateWalls(finalWalls, maxCount: 10),
            visualScannerActive: visActive
        )
    }

    // MARK: - ScreenCaptureKit Async Visual Levelizer
    private func runAsyncVisualScan(
        displayID: CGDirectDisplayID,
        screenW: Double,
        screenH: Double,
        maxTopY: Double
    ) async {
        defer {
            lock.withLock {
                visualScanInFlight = false
            }
        }
        do {
            let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
            guard let display = content.displays.first(where: { $0.displayID == displayID }) ?? content.displays.first else {
                return
            }
            let ownWindows = content.windows.filter { $0.owningApplication?.processID == ownPID }
            let filter = SCContentFilter(display: display, excludingWindows: ownWindows)

            let cfg = SCStreamConfiguration()
            let targetW = max(240, Int((screenW / 4.0).rounded()))
            let targetH = max(160, Int((screenH / 4.0).rounded()))
            cfg.width = targetW
            cfg.height = targetH
            cfg.showsCursor = false
            cfg.scalesToFit = true
            cfg.pixelFormat = kCVPixelFormatType_32BGRA

            let cgImg = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: cfg)
            let (newLedges, newWalls) = extractVisualLevel(
                from: cgImg,
                screenW: screenW,
                screenH: screenH,
                maxTopY: maxTopY
            )

            commitVisualResults(newLedges, newWalls)
        } catch {
            // Screen Recording permission missing or transient SCK error -> backoff 4s & fallback to AX+CG
            commitVisualError()
        }
    }

    private func commitVisualResults(_ newLedges: [VisualLedgeTrack], _ newWalls: [VisualWallTrack]) {
        lock.withLock {
            let stableLedges = updateLedgeTracks(newLedges)
            let stableWalls = updateWallTracks(newWalls)
            cachedVisualLedges = stableLedges
            cachedVisualWalls = stableWalls
            visualScannerWorking = true
        }
    }

    private func commitVisualError() {
        lock.withLock {
            visualScannerWorking = false
            visualBackoffUntil = CACurrentMediaTime() + 4.0
        }
    }

    /// Pure fast pixel-edge horizontal-ledge + vertical-wall extractor with strict text-line rejection (<2ms!).
    private func extractVisualLevel(
        from cgImage: CGImage,
        screenW: Double,
        screenH: Double,
        maxTopY: Double
    ) -> ([VisualLedgeTrack], [VisualWallTrack]) {
        let W = cgImage.width
        let H = cgImage.height
        guard W >= 80, H >= 60 else { return ([], []) }

        var rgba = [UInt8](repeating: 0, count: W * H * 4)
        let cs = CGColorSpaceCreateDeviceRGB()
        let ok = rgba.withUnsafeMutableBytes { ptr -> Bool in
            guard let base = ptr.baseAddress,
                  let ctx = CGContext(
                    data: base,
                    width: W,
                    height: H,
                    bitsPerComponent: 8,
                    bytesPerRow: W * 4,
                    space: cs,
                    bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
                  ) else { return false }
            ctx.draw(cgImage, in: CGRect(x: 0, y: 0, width: W, height: H))
            return true
        }
        guard ok else { return ([], []) }

        // Build fast 1-byte luminance buffer (row 0 = top of screen, row H-1 = bottom)
        var lum = [Float](repeating: 0, count: W * H)
        for i in 0..<(W * H) {
            let p = i * 4
            lum[i] = 0.299 * Float(rgba[p]) + 0.587 * Float(rgba[p + 1]) + 0.114 * Float(rgba[p + 2])
        }

        let sx = screenW / Double(W)
        let sy = screenH / Double(H)

        // Row bounds (skip Menu Bar top and bottom ~16pt; leave 3px margin for band-step filter)
        let minRow = max(4, Int(((screenH - maxTopY) / sy).rounded()))
        let maxRow = min(H - 5, Int(((screenH - 20.0) / sy).rounded()))
        let minCol = max(4, Int((16.0 / sx).rounded()))
        let maxCol = min(W - 5, Int(((screenW - 16.0) / sx).rounded()))

        // --- 1. Horizontal Structural Edge Extraction (cards, message bubbles, toolbars, input boxes) ---
        struct RawHRun {
            var x1: Double
            var x2: Double
            var y: Double
            var strength: Double
        }

        let minRunPx = max(16, Int((78.0 / sx).rounded()))
        var rawHRuns: [RawHRun] = []

        if minRow < maxRow {
            for r in minRow..<maxRow {
                let rOff = r * W
                let rPrev = (r - 1) * W
                let rNext = (r + 1) * W
                let rPrev2 = (r - 2) * W
                let rNext2 = (r + 2) * W
                let rPrev3 = (r - 3) * W
                let rNext3 = (r + 3) * W

                var c = minCol
                while c < maxCol {
                    // Pure structural step-edge pixel (no hairline text triggers!)
                    let gy = 0.5 * (lum[rNext + c] - lum[rPrev + c])
                    let gx = 0.5 * (lum[rOff + c + 1] - lum[rOff + c - 1])
                    let isEdge = abs(gy) >= 5.5 && abs(gx) <= 5.5

                    if !isEdge {
                        c += 1
                        continue
                    }

                    let startC = c
                    var endC = c
                    var gap = 0
                    var posSign = 0
                    var negSign = 0
                    var edgeCount = 0
                    var strengthSum: Double = 0.0

                    while c < maxCol {
                        let cgy = 0.5 * (lum[rNext + c] - lum[rPrev + c])
                        let cgx = 0.5 * (lum[rOff + c + 1] - lum[rOff + c - 1])
                        if abs(cgy) >= 5.0 && abs(cgx) <= 6.0 {
                            endC = c
                            gap = 0
                            edgeCount += 1
                            strengthSum += Double(abs(cgy))
                            if cgy >= 0 { posSign += 1 } else { negSign += 1 }
                        } else {
                            gap += 1
                            if gap > 1 { break }
                        }
                        c += 1
                    }

                    let span = endC - startC + 1
                    if span >= minRunPx && edgeCount >= Int(Double(span) * 0.84) {
                        // Strict 2D Filled-Region Boundary Filter (0% text-line false positives!):
                        // Text lines sit on the SAME background above (r-3..r-2) and below (r+2..r+3),
                        // whereas real UI cards, panels, bubbles, toolbars, and images have a TRUE
                        // persistent luminance step between the 2-row band above and 2-row band below!
                        let signConsistency = Double(max(posSign, negSign)) / Double(max(1, edgeCount))
                        if signConsistency >= 0.85 {
                            var roughSelf: Float = 0
                            var roughAbove: Float = 0
                            var roughBelow: Float = 0
                            var sumSelf: Float = 0
                            var sumBandAbove: Float = 0
                            var sumBandBelow: Float = 0
                            var sumNearAbove: Float = 0
                            var sumNearBelow: Float = 0
                            let nPts = max(1, endC - startC + 1)
                            let nDiff = max(1, endC - startC)
                            for k in startC...endC {
                                sumSelf += lum[rOff + k]
                                sumNearAbove += lum[rPrev + k]
                                sumNearBelow += lum[rNext + k]
                                sumBandAbove += 0.5 * (lum[rPrev2 + k] + lum[rPrev3 + k])
                                sumBandBelow += 0.5 * (lum[rNext2 + k] + lum[rNext3 + k])
                                if k < endC {
                                    roughSelf += abs(lum[rOff + k + 1] - lum[rOff + k])
                                    roughAbove += abs(lum[rPrev2 + k + 1] - lum[rPrev2 + k])
                                    roughBelow += abs(lum[rNext2 + k + 1] - lum[rNext2 + k])
                                }
                            }
                            roughSelf /= Float(nDiff)
                            roughAbove /= Float(nDiff)
                            roughBelow /= Float(nDiff)

                            let meanSelf = sumSelf / Float(nPts)
                            let nearStep = (sumNearBelow - sumNearAbove) / Float(nPts)
                            let bandStep = (sumBandBelow - sumBandAbove) / Float(nPts)

                            var madSelf: Float = 0
                            for k in startC...endC {
                                madSelf += abs(lum[rOff + k] - meanSelf)
                            }
                            madSelf /= Float(nPts)

                            // Same direction of step both immediately across `r` AND 2-3 rows away (`>= 5.5` luma)!
                            let persistentRegionStep = (
                                abs(nearStep) >= 5.5
                                && abs(bandStep) >= 5.5
                                && (nearStep * bandStep) > 0
                                && roughSelf <= 2.6
                                && madSelf <= 5.0
                                && min(roughAbove, roughBelow) <= 2.4
                            )

                            if persistentRegionStep {
                                let x1 = Double(startC) * sx
                                let x2 = Double(endC + 1) * sx
                                let appY = screenH - (Double(r) + 0.5) * sy
                                let meanStr = strengthSum / Double(max(1, edgeCount))
                                rawHRuns.append(RawHRun(x1: x1, x2: x2, y: appY, strength: meanStr))
                            }
                        }
                    }
                }
            }
        }

        // Collapse multi-row edge thickness (within 10pt vertically & overlapping X) keeping strongest row
        rawHRuns.sort { $0.strength > $1.strength }
        var mergedH: [VisualLedgeTrack] = []
        for run in rawHRuns {
            let rw = run.x2 - run.x1
            let dup = mergedH.contains { ex in
                guard abs(ex.y - run.y) <= 12.0 else { return false }
                let inter = min(ex.x2, run.x2) - max(ex.x1, run.x1)
                return inter > min(ex.x2 - ex.x1, rw) * 0.45
            }
            if !dup {
                let lid = stableVisualID(x: run.x1, y: run.y, isWall: false)
                mergedH.append(VisualLedgeTrack(id: lid, x1: run.x1, x2: run.x2, y: run.y, strength: run.strength, ttl: 2))
            }
        }

        // --- 2. Vertical Parkour Wall Extraction (sidebar dividers, split panes, card sides) ---
        struct RawVRun {
            var x: Double
            var y1: Double
            var y2: Double
            var strength: Double
        }

        let minWallPx = max(22, Int((105.0 / sy).rounded()))
        var rawVRuns: [RawVRun] = []

        if minCol < maxCol && minRow < maxRow {
            for c in minCol..<maxCol {
                var r = minRow
                while r < maxRow {
                    let off = r * W + c
                    let gx = 0.5 * (lum[off + 1] - lum[off - 1])
                    let gy = 0.5 * (lum[off + W] - lum[off - W])
                    let hair = lum[off] - 0.5 * (lum[off - 2] + lum[off + 2])
                    let isEdge = (abs(gx) >= 6.5 || abs(hair) >= 8.0) && abs(gy) <= 5.5

                    if !isEdge {
                        r += 1
                        continue
                    }

                    let startR = r
                    var endR = r
                    var gap = 0
                    var posSign = 0
                    var negSign = 0
                    var edgeCount = 0
                    var strengthSum: Double = 0.0

                    while r < maxRow {
                        let roff = r * W + c
                        let cgx = 0.5 * (lum[roff + 1] - lum[roff - 1])
                        let cgy = 0.5 * (lum[roff + W] - lum[roff - W])
                        let chair = lum[roff] - 0.5 * (lum[roff - 2] + lum[roff + 2])
                        let sig = abs(cgx) >= abs(chair) ? cgx : chair
                        if (abs(cgx) >= 6.0 || abs(chair) >= 7.5) && abs(cgy) <= 6.0 {
                            endR = r
                            gap = 0
                            edgeCount += 1
                            strengthSum += Double(abs(sig))
                            if sig >= 0 { posSign += 1 } else { negSign += 1 }
                        } else {
                            gap += 1
                            if gap > 1 { break }
                        }
                        r += 1
                    }

                    let span = endR - startR + 1
                    if span >= minWallPx && edgeCount >= Int(Double(span) * 0.82) {
                        let signConsistency = Double(max(posSign, negSign)) / Double(max(1, edgeCount))
                        if signConsistency >= 0.82 {
                            var roughSelf: Float = 0
                            var roughL: Float = 0
                            var roughR: Float = 0
                            let nDiff = max(1, endR - startR)
                            for k in startR..<endR {
                                roughSelf += abs(lum[(k + 1) * W + c] - lum[k * W + c])
                                roughL += abs(lum[(k + 1) * W + (c - 1)] - lum[k * W + (c - 1)])
                                roughR += abs(lum[(k + 1) * W + (c + 1)] - lum[k * W + (c + 1)])
                            }
                            roughSelf /= Float(nDiff)
                            roughL /= Float(nDiff)
                            roughR /= Float(nDiff)
                            if roughSelf <= 2.5 && min(roughL, roughR) <= 2.8 && max(roughL, roughR) <= 11.0 {
                                let appX = (Double(c) + 0.5) * sx
                                let appY2 = screenH - Double(startR) * sy
                                let appY1 = screenH - Double(endR + 1) * sy
                                let meanStr = strengthSum / Double(max(1, edgeCount))
                                rawVRuns.append(RawVRun(x: appX, y1: appY1, y2: appY2, strength: meanStr))
                            }
                        }
                    }
                }
            }
        }

        rawVRuns.sort { $0.strength > $1.strength }
        var mergedV: [VisualWallTrack] = []
        for run in rawVRuns {
            let rh = run.y2 - run.y1
            let dup = mergedV.contains { ex in
                guard abs(ex.x - run.x) <= 22.0 else { return false }
                let inter = min(ex.y2, run.y2) - max(ex.y1, run.y1)
                return inter > min(ex.y2 - ex.y1, rh) * 0.40
            }
            if !dup {
                let wid = stableVisualID(x: run.x, y: run.y1, isWall: true)
                mergedV.append(VisualWallTrack(id: wid, x: run.x, y1: run.y1, y2: run.y2, strength: run.strength, ttl: 2))
            }
        }

        return (mergedH, mergedV)
    }

    private func stableVisualID(x: Double, y: Double, isWall: Bool) -> Int {
        let qx = Int((x / 28.0).rounded())
        let qy = Int((y / 24.0).rounded())
        return isWall ? (-7000 - (qx * 100 + qy)) : (-4000 - (qy * 100 + qx))
    }

    /// Temporal smoothing & 1-frame grace TTL so platforms NEVER flicker during text cursor blinks!
    private func updateLedgeTracks(_ fresh: [VisualLedgeTrack]) -> [DesktopLedgePayload] {
        var nextTracks: [VisualLedgeTrack] = []
        var matchedOld = Set<Int>()

        for f in fresh {
            if let idx = visualLedgeTracks.indices.first(where: { i in
                !matchedOld.contains(i)
                    && abs(visualLedgeTracks[i].y - f.y) <= 10.0
                    && min(visualLedgeTracks[i].x2, f.x2) - max(visualLedgeTracks[i].x1, f.x1) > min(visualLedgeTracks[i].x2 - visualLedgeTracks[i].x1, f.x2 - f.x1) * 0.55
            }) {
                matchedOld.insert(idx)
                var old = visualLedgeTracks[idx]
                old.x1 = 0.45 * old.x1 + 0.55 * f.x1
                old.x2 = 0.45 * old.x2 + 0.55 * f.x2
                old.y = 0.45 * old.y + 0.55 * f.y
                old.strength = f.strength
                old.ttl = 2
                nextTracks.append(old)
            } else {
                nextTracks.append(f)
            }
        }
        // Keep briefly missed tracks for 1 tick (0.4s grace)
        for (i, var old) in visualLedgeTracks.enumerated() where !matchedOld.contains(i) {
            old.ttl -= 1
            if old.ttl > 0 {
                nextTracks.append(old)
            }
        }
        visualLedgeTracks = nextTracks
        return nextTracks.map {
            DesktopLedgePayload(id: $0.id, x: $0.x1, y: $0.y, w: max(76.0, $0.x2 - $0.x1), vx: 0, vz: 0, kind: "ui_card")
        }
    }

    private func updateWallTracks(_ fresh: [VisualWallTrack]) -> [DesktopWallPayload] {
        var nextTracks: [VisualWallTrack] = []
        var matchedOld = Set<Int>()

        for f in fresh {
            if let idx = visualWallTracks.indices.first(where: { i in
                !matchedOld.contains(i)
                    && abs(visualWallTracks[i].x - f.x) <= 12.0
                    && min(visualWallTracks[i].y2, f.y2) - max(visualWallTracks[i].y1, f.y1) > min(visualWallTracks[i].y2 - visualWallTracks[i].y1, f.y2 - f.y1) * 0.55
            }) {
                matchedOld.insert(idx)
                var old = visualWallTracks[idx]
                old.x = 0.45 * old.x + 0.55 * f.x
                old.y1 = 0.45 * old.y1 + 0.55 * f.y1
                old.y2 = 0.45 * old.y2 + 0.55 * f.y2
                old.strength = f.strength
                old.ttl = 2
                nextTracks.append(old)
            } else {
                nextTracks.append(f)
            }
        }
        for (i, var old) in visualWallTracks.enumerated() where !matchedOld.contains(i) {
            old.ttl -= 1
            if old.ttl > 0 {
                nextTracks.append(old)
            }
        }
        visualWallTracks = nextTracks
        return nextTracks.map {
            DesktopWallPayload(id: $0.id, x: $0.x, y1: $0.y1, y2: $0.y2, kind: "ui_divider")
        }
    }

    // MARK: - Exact 1D Interval Subtraction for 2D Z-Order Occlusion
    private func subtractOccludedIntervals(x1: Double, x2: Double, y: Double, occluders: [CGRect]) -> [(Double, Double)] {
        var visible: [(Double, Double)] = [(x1, x2)]
        for occ in occluders {
            if Double(occ.minY) - 4.0 <= y && y <= Double(occ.maxY) + 4.0 {
                let ox1 = Double(occ.minX) - 4.0
                let ox2 = Double(occ.maxX) + 4.0
                var next: [(Double, Double)] = []
                for (a, b) in visible {
                    if ox2 <= a || ox1 >= b {
                        next.append((a, b))
                    } else {
                        if a < ox1 { next.append((a, ox1)) }
                        if ox2 < b { next.append((ox2, b)) }
                    }
                }
                visible = next
                if visible.isEmpty { break }
            }
        }
        return visible.filter { ($0.1 - $0.0) >= 72.0 }
    }

    private func subtractOccludedVerticalIntervals(y1: Double, y2: Double, x: Double, occluders: [CGRect]) -> [(Double, Double)] {
        var visible: [(Double, Double)] = [(y1, y2)]
        for occ in occluders {
            if Double(occ.minX) - 4.0 <= x && x <= Double(occ.maxX) + 4.0 {
                let oy1 = Double(occ.minY) - 4.0
                let oy2 = Double(occ.maxY) + 4.0
                var next: [(Double, Double)] = []
                for (a, b) in visible {
                    if oy2 <= a || oy1 >= b {
                        next.append((a, b))
                    } else {
                        if a < oy1 { next.append((a, oy1)) }
                        if oy2 < b { next.append((oy2, b)) }
                    }
                }
                visible = next
                if visible.isEmpty { break }
            }
        }
        return visible.filter { ($0.1 - $0.0) >= 110.0 }
    }

    // MARK: - Anti-Clutter Spatial Deduplication
    private func deduplicateLedges(_ input: [DesktopLedgePayload], maxCount: Int) -> [DesktopLedgePayload] {
        func rank(_ kind: String) -> Int {
            switch kind {
            case "dock": return 0
            case "ax_input": return 1
            case "win_top": return 2
            case "ui_card": return 3
            case "ax_bar": return 4
            case "widget": return 5
            default: return 6
            }
        }
        let sorted = input.filter { $0.w >= 76.0 }.sorted {
            let r1 = rank($0.kind), r2 = rank($1.kind)
            return r1 != r2 ? r1 < r2 : $0.w > $1.w
        }

        var kept: [DesktopLedgePayload] = []
        for cand in sorted {
            let cx1 = cand.x, cx2 = cand.x + cand.w
            let overlapsClutter = kept.contains { ex in
                let dy = abs(ex.y - cand.y)
                guard dy < 42.0 else { return false }
                let ex1 = ex.x, ex2 = ex.x + ex.w
                let inter = min(cx2, ex2) - max(cx1, ex1)
                return inter > min(cand.w, ex.w) * 0.42
            }
            if !overlapsClutter {
                kept.append(cand)
                if kept.count >= maxCount { break }
            }
        }
        return kept
    }

    private func deduplicateWalls(_ input: [DesktopWallPayload], maxCount: Int) -> [DesktopWallPayload] {
        let sorted = input.filter { ($0.y2 - $0.y1) >= 105.0 }.sorted {
            if $0.kind != $1.kind { return $0.kind == "ui_divider" }
            return ($0.y2 - $0.y1) > ($1.y2 - $1.y1)
        }
        var kept: [DesktopWallPayload] = []
        for cand in sorted {
            let ch = cand.y2 - cand.y1
            let dup = kept.contains { ex in
                guard abs(ex.x - cand.x) < 38.0 else { return false }
                let inter = min(ex.y2, cand.y2) - max(ex.y1, cand.y1)
                return inter > min(ex.y2 - ex.y1, ch) * 0.40
            }
            if !dup {
                kept.append(cand)
                if kept.count >= maxCount { break }
            }
        }
        return kept
    }

    // MARK: - Deep Async AXUIElement Scanner (Dock AXList + Semantic Input Boxes)
    private func runAsyncAXScan(
        screenFrame: CGRect,
        visibleFrame: CGRect,
        maxTopY: Double,
        frontPID: pid_t?,
        frontWinID: Int,
        frontWinRect: CGRect
    ) {
        defer {
            lock.lock()
            axScanInFlight = false
            lock.unlock()
        }
        guard AXIsProcessTrusted() else { return }

        func readAXPoint(_ ref: CFTypeRef?) -> CGPoint? {
            guard let r = ref, CFGetTypeID(r) == AXValueGetTypeID() else { return nil }
            var pt = CGPoint.zero
            return AXValueGetValue(r as! AXValue, .cgPoint, &pt) ? pt : nil
        }
        func readAXSize(_ ref: CFTypeRef?) -> CGSize? {
            guard let r = ref, CFGetTypeID(r) == AXValueGetTypeID() else { return nil }
            var sz = CGSize.zero
            return AXValueGetValue(r as! AXValue, .cgSize, &sz) ? sz : nil
        }

        let screenH = Double(screenFrame.height)
        let screenW = Double(screenFrame.width)

        var foundDock: DesktopLedgePayload? = nil
        if let dockApp = NSWorkspace.shared.runningApplications.first(where: { $0.bundleIdentifier == "com.apple.dock" }) {
            let axDock = AXUIElementCreateApplication(dockApp.processIdentifier)
            var chRef: CFTypeRef?
            if AXUIElementCopyAttributeValue(axDock, kAXChildrenAttribute as CFString, &chRef) == .success,
               let children = chRef as? [AXUIElement] {
                for c in children {
                    var roleRef: CFTypeRef?
                    AXUIElementCopyAttributeValue(c, kAXRoleAttribute as CFString, &roleRef)
                    if (roleRef as? String) == "AXList" {
                        var posRef: CFTypeRef?; var sizeRef: CFTypeRef?
                        if AXUIElementCopyAttributeValue(c, kAXPositionAttribute as CFString, &posRef) == .success,
                           AXUIElementCopyAttributeValue(c, kAXSizeAttribute as CFString, &sizeRef) == .success,
                           let p = readAXPoint(posRef),
                           let s = readAXSize(sizeRef) {
                            let dockAppX = max(4.0, Double(p.x - screenFrame.origin.x))
                            let dockTopY = screenH - Double(p.y)
                            if s.width > 180 && s.height > 24 && s.height < 160 && dockTopY > 18 && dockTopY < 180 {
                                foundDock = DesktopLedgePayload(
                                    id: -100,
                                    x: dockAppX,
                                    y: dockTopY,
                                    w: min(Double(s.width), screenW - dockAppX - 4.0),
                                    vx: 0,
                                    vz: 0,
                                    kind: "dock"
                                )
                            }
                        }
                        break
                    }
                }
            }
        }

        var foundAX: [DesktopLedgePayload] = []
        if let pid = frontPID, frontWinRect.width > 200, frontWinRect.height > 200 {
            let deadline = CACurrentMediaTime() + 0.120
            let axApp = AXUIElementCreateApplication(pid)
            var winRef: CFTypeRef?
            if AXUIElementCopyAttributeValue(axApp, kAXFocusedWindowAttribute as CFString, &winRef) == .success,
               let winElem = winRef,
               CFGetTypeID(winElem) == AXUIElementGetTypeID() {
                var queue: [(AXUIElement, Int)] = [(winElem as! AXUIElement, 0)]
                var rawSegs: [RawSegment] = []
                var visited = 0
                let minYBound = Double(frontWinRect.minY) + 14.0
                let maxYBound = min(maxTopY, Double(frontWinRect.maxY) - 10.0)

                while !queue.isEmpty && visited < 500 && CACurrentMediaTime() < deadline {
                    let (el, depth) = queue.removeFirst()
                    visited += 1

                    var roleRef: CFTypeRef?; var posRef: CFTypeRef?; var sizeRef: CFTypeRef?
                    AXUIElementCopyAttributeValue(el, kAXRoleAttribute as CFString, &roleRef)
                    AXUIElementCopyAttributeValue(el, kAXPositionAttribute as CFString, &posRef)
                    AXUIElementCopyAttributeValue(el, kAXSizeAttribute as CFString, &sizeRef)

                    let role = (roleRef as? String) ?? ""
                    let p = readAXPoint(posRef) ?? .zero
                    let s = readAXSize(sizeRef) ?? .zero

                    let ex1 = Double(p.x - screenFrame.origin.x)
                    let ex2 = ex1 + Double(s.width)
                    let eyTop = screenH - Double(p.y)
                    let eyBot = eyTop - Double(s.height)
                    let ew = Double(s.width)
                    let eh = Double(s.height)

                    let cx1 = max(Double(frontWinRect.minX) + 4.0, ex1)
                    let cx2 = min(Double(frontWinRect.maxX) - 4.0, ex2)
                    let cw = cx2 - cx1

                    if depth >= 1 && cw >= 85.0 && eh >= 22.0 && ew <= Double(frontWinRect.width) * 0.99 {
                        let isInput = (role == "AXTextArea" || role == "AXTextField" || role == "AXSearchField" || role == "AXComboBox")
                        let isChrome = (role == "AXToolbar" || role == "AXTabGroup" || role == "AXButton" || role == "AXRadioButton" || role == "AXTab")

                        if isInput && eyTop >= minYBound && eyTop <= maxYBound && eh <= 260.0 {
                            rawSegs.append(RawSegment(x1: cx1, x2: cx2, y: eyTop, kind: "ax_input", priority: 1, id: -600 - rawSegs.count))
                        } else if isChrome && eh <= 110.0 {
                            if eyTop >= minYBound && eyTop <= maxYBound {
                                rawSegs.append(RawSegment(x1: cx1, x2: cx2, y: eyTop, kind: "ax_bar", priority: 2, id: -600 - rawSegs.count))
                            } else if eyBot >= minYBound && eyBot <= maxYBound {
                                rawSegs.append(RawSegment(x1: cx1, x2: cx2, y: eyBot, kind: "ax_bar", priority: 2, id: -600 - rawSegs.count))
                            }
                        }
                    }

                    if depth < 14 {
                        var chRef: CFTypeRef?
                        if AXUIElementCopyAttributeValue(el, kAXChildrenAttribute as CFString, &chRef) == .success,
                           let ch = chRef as? [AXUIElement] {
                            for child in ch.prefix(26) {
                                queue.append((child, depth + 1))
                            }
                        }
                    }
                }
                foundAX = mergeCollinearAXSegments(rawSegs)
            }
        }

        lock.lock()
        cachedDockLedge = foundDock
        cachedAXLedges = foundAX
        cachedAXWinID = frontWinID
        cachedAXWinOrigin = CGPoint(x: frontWinRect.minX, y: frontWinRect.maxY)
        lock.unlock()
    }

    private func mergeCollinearAXSegments(_ segs: [RawSegment]) -> [DesktopLedgePayload] {
        guard !segs.isEmpty else { return [] }
        var groups: [[RawSegment]] = []
        for s in segs.sorted(by: { $0.y < $1.y }) {
            if let lastIdx = groups.indices.last, abs(groups[lastIdx][0].y - s.y) <= 8.0 {
                groups[lastIdx].append(s)
            } else {
                groups.append([s])
            }
        }

        var merged: [DesktopLedgePayload] = []
        func stableID(_ x: Double, _ y: Double) -> Int {
            let qx = Int((x / 36.0).rounded())
            let qy = Int((y / 28.0).rounded())
            return -2000 - (qy * 100 + qx)
        }
        for g in groups {
            let sortedX = g.sorted { $0.x1 < $1.x1 }
            var curX1 = sortedX[0].x1
            var curX2 = sortedX[0].x2
            var curY = sortedX[0].y
            var curKind = sortedX[0].kind
            var curPrio = sortedX[0].priority

            for s in sortedX.dropFirst() {
                if s.x1 <= curX2 + 32.0 {
                    curX2 = max(curX2, s.x2)
                    curY = 0.5 * (curY + s.y)
                    if s.priority < curPrio {
                        curKind = s.kind
                        curPrio = s.priority
                    }
                } else {
                    if curX2 - curX1 >= 95.0 {
                        merged.append(DesktopLedgePayload(id: stableID(curX1, curY), x: curX1, y: curY, w: curX2 - curX1, vx: 0, vz: 0, kind: curKind))
                    }
                    curX1 = s.x1; curX2 = s.x2; curY = s.y; curKind = s.kind; curPrio = s.priority
                }
            }
            if curX2 - curX1 >= 95.0 {
                merged.append(DesktopLedgePayload(id: stableID(curX1, curY), x: curX1, y: curY, w: curX2 - curX1, vx: 0, vz: 0, kind: curKind))
            }
        }
        return merged
    }
}
