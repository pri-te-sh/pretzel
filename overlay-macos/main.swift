import AVFoundation
import Cocoa
import Darwin
import WebKit

/// Find an available local TCP port, preferring `preferred` (8765) first.
private func findAvailablePort(preferred: UInt16 = 8765) -> UInt16 {
    func isFree(_ port: UInt16) -> Bool {
        let sock = socket(AF_INET, SOCK_STREAM, 0)
        guard sock >= 0 else { return false }
        defer { close(sock) }
        var yes: Int32 = 1
        setsockopt(sock, SOL_SOCKET, SO_REUSEADDR, &yes, socklen_t(MemoryLayout<Int32>.size))
        var addr = sockaddr_in()
        addr.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = port.bigEndian
        addr.sin_addr = in_addr(s_addr: inet_addr("127.0.0.1"))
        let res = withUnsafePointer(to: &addr) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                bind(sock, $0, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
        return res == 0
    }

    if isFree(preferred) {
        return preferred
    }
    for candidate in UInt16(8766)...UInt16(8820) {
        if isFree(candidate) {
            return candidate
        }
    }
    return preferred
}

final class PretzelDesktopApp: NSObject, NSApplicationDelegate, NSWindowDelegate, WKUIDelegate {
    private var studioWindow: NSWindow!
    private var studioWebView: WKWebView!
    private var overlayPanel: NSPanel!
    private var overlayWebView: WKWebView!
    private var statusItem: NSStatusItem!

    private var daemonProcess: Process?
    private let bundledDaemonURL: URL?
    private let resourcesURL: URL?
    private let port: UInt16
    private let baseURL: String
    private let isBundledApp: Bool

    private var daemonReady = false
    private var isPaused = false
    private var isMeetingMode = false

    override init() {
        let resURL = Bundle.main.resourceURL
        let candidate = resURL?.appendingPathComponent("daemon/PretzelDaemon")
        if let c = candidate, FileManager.default.isExecutableFile(atPath: c.path) {
            self.bundledDaemonURL = c
            self.resourcesURL = resURL
            self.isBundledApp = true
            if let envPort = ProcessInfo.processInfo.environment["UNSLOUCH_PORT"], let parsed = UInt16(envPort) {
                self.port = parsed
            } else {
                self.port = findAvailablePort(preferred: 8765)
            }
        } else {
            self.bundledDaemonURL = nil
            self.resourcesURL = nil
            self.isBundledApp = false
            let envPort = ProcessInfo.processInfo.environment["UNSLOUCH_PORT"] ?? "8765"
            self.port = UInt16(envPort) ?? 8765
        }
        self.baseURL = "http://127.0.0.1:\(self.port)"
        super.init()
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        setupMainMenu()
        setupStatusBar()
        setupStudioWindow()
        setupOverlayPanel()

        if isBundledApp {
            requestCameraPermissionIfNeeded()
            startBundledDaemon()
            showStudioWindow()
            waitForDaemonAndLoad(attempt: 0)
        } else {
            daemonReady = true
            loadOverlay()
            loadStudio()
        }

        NotificationCenter.default.addObserver(
            self,
            selector: #selector(screenDidChange),
            name: NSApplication.didChangeScreenParametersNotification,
            object: nil
        )
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        showStudioWindow()
        return true
    }

    func applicationWillTerminate(_ notification: Notification) {
        stopBundledDaemon()
    }

    private func requestCameraPermissionIfNeeded() {
        let status = AVCaptureDevice.authorizationStatus(for: .video)
        if status == .notDetermined {
            AVCaptureDevice.requestAccess(for: .video) { _ in }
        }
    }

    // MARK: - Bundled Python Daemon Lifecycle

    private func startBundledDaemon() {
        guard let execURL = bundledDaemonURL, let resURL = resourcesURL else { return }

        let proc = Process()
        proc.executableURL = execURL
        proc.currentDirectoryURL = execURL.deletingLastPathComponent()

        var env = ProcessInfo.processInfo.environment
        env["PRETZEL_RESOURCES_DIR"] = resURL.path
        env["UNSLOUCH_HOST"] = "127.0.0.1"
        env["UNSLOUCH_PORT"] = String(port)
        env["PYTHONUNBUFFERED"] = "1"
        proc.environment = env

        let logDir = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".unslouch")
        try? FileManager.default.createDirectory(at: logDir, withIntermediateDirectories: true)
        let logFile = logDir.appendingPathComponent("daemon.log")
        FileManager.default.createFile(atPath: logFile.path, contents: nil)
        if let fh = try? FileHandle(forWritingTo: logFile) {
            fh.seekToEndOfFile()
            proc.standardOutput = fh
            proc.standardError = fh
        }

        do {
            try proc.run()
            self.daemonProcess = proc
        } catch {
            NSLog("Pretzel failed to launch bundled daemon: %@", error.localizedDescription)
        }
    }

    private func stopBundledDaemon() {
        guard let proc = daemonProcess, proc.isRunning else { return }
        proc.terminate()
        let deadline = Date().addingTimeInterval(1.5)
        while proc.isRunning && Date() < deadline {
            Thread.sleep(forTimeInterval: 0.05)
        }
        if proc.isRunning {
            kill(proc.processIdentifier, SIGKILL)
        }
        daemonProcess = nil
    }

    private func waitForDaemonAndLoad(attempt: Int) {
        guard let url = URL(string: "\(baseURL)/api/health") else { return }
        var req = URLRequest(url: url)
        req.timeoutInterval = 0.8
        URLSession.shared.dataTask(with: req) { [weak self] _, response, _ in
            guard let self = self else { return }
            if let http = response as? HTTPURLResponse, http.statusCode == 200 {
                DispatchQueue.main.async {
                    self.daemonReady = true
                    self.loadStudio()
                    self.loadOverlay()
                }
                return
            }
            if attempt < 60 {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) {
                    self.waitForDaemonAndLoad(attempt: attempt + 1)
                }
            }
        }.resume()
    }

    // MARK: - Native Menu & Status Bar Tray

    private func setupMainMenu() {
        let mainMenu = NSMenu()
        let appMenuItem = NSMenuItem()
        mainMenu.addItem(appMenuItem)

        let appMenu = NSMenu(title: "Pretzel")
        appMenu.addItem(NSMenuItem(title: "Open Pretzel Studio", action: #selector(showStudioWindow), keyEquivalent: "o"))
        appMenu.addItem(NSMenuItem(title: "Reload Studio", action: #selector(reloadStudio), keyEquivalent: "r"))
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(NSMenuItem(title: "Close Window to Tray", action: #selector(hideStudioWindow), keyEquivalent: "w"))
        appMenu.addItem(NSMenuItem(title: "Quit Pretzel", action: #selector(quitApp), keyEquivalent: "q"))
        for item in appMenu.items { item.target = self }
        appMenuItem.submenu = appMenu

        // Standard Edit menu so Cmd+C / Cmd+V / Cmd+A work inside input fields!
        let editMenuItem = NSMenuItem()
        mainMenu.addItem(editMenuItem)
        let editMenu = NSMenu(title: "Edit")
        editMenu.addItem(NSMenuItem(title: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x"))
        editMenu.addItem(NSMenuItem(title: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c"))
        editMenu.addItem(NSMenuItem(title: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v"))
        editMenu.addItem(NSMenuItem(title: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a"))
        editMenuItem.submenu = editMenu

        NSApplication.shared.mainMenu = mainMenu
    }

    private func setupStatusBar() {
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        if let button = statusItem.button {
            button.title = "🥨 Pretzel"
        }

        let menu = NSMenu()
        menu.addItem(NSMenuItem(title: "Open Pretzel Studio", action: #selector(showStudioWindow), keyEquivalent: "o"))
        menu.addItem(NSMenuItem(title: "Open in Web Browser", action: #selector(openInBrowser), keyEquivalent: ""))
        menu.addItem(NSMenuItem.separator())
        menu.addItem(NSMenuItem(title: "Calibrate Sitting Posture", action: #selector(calibrateSitting), keyEquivalent: "c"))
        menu.addItem(NSMenuItem(title: "Calibrate Standing Posture", action: #selector(calibrateStanding), keyEquivalent: ""))
        menu.addItem(NSMenuItem(title: "Start 3-Step Desk Reset", action: #selector(startDeskReset), keyEquivalent: ""))
        menu.addItem(NSMenuItem(title: "Boop Buddy (Surprise!)", action: #selector(triggerSurprise), keyEquivalent: "s"))
        menu.addItem(NSMenuItem.separator())
        menu.addItem(NSMenuItem(title: "Toggle Meeting Mode (Shh)", action: #selector(toggleMeetingMode), keyEquivalent: "m"))
        menu.addItem(NSMenuItem(title: "Pause / Resume Monitoring", action: #selector(togglePause), keyEquivalent: "p"))
        menu.addItem(NSMenuItem(title: "Reload Overlay", action: #selector(reloadOverlay), keyEquivalent: ""))
        menu.addItem(NSMenuItem.separator())
        menu.addItem(NSMenuItem(title: "Quit Pretzel", action: #selector(quitApp), keyEquivalent: "q"))

        for item in menu.items {
            item.target = self
        }
        statusItem.menu = menu
    }

    // MARK: - Native Pretzel Studio Window

    private func setupStudioWindow() {
        let screenFrame = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let width = min(1420, max(1080, screenFrame.width - 60))
        let height = min(910, max(720, screenFrame.height - 50))
        let originX = screenFrame.origin.x + (screenFrame.width - width) * 0.5
        let originY = screenFrame.origin.y + (screenFrame.height - height) * 0.5

        studioWindow = NSWindow(
            contentRect: NSRect(x: originX, y: originY, width: width, height: height),
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        studioWindow.title = "Pretzel — Posture Studio"
        studioWindow.minSize = NSSize(width: 960, height: 680)
        studioWindow.backgroundColor = NSColor(calibratedRed: 0.980, green: 0.957, blue: 0.902, alpha: 1.0)
        studioWindow.isReleasedWhenClosed = false
        studioWindow.delegate = self

        let config = WKWebViewConfiguration()
        config.mediaTypesRequiringUserActionForPlayback = []

        studioWebView = WKWebView(frame: studioWindow.contentView!.bounds, configuration: config)
        studioWebView.autoresizingMask = [.width, .height]
        studioWebView.uiDelegate = self
        studioWindow.contentView?.addSubview(studioWebView)

        let bootHTML = """
        <!doctype html>
        <html>
        <head>
          <meta charset="utf-8" />
          <style>
            html, body {
              margin: 0; height: 100%; display: grid; place-items: center;
              background: #faf4e6;
              background-image: radial-gradient(rgba(22,22,26,0.09) 1.2px, transparent 1.2px);
              background-size: 20px 20px;
              font-family: -apple-system, BlinkMacSystemFont, sans-serif; color: #16161a;
            }
            .card {
              padding: 28px 36px; border-radius: 22px; background: #fffdf7;
              border: 3px solid #16161a; box-shadow: 7px 7px 0 #16161a; text-align: center;
            }
            h1 { margin: 0 0 8px; font-size: 28px; font-weight: 900; }
            p { margin: 0; font-size: 14px; font-weight: 700; color: #57534e; }
          </style>
        </head>
        <body>
          <div class="card">
            <h1>🥨 Pretzel</h1>
            <p>Waking up your local posture studio…</p>
          </div>
        </body>
        </html>
        """
        studioWebView.loadHTMLString(bootHTML, baseURL: nil)
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        // Hide cleanly to the menu bar tray instead of quitting Pretzel!
        hideStudioWindow()
        return false
    }

    func webView(
        _ webView: WKWebView,
        createWebViewWith configuration: WKWebViewConfiguration,
        for navigationAction: WKNavigationAction,
        windowFeatures: WKWindowFeatures
    ) -> WKWebView? {
        if let url = navigationAction.request.url {
            NSWorkspace.shared.open(url)
        }
        return nil
    }

    // MARK: - Floating Click-Through Companion Overlay

    private func setupOverlayPanel() {
        let frame = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        overlayPanel = NSPanel(
            contentRect: frame,
            styleMask: [.borderless, .nonactivatingPanel],
            backing: .buffered,
            defer: false
        )
        overlayPanel.isOpaque = false
        overlayPanel.backgroundColor = .clear
        overlayPanel.hasShadow = false
        overlayPanel.ignoresMouseEvents = true
        overlayPanel.level = .floating
        overlayPanel.hidesOnDeactivate = false
        overlayPanel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .ignoresCycle]

        let config = WKWebViewConfiguration()
        config.mediaTypesRequiringUserActionForPlayback = []

        overlayWebView = WKWebView(frame: overlayPanel.contentView!.bounds, configuration: config)
        overlayWebView.autoresizingMask = [.width, .height]
        overlayWebView.setValue(false, forKey: "drawsBackground")

        overlayPanel.contentView?.addSubview(overlayWebView)
        overlayPanel.orderFrontRegardless()
    }

    private func loadStudio() {
        guard daemonReady, let url = URL(string: baseURL) else { return }
        studioWebView.load(URLRequest(url: url))
    }

    private func loadOverlay() {
        guard daemonReady, let url = URL(string: "\(baseURL)/overlay") else { return }
        overlayWebView.load(URLRequest(url: url))
    }

    @objc private func screenDidChange() {
        guard let frame = NSScreen.main?.visibleFrame else { return }
        overlayPanel.setFrame(frame, display: true)
    }

    // MARK: - Menu Actions

    @objc private func showStudioWindow() {
        NSApplication.shared.setActivationPolicy(.regular)
        if daemonReady && studioWebView.url == nil {
            loadStudio()
        }
        studioWindow.makeKeyAndOrderFront(nil)
        NSApplication.shared.activate(ignoringOtherApps: true)
    }

    @objc private func hideStudioWindow() {
        studioWindow.orderOut(nil)
        NSApplication.shared.setActivationPolicy(.accessory)
    }

    @objc private func reloadStudio() {
        if daemonReady {
            loadStudio()
        }
    }

    @objc private func openInBrowser() {
        guard let url = URL(string: baseURL) else { return }
        NSWorkspace.shared.open(url)
    }

    @objc private func triggerSurprise() {
        postJSON(path: "/api/demo/trigger", body: ["action": "surprise"])
    }

    @objc private func calibrateSitting() {
        postJSON(path: "/api/calibrate/sitting", body: [:])
    }

    @objc private func calibrateStanding() {
        postJSON(path: "/api/calibrate/standing", body: [:])
    }

    @objc private func startDeskReset() {
        postJSON(path: "/api/coach/start", body: ["routine": true])
        showStudioWindow()
    }

    @objc private func toggleMeetingMode() {
        isMeetingMode.toggle()
        postJSON(path: "/api/settings", body: ["meeting_mode": isMeetingMode])
        updateStatusTitle()
    }

    @objc private func togglePause() {
        isPaused.toggle()
        postJSON(path: isPaused ? "/api/pause" : "/api/resume", body: [:])
        updateStatusTitle()
    }

    private func updateStatusTitle() {
        if isPaused {
            statusItem.button?.title = "😴 Pretzel"
        } else if isMeetingMode {
            statusItem.button?.title = "🔕 Pretzel"
        } else {
            statusItem.button?.title = "🥨 Pretzel"
        }
    }

    @objc private func reloadOverlay() {
        loadOverlay()
    }

    @objc private func quitApp() {
        stopBundledDaemon()
        NSApplication.shared.terminate(nil)
    }

    private func postJSON(path: String, body: [String: Any]) {
        guard let url = URL(string: "\(baseURL)\(path)") else { return }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try? JSONSerialization.data(withJSONObject: body)
        URLSession.shared.dataTask(with: req).resume()
    }
}

let app = NSApplication.shared
let delegate = PretzelDesktopApp()
app.setActivationPolicy(.accessory)
app.delegate = delegate
app.run()
