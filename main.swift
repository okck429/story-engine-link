// Story Engine Link: a small app in the Mac's menu bar that lets Story Engine show a scene in a headset on its cable.
//
// It is a face and nothing more. Everything that is decided is decided in story-engine-live.py, which is inside it and
// which it starts: that says how things stand and who asks to be let in, a line of JSON each time, and this shows it and
// says back what was pressed. (22 Dec 2026)
import AppKit
import ServiceManagement

let name = "Story Engine Link"
let adbTerms = "https://developer.android.com/studio/terms"

final class Link: NSObject, NSApplicationDelegate {
    private var item: NSStatusItem!
    private let stands = NSMenuItem(title: "Opening…", action: nil, keyEquivalent: "")
    private let adbLine = NSMenuItem(title: "Get adb from Google…", action: #selector(askForAdb), keyEquivalent: "")
    private let login = NSMenuItem(title: "Start with my Mac", action: #selector(flipLogin), keyEquivalent: "")

    private var helper: Process?
    private var toHelper: FileHandle?
    private var heard = Data()
    private var falls = 0
    private var ending = false
    // the window that asks: the figures it shows, and what to show in it
    private var asking: (code: String, from: String, browser: String)?
    private var adbAsked = false

    // MARK: opening

    func applicationDidFinishLaunching(_ note: Notification) {
        // a newer copy opened while an older one runs takes its place
        let others = NSRunningApplication.runningApplications(withBundleIdentifier: Bundle.main.bundleIdentifier ?? "")
            .filter { $0 != .current }
        others.forEach { $0.terminate() }
        for _ in 0..<50 where others.contains(where: { !$0.isTerminated }) { RunLoop.current.run(until: Date() + 0.1) }

        if !inItsPlace() { return moveThere() }
        showInMenuBar()
        startWithTheMacAtFirst()
        startHelper()
    }

    func applicationWillTerminate(_ note: Notification) {
        ending = true
        guard let p = helper, p.isRunning else { return }
        // the helper stops by itself as this line closes
        try? toHelper?.close()
        for _ in 0..<30 where p.isRunning { usleep(100_000) }
        if p.isRunning { p.terminate() }
    }

    private func showInMenuBar() {
        item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        item.button?.image = headset()
        item.button?.toolTip = name
        item.button?.setAccessibilityLabel(name)
        let menu = NSMenu()
        menu.autoenablesItems = false
        menu.delegate = self
        stands.isEnabled = false
        adbLine.isHidden = true
        for line in [adbLine, login] { line.target = self }
        menu.addItem(stands)
        menu.addItem(adbLine)
        menu.addItem(.separator())
        menu.addItem(login)
        menu.addItem(.separator())
        menu.addItem(NSMenuItem(title: "Quit " + name, action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q"))
        item.menu = menu
    }

    /// The headset of Story Engine's own button, drawn in the menu bar's colour.
    private func headset() -> NSImage {
        let image = NSImage(size: NSSize(width: 20, height: 16), flipped: true) { _ in
            let p = NSBezierPath()
            p.move(to: NSPoint(x: 3.5, y: 3.5))
            p.line(to: NSPoint(x: 16.5, y: 3.5))
            p.curve(to: NSPoint(x: 18.5, y: 5.5), controlPoint1: NSPoint(x: 17.6, y: 3.5), controlPoint2: NSPoint(x: 18.5, y: 4.4))
            p.line(to: NSPoint(x: 18.5, y: 10))
            p.curve(to: NSPoint(x: 16, y: 12.5), controlPoint1: NSPoint(x: 18.5, y: 11.4), controlPoint2: NSPoint(x: 17.4, y: 12.5))
            p.line(to: NSPoint(x: 13.6, y: 12.5))
            p.line(to: NSPoint(x: 11.4, y: 10.1))
            p.curve(to: NSPoint(x: 8.6, y: 10.1), controlPoint1: NSPoint(x: 10.6, y: 9.2), controlPoint2: NSPoint(x: 9.4, y: 9.2))
            p.line(to: NSPoint(x: 6.4, y: 12.5))
            p.line(to: NSPoint(x: 4, y: 12.5))
            p.curve(to: NSPoint(x: 1.5, y: 10), controlPoint1: NSPoint(x: 2.6, y: 12.5), controlPoint2: NSPoint(x: 1.5, y: 11.4))
            p.line(to: NSPoint(x: 1.5, y: 5.5))
            p.curve(to: NSPoint(x: 3.5, y: 3.5), controlPoint1: NSPoint(x: 1.5, y: 4.4), controlPoint2: NSPoint(x: 2.4, y: 3.5))
            p.close()
            p.lineWidth = 1.5
            p.lineJoinStyle = .round
            NSColor.black.setStroke()
            p.stroke()
            return true
        }
        image.isTemplate = true
        return image
    }

    // MARK: its place on the Mac

    private let places = ["/Applications", NSHomeDirectory() + "/Applications"]

    private func inItsPlace() -> Bool {
        places.contains { Bundle.main.bundlePath.hasPrefix($0 + "/") }
    }

    /// Opened from Downloads, it cannot start with the Mac: the Mac runs such an app from a place that is gone the next
    /// time. So it offers to put itself in Applications, and goes on from there.
    private func moveThere() {
        let a = NSAlert()
        a.messageText = "Move \(name) to Applications?"
        a.informativeText = "It has to stay in one place to start with your Mac. You can throw the download away after."
        a.addButton(withTitle: "Move to Applications")
        a.addButton(withTitle: "Quit")
        front(a)
        guard a.runModal() == .alertFirstButtonReturn else { return NSApp.terminate(nil) }
        let files = FileManager.default
        for place in places {
            let there = URL(fileURLWithPath: place).appendingPathComponent(name + ".app")
            let new = URL(fileURLWithPath: place).appendingPathComponent("." + name + ".new")
            do {
                try files.createDirectory(atPath: place, withIntermediateDirectories: true)
                try? files.removeItem(at: new)
                try files.copyItem(at: Bundle.main.bundleURL, to: new)
                // the person has just opened it past the Mac's own question, and said to put it here
                let free = Process()
                free.executableURL = URL(fileURLWithPath: "/usr/bin/xattr")
                free.arguments = ["-dr", "com.apple.quarantine", new.path]
                try free.run()
                free.waitUntilExit()
                // an older one goes to the Trash, where it can be got back
                if files.fileExists(atPath: there.path) { try files.trashItem(at: there, resultingItemURL: nil) }
                try files.moveItem(at: new, to: there)
            } catch {
                NSLog("%@: moving to %@: %@", name, place, error.localizedDescription)
                try? files.removeItem(at: new)
                continue
            }
            let how = NSWorkspace.OpenConfiguration()
            how.createsNewApplicationInstance = true
            NSWorkspace.shared.openApplication(at: there, configuration: how) { _, _ in
                DispatchQueue.main.async { NSApp.terminate(nil) }
            }
            return
        }
        say("It could not be moved", "Drag \(name) from Downloads into your Applications folder, then open it there.")
        NSApp.terminate(nil)
    }

    // MARK: starting with the Mac

    /// On from the first time it is opened, once; after that it is as the person left it.
    private func startWithTheMacAtFirst() {
        let kept = UserDefaults.standard
        if kept.bool(forKey: "startsWithMacAsked") { return }
        kept.set(true, forKey: "startsWithMacAsked")
        do { try SMAppService.mainApp.register() } catch { NSLog("%@: start with my Mac: %@", name, error.localizedDescription) }
    }

    @objc private func flipLogin() {
        do {
            if SMAppService.mainApp.status == .enabled {
                try SMAppService.mainApp.unregister()
            } else {
                try SMAppService.mainApp.register()
            }
        } catch {
            NSLog("%@: start with my Mac: %@", name, error.localizedDescription)
        }
        // switched off in System Settings, only the person can switch it on, and only there
        if SMAppService.mainApp.status == .requiresApproval { SMAppService.openSystemSettingsLoginItems() }
    }

    // MARK: the helper

    private func startHelper() {
        #if arch(arm64)
        let kind = "arm64"
        #else
        let kind = "x86_64"
        #endif
        guard let inside = Bundle.main.resourceURL else { return }
        let p = Process(), said = Pipe(), told = Pipe()
        p.executableURL = inside.appendingPathComponent("python-\(kind)/bin/python3")
        // (-I: nothing but its own Python and this one file is read; -B: nothing is written inside the app)
        p.arguments = ["-I", "-B", inside.appendingPathComponent("story-engine-live.py").path, "from-app"]
        p.environment = [
            "HOME": NSHomeDirectory(), "USER": NSUserName(), "TMPDIR": NSTemporaryDirectory(), "LANG": "en_US.UTF-8",
            "PATH": "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin",
        ]
        p.standardInput = told
        p.standardOutput = said
        p.standardError = FileHandle.nullDevice
        heard = Data()
        said.fileHandleForReading.readabilityHandler = { [weak self] from in
            let data = from.availableData
            if data.isEmpty { from.readabilityHandler = nil }
            DispatchQueue.main.async { self?.hear(data) }
        }
        p.terminationHandler = { [weak self] _ in DispatchQueue.main.async { self?.helperEnded() } }
        do {
            try p.run()
            helper = p
            toHelper = told.fileHandleForWriting
        } catch {
            NSLog("%@: the helper did not start: %@", name, error.localizedDescription)
            stands.title = "It could not start. Download it again"
        }
    }

    private func helperEnded() {
        helper = nil
        toHelper = nil
        if ending { return }
        falls += 1
        stands.title = "Starting again…"
        DispatchQueue.main.asyncAfter(deadline: .now() + Double(min(falls * 2, 30))) { [weak self] in
            if let me = self, !me.ending { me.startHelper() }
        }
    }

    private func tell(_ words: String) {
        try? toHelper?.write(contentsOf: Data((words + "\n").utf8))
    }

    private func hear(_ data: Data) {
        heard.append(data)
        while let end = heard.firstIndex(of: 10) {
            let line = Data(heard[heard.startIndex..<end])
            heard = Data(heard[heard.index(after: end)...])
            guard let said = (try? JSONSerialization.jsonObject(with: line)) as? [String: Any] else { continue }
            if let s = said["state"] as? [String: Any] { show(s) }
            if let who = said["taken"] as? String {
                stands.title = who == "helper" ? "Close the helper that is open in Terminal" : "Another program is using port 8777"
            }
            if let a = said["ask"] as? [String: String], let code = a["code"] {
                asking = (code, a["from"] ?? "", a["browser"] ?? "a browser")
                // (from the run loop and not from here, so that what is heard while the window is up is still heard)
                perform(#selector(ask), with: nil, afterDelay: 0)
            }
            if let code = said["over"] as? String, asking?.code == code {
                asking = nil
                NSApp.abortModal()
            }
            if let adb = said["adb"] as? String { adbSaid(adb) }
        }
    }

    /// How things stand, in the menu's one line.
    private func show(_ s: [String: Any]) {
        falls = 0
        let adb = s["adb"] as? Bool ?? false
        adbLine.isHidden = adb
        if !adb {
            stands.title = "adb is missing, so no headset can be reached"
            if !adbAsked {
                adbAsked = true
                perform(#selector(askForAdb), with: nil, afterDelay: 0)
            }
        } else if !(s["awake"] as? Bool ?? false) {
            stands.title = "Ready. Switch Live on in Story Engine"
        } else {
            switch s["headset"] as? String ?? "" {
            case "ready": stands.title = "\(s["name"] as? String ?? "Headset") found"
            case "unauthorized": stands.title = "Press Allow USB debugging in the headset"
            default: stands.title = "No headset on a cable"
            }
        }
    }

    // MARK: windows

    private func front(_ a: NSAlert) {
        a.icon = NSApp.applicationIconImage
        a.window.level = .floating
        NSApp.activate(ignoringOtherApps: true)
    }

    private func say(_ what: String, _ more: String) {
        let a = NSAlert()
        a.messageText = what
        a.informativeText = more
        front(a)
        a.runModal()
    }

    /// The one way in for a browser: a person, here, on the Mac.
    @objc private func ask() {
        guard let now = asking else { return }
        let a = NSAlert()
        a.messageText = "Let Story Engine use your headset?"
        let page = now.from.isEmpty
            ? "A page in \(now.browser) with no web address, as Story Engine opened from a file has none,"
            : "The page at \(now.from), in \(now.browser),"
        a.informativeText = "\(page) wants to show its scenes in the headset on your cable.\n\nPress Allow only if the headset box in Story Engine shows \(now.code)."
        let yes = a.addButton(withTitle: "Allow"), no = a.addButton(withTitle: "Don’t Allow")
        // Return lets nobody in by accident; Esc is no
        yes.keyEquivalent = ""
        no.keyEquivalent = "\u{1b}"
        front(a)
        let pressed = a.runModal()
        guard asking?.code == now.code else { return }
        asking = nil
        tell((pressed == .alertFirstButtonReturn ? "allow " : "refuse ") + now.code)
    }

    /// adb is Google's own, and its licence lets nobody else hand it on: each person gets it from Google.
    @objc private func askForAdb() {
        let a = NSAlert()
        a.messageText = "Get adb from Google?"
        a.informativeText = "adb is the small tool that talks to the headset, and it is not on this Mac yet. \(name) gets it from Google and keeps it for itself. By pressing Get It you agree to Google’s terms."
        a.addButton(withTitle: "Get It")
        a.addButton(withTitle: "Read the Terms")
        a.addButton(withTitle: "Not Now")
        front(a)
        switch a.runModal() {
        case .alertFirstButtonReturn: tell("get adb")
        case .alertSecondButtonReturn: if let url = URL(string: adbTerms) { NSWorkspace.shared.open(url) }
        default: break
        }
    }

    private func adbSaid(_ word: String) {
        adbLine.isEnabled = word != "getting"
        if word == "getting" { stands.title = "Getting adb from Google…" }
        if word == "failed" {
            stands.title = "adb did not arrive"
            perform(#selector(adbFailed), with: nil, afterDelay: 0)
        }
    }

    @objc private func adbFailed() {
        say("adb did not arrive", "Check that this Mac is online, then choose Get adb from Google… in the menu.")
    }
}

extension Link: NSMenuDelegate {
    func menuNeedsUpdate(_ menu: NSMenu) {
        login.state = SMAppService.mainApp.status == .enabled ? .on : .off
    }
}

let app = NSApplication.shared
let link = Link()
app.delegate = link
app.setActivationPolicy(.accessory)
app.run()
