// Story Engine Link: a small app for the Mac that lets Story Engine show a scene in a headset on its cable.
//
// It is a face and nothing more. Everything that is decided is decided in story-engine-live.py, which is inside it and
// which it starts: that says how things stand, the one thing to do next in its own words, and who asks to be let in, a
// line of JSON each time, and this shows it and says back what was pressed. (22 Dec 2026)
//
// Its window comes when it is opened by a person, and again each time it is opened; not when it starts with the Mac. It is
// in the Dock while its window is open or Live is on, and in the menu bar always. (30 Dec 2026)
import AppKit
import ServiceManagement

let name = "Story Engine Link"
let adbTerms = "https://developer.android.com/studio/terms"

final class Link: NSObject, NSApplicationDelegate {
    private var item: NSStatusItem!
    private let stands = NSMenuItem(title: "Starting…", action: nil, keyEquivalent: "")
    private let adbLine = NSMenuItem(title: "Get adb from Google…", action: #selector(askForAdb), keyEquivalent: "")
    private let login = NSMenuItem(title: "Start with my Mac", action: #selector(flipLogin), keyEquivalent: "")

    private var helper: Process?
    private var toHelper: FileHandle?
    private var heard = Data()
    // how often it has fallen since things last went well, and in all
    private var falls = 0, fell = 0, started = Date()
    private var ending = false
    private var live = false
    // the window, made as it is first shown, and what it shows
    private var window: StepWindow?
    private var step: [String: Any] = ["key": "", "how": "Starting…"]
    // the window that asks: the figures it shows, and what to show in it
    private var asking: (code: String, from: String, browser: String)?
    // which of its own two questions is up, since only one can be: "allow", "adb" or none
    private var up = ""

    // MARK: opening

    /// Whether the Mac opened it as it started, and not a person: it says so in what it opens an app with.
    private var byTheMac = false

    func applicationWillFinishLaunching(_ note: Notification) { byTheMac = byTheMac || startedWithTheMac() }

    func applicationDidFinishLaunching(_ note: Notification) {
        byTheMac = byTheMac || startedWithTheMac()
        // a newer copy opened while an older one runs takes its place
        let others = NSRunningApplication.runningApplications(withBundleIdentifier: Bundle.main.bundleIdentifier ?? "")
            .filter { $0 != .current }
        others.forEach { $0.terminate() }
        for _ in 0..<50 where others.contains(where: { !$0.isTerminated }) { RunLoop.current.run(until: Date() + 0.1) }

        if !inItsPlace() { return moveThere() }
        showInMenuBar()
        startWithTheMacAtFirst()
        startHelper()
        if !byTheMac { showWindow() }
    }

    private func startedWithTheMac() -> Bool {
        // 'oapp' with 'prdt' = 'lgit' (keyAELaunchedAsLogInItem)
        guard let how = NSAppleEventManager.shared().currentAppleEvent, how.eventID == 0x6F61_7070 else { return false }
        return how.paramDescriptor(forKeyword: 0x7072_6474)?.enumCodeValue == 0x6C67_6974
    }

    /// Opened again while it runs: from the Dock, Finder or Spotlight.
    func applicationShouldHandleReopen(_ app: NSApplication, hasVisibleWindows: Bool) -> Bool {
        if item != nil { showWindow() }
        return false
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
        let show = NSMenuItem(title: "Show Window", action: #selector(showWindow), keyEquivalent: "")
        adbLine.isHidden = true
        for line in [show, adbLine, login] { line.target = self }
        menu.addItem(show)
        menu.addItem(stands)
        menu.addItem(adbLine)
        menu.addItem(.separator())
        menu.addItem(login)
        menu.addItem(.separator())
        menu.addItem(NSMenuItem(title: "Quit " + name, action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q"))
        item.menu = menu
        NSApp.mainMenu = topMenu()
    }

    /// The menu along the top while it is in the Dock: what every Mac window answers to, and no more.
    private func topMenu() -> NSMenu {
        let all = NSMenu()
        for (title, lines) in [
            (name, [("Hide " + name, #selector(NSApplication.hide(_:)), "h"), ("Quit " + name, #selector(NSApplication.terminate(_:)), "q")]),
            ("Window", [("Close", #selector(NSWindow.performClose(_:)), "w"), ("Minimize", #selector(NSWindow.performMiniaturize(_:)), "m")]),
        ] {
            let menu = NSMenu(title: title), line = NSMenuItem(title: title, action: nil, keyEquivalent: "")
            for (words, does, key) in lines { menu.addItem(NSMenuItem(title: words, action: does, keyEquivalent: key)) }
            line.submenu = menu
            all.addItem(line)
        }
        return all
    }

    // MARK: its window, and the Dock

    @objc private func showWindow() {
        if window == nil {
            let w = StepWindow()
            w.pressed = { [weak self] in self?.pressed($0) }
            w.closed = { [weak self] in self?.placeInDock() }
            window = w
        }
        window?.show(step)
        window?.login(startsWithTheMac)
        placeInDock(opening: true)
        // (from the run loop: an app only just put in the Dock is not yet one that can come to the front)
        DispatchQueue.main.async { [weak self] in self?.window?.front() }
    }

    /// In the Dock while its window is open or Live is on. Never changed while a question is up, which would lose it.
    private func placeInDock(opening: Bool = false, again: Bool = true) {
        guard NSApp.modalWindow == nil else { return }
        let there: NSApplication.ActivationPolicy = opening || live || window?.isOpen == true ? .regular : .accessory
        if NSApp.activationPolicy() != there { NSApp.setActivationPolicy(there) }
        // (looked at once more a moment later: the Mac may be busy with a question of its own)
        if again { DispatchQueue.main.asyncAfter(deadline: .now() + 1) { [weak self] in self?.placeInDock(again: false) } }
    }

    private func pressed(_ button: String) {
        switch button {
        case "open": tell("open")
        case "adb": askForAdb()
        case "happened":
            if helper == nil { copy("Story Engine Link: its helper is not running. It fell \(fell) times.") } else { tell("what happened") }
        case "login": flipLogin()
        default: NSApp.terminate(nil)
        }
    }

    private func copy(_ words: String) {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(words, forType: .string)
        window?.copied()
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

    private var startsWithTheMac: Bool { SMAppService.mainApp.status == .enabled }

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
        window?.login(startsWithTheMac)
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
            started = Date()
            try p.run()
            helper = p
            toHelper = told.fileHandleForWriting
            if fell > 0 { tell("fell \(fell)") }
        } catch {
            NSLog("%@: the helper did not start: %@", name, error.localizedDescription)
            show(["key": "", "how": "It could not start", "title": "It could not start", "say": "A part of it is missing. Download it again from the headset button in Story Engine."])
        }
    }

    private func helperEnded() {
        helper = nil
        toHelper = nil
        if ending { return }
        // (one that stood for a minute was well; one that falls as it starts is given longer each time)
        if Date().timeIntervalSince(started) > 60 { falls = 0 }
        falls += 1
        fell += 1
        // what it asked went with it: the one started again knows nothing of those figures
        asking = nil
        if up == "allow" { NSApp.abortModal() }
        show(["key": "", "how": "Starting again…"])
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
            if let s = said["state"] as? [String: Any] {
                live = s["awake"] as? Bool ?? false
                placeInDock()
            }
            if let s = said["step"] as? [String: Any] { show(s) }
            if let words = said["happened"] as? String { copy(words) }
            if let a = said["ask"] as? [String: String], let code = a["code"] {
                asking = (code, a["from"] ?? "", a["browser"] ?? "a browser")
                // (from the run loop and not from here, so that what is heard while the window is up is still heard)
                perform(#selector(ask), with: nil, afterDelay: 0)
                // (somebody waits for this one; the other comes back with its button)
                if up == "adb" { NSApp.abortModal() }
            }
            if let code = said["over"] as? String, asking?.code == code {
                asking = nil
                if up == "allow" { NSApp.abortModal() }
            }
        }
    }

    /// The one thing to do next, in the window, and how things stand, in the menu's one line.
    private func show(_ s: [String: Any]) {
        step = s
        stands.title = s["how"] as? String ?? ""
        adbLine.isHidden = !["adb", "failed"].contains(s["key"] as? String ?? "")
        window?.show(s)
    }

    // MARK: what it asks

    private func front(_ a: NSAlert) {
        a.icon = NSApp.applicationIconImage
        a.window.level = .floating
        NSApp.activate(ignoringOtherApps: true)
    }

    private func run(_ a: NSAlert, _ which: String) -> NSApplication.ModalResponse {
        up = which
        defer { up = "" }
        return a.runModal()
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
            ? "Story Engine, or another page opened from this computer, in \(now.browser),"
            : "The page at \(now.from), in \(now.browser),"
        a.informativeText = "\(page) wants to show its scenes in the headset on your cable.\n\nPress Allow only if the headset box in Story Engine shows \(now.code)."
        let yes = a.addButton(withTitle: "Allow"), no = a.addButton(withTitle: "Don’t Allow")
        // Return lets nobody in by accident; Esc is no
        yes.keyEquivalent = ""
        no.keyEquivalent = "\u{1b}"
        front(a)
        let pressed = run(a, "allow")
        guard asking?.code == now.code else { return placeInDock() }
        asking = nil
        placeInDock()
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
        switch run(a, "adb") {
        case .alertFirstButtonReturn: tell("get adb")
        case .alertSecondButtonReturn: if let url = URL(string: adbTerms) { NSWorkspace.shared.open(url) }
        default: break
        }
        placeInDock()
    }
}

extension Link: NSMenuDelegate {
    func menuNeedsUpdate(_ menu: NSMenu) {
        login.state = startsWithTheMac ? .on : .off
    }
}

// MARK: - the window

/// What the window holds, laid out from the top down.
final class Sheet: NSView {
    var turned: (() -> Void)?
    override var isFlipped: Bool { true }
    override func viewDidChangeEffectiveAppearance() {
        super.viewDidChangeEffectiveAppearance()
        turned?()
    }
}

/// How things stand, the one thing to do next with its drawing, and the button that opens the scene in the headset. Every
/// word of it but the names of its buttons is the helper's.
final class StepWindow: NSObject, NSWindowDelegate {
    var pressed: (String) -> Void = { _ in }
    var closed: () -> Void = {}

    private static let wide: CGFloat = 360, tall: CGFloat = 418, side: CGFloat = 14
    private static let blue = NSColor(srgbRed: 0x3B / 255, green: 0x7F / 255, blue: 0xC4 / 255, alpha: 1)
    private static let green = NSColor(srgbRed: 0x34 / 255, green: 0xB2 / 255, blue: 0x4A / 255, alpha: 1)

    private let window: NSWindow
    private let sheet = Sheet(frame: NSRect(x: 0, y: 0, width: StepWindow.wide, height: StepWindow.tall))
    private let dot = NSBox(), how = NSTextField(labelWithString: "")
    private var parts: [NSBox] = []
    private let picture = NSImageView()
    private let title = NSTextField(labelWithString: ""), say = NSTextField(wrappingLabelWithString: "")
    private let opens = NSButton(), note = NSTextField(labelWithString: "")
    private let start = NSButton(), happened = NSButton(), quit = NSButton()
    private var step: [String: Any] = [:]
    private var copiedLast: Date?

    /// From the moment it is shown until it is closed: in the Dock as a small one, or with the app hidden, it is open still.
    private(set) var isOpen = false

    override init() {
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: StepWindow.wide, height: StepWindow.tall), styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
        super.init()
        window.title = name
        window.isReleasedWhenClosed = false
        window.collectionBehavior = .moveToActiveSpace
        window.delegate = self
        window.contentView = sheet
        fill()
        sheet.turned = { [weak self] in self?.draw() }
        window.center()
    }

    /// A plain field of one colour, which turns dark with the Mac by itself.
    private func field(_ box: NSBox, _ colour: NSColor, _ corner: CGFloat, _ at: NSRect) {
        box.boxType = .custom
        box.borderWidth = 0
        box.cornerRadius = corner
        box.fillColor = colour
        box.frame = at
        sheet.addSubview(box)
    }

    private func button(_ b: NSButton, _ words: String, _ does: Selector, _ at: NSRect) {
        b.title = words
        b.bezelStyle = .rounded
        b.target = self
        b.action = does
        b.frame = at
        sheet.addSubview(b)
    }

    private func fill() {
        let side = Self.side, wide = Self.wide, inside = side + 14, room = wide - 2 * (side + 14)
        field(dot, .tertiaryLabelColor, 4.5, NSRect(x: 0, y: 10, width: 9, height: 9))
        how.textColor = .secondaryLabelColor
        field(NSBox(), .controlBackgroundColor, 10, NSRect(x: side, y: 32, width: wide - 2 * side, height: 264))
        for i in 0..<5 {
            let one = (room - 16) / 5
            parts.append(NSBox())
            field(parts[i], .quaternaryLabelColor, 1.5, NSRect(x: inside + CGFloat(i) * (one + 4), y: 44, width: one, height: 3))
        }
        picture.imageScaling = .scaleProportionallyUpOrDown
        picture.setAccessibilityElement(false)
        title.font = .systemFont(ofSize: 18, weight: .bold)
        say.font = .systemFont(ofSize: 13)
        // (a colour made paler is fixed as it is made, and would stay black on a dark Mac: the words themselves are paler)
        say.textColor = .labelColor
        say.alphaValue = 0.75
        note.font = .systemFont(ofSize: 11)
        note.textColor = .secondaryLabelColor
        note.alignment = .center
        note.frame = NSRect(x: side, y: 340, width: wide - 2 * side, height: 15)
        for v in [how, picture, title, say, note] { sheet.addSubview(v) }
        button(opens, "Open it in the headset", #selector(pressOpen), NSRect(x: side - 6, y: 303, width: wide - 2 * side + 12, height: 34))
        let line = NSBox(frame: NSRect(x: 0, y: 366, width: wide, height: 1))
        line.boxType = .separator
        sheet.addSubview(line)
        start.setButtonType(.switch)
        start.title = "Start with my Mac"
        start.target = self
        start.action = #selector(pressStart)
        start.frame = NSRect(x: side, y: 382, width: 150, height: 20)
        sheet.addSubview(start)
        button(happened, "What happened", #selector(pressHappened), NSRect(x: 161, y: 377, width: 126, height: 30))
        button(quit, "Quit", #selector(pressQuit), NSRect(x: 285, y: 377, width: 68, height: 30))
        happened.toolTip = "Copies a short list of what it did, to paste to who helps you. Nothing of your story is in it."
    }

    func show(_ s: [String: Any]) {
        step = s
        draw()
    }

    private func draw() {
        let key = step["key"] as? String ?? "", at = step["at"] as? Int ?? 0
        let words = { (k: String) in self.step[k] as? String ?? "" }
        how.stringValue = words("how")
        how.sizeToFit()
        dot.fillColor = step["ok"] as? Bool == true ? Self.green : .tertiaryLabelColor
        let from = ((Self.wide - how.frame.width - 17) / 2).rounded()
        dot.setFrameOrigin(NSPoint(x: from, y: 10))
        how.setFrameOrigin(NSPoint(x: from + 17, y: 6))
        for (i, part) in parts.enumerated() {
            part.isHidden = at == 0
            part.fillColor = i < at ? Self.blue : .quaternaryLabelColor
        }
        let room = Self.wide - 2 * (Self.side + 14)
        var size = NSSize(width: 96, height: 96)
        if let art = image(words("art")) {
            picture.image = art
            let k = min(1, room / art.size.width)
            size = NSSize(width: art.size.width * k, height: art.size.height * k)
        } else {
            picture.image = NSApp.applicationIconImage
        }
        picture.frame = NSRect(x: ((Self.wide - size.width) / 2).rounded(), y: 56, width: size.width, height: size.height)
        var y = 56 + size.height + 8
        title.stringValue = words("title")
        title.sizeToFit()
        title.setFrameOrigin(NSPoint(x: Self.side + 12, y: y))
        y += title.frame.height + 3
        say.stringValue = words("say")
        say.preferredMaxLayoutWidth = room
        say.frame = NSRect(x: Self.side + 12, y: y, width: room + 4, height: say.sizeThatFits(NSSize(width: room + 4, height: 200)).height)
        // (adb is Google's: the button gets it, while it is missing)
        let adb = ["adb", "getting", "failed"].contains(key)
        opens.title = adb ? "Get adb from Google…" : "Open it in the headset"
        opens.isEnabled = adb ? key != "getting" : step["open"] as? Bool ?? false
        note.stringValue = words("note")
    }

    /// A step's drawing, made from the same one as Story Engine's box (draw.py): two pictures of it, light and dark.
    private func image(_ art: String) -> NSImage? {
        let dark = sheet.effectiveAppearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua
        guard !art.isEmpty, let file = Bundle.main.url(forResource: art + (dark ? "-dark" : ""), withExtension: "png", subdirectory: "art"),
              let image = NSImage(contentsOf: file), let dots = image.representations.first else { return nil }
        image.size = NSSize(width: dots.pixelsWide / 2, height: dots.pixelsHigh / 2)
        return image
    }

    func login(_ on: Bool) { start.state = on ? .on : .off }

    func copied() {
        let now = Date()
        copiedLast = now
        happened.title = "Copied"
        note.stringValue = "Copied. Paste it in a message to who helps you."
        DispatchQueue.main.asyncAfter(deadline: .now() + 4) { [weak self] in
            guard let me = self, me.copiedLast == now else { return }
            me.happened.title = "What happened"
            me.draw()
        }
    }

    func front() {
        isOpen = true
        if window.isMiniaturized { window.deminiaturize(nil) }
        window.makeKeyAndOrderFront(nil)
        window.orderFrontRegardless()
        comeForward(1)
    }

    /// An app that was in the menu bar alone is not always given the front the first time it asks: it asks again until it
    /// has it, for a second. (The newer way, activate() alone, may be refused.)
    private func comeForward(_ time: Int) {
        NSApp.activate(ignoringOtherApps: true)
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.1) { [weak self] in
            guard let me = self, me.isOpen, NSApp.modalWindow == nil else { return }
            if NSApp.isActive && me.window.isKeyWindow {
                if time > 1 { NSLog("%@: in front at the %d. asking", name, time) }
            } else if time < 10 {
                me.window.makeKeyAndOrderFront(nil)
                me.comeForward(time + 1)
            } else {
                NSLog("%@: it did not come to the front", name)
            }
        }
    }

    func windowWillClose(_ note: Notification) {
        isOpen = false
        // (it is still there as this is said)
        DispatchQueue.main.async { [weak self] in self?.closed() }
    }

    @objc private func pressOpen() { pressed(opens.title.hasPrefix("Get") ? "adb" : "open") }
    @objc private func pressStart() { pressed("login") }
    @objc private func pressHappened() { pressed("happened") }
    @objc private func pressQuit() { pressed("quit") }
}

let app = NSApplication.shared
let link = Link()
app.delegate = link
app.setActivationPolicy(.accessory)
app.run()
