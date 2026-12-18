// Native macOS shell for Hermes Designer: a WKWebView window around the bundled web app,
// with autosave to Application Support and native Open/Save panels.
import Cocoa
import WebKit
import UniformTypeIdentifiers

final class AppDelegate: NSObject, NSApplicationDelegate, WKScriptMessageHandler, WKUIDelegate {
    var window: NSWindow!
    var webView: WKWebView!

    var supportDir: URL {
        // HERMES_SUPPORT_DIR (testing only) redirects all project/backup files away from the real Application Support folder.
        let override = ProcessInfo.processInfo.environment["HERMES_SUPPORT_DIR"]
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        let dir = override.map { URL(fileURLWithPath: $0, isDirectory: true) } ?? base.appendingPathComponent("Hermes Designer", isDirectory: true)
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir
    }
    var stateURL: URL { supportDir.appendingPathComponent("state.json") }
    var backupDir: URL {
        let dir = supportDir.appendingPathComponent("Backups", isDirectory: true)
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir
    }

    /// Copies the saved project to Backups/ unless it is already schema v3. Runs before the page loads,
    /// so nothing can overwrite an older project before a recoverable copy exists. Returns the backup path.
    func backupIfNeeded(_ text: String) -> String? {
        var label = "unreadable"
        if let data = text.data(using: .utf8),
           let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
            if let schema = obj["schema"] as? Int, schema == 3 { return nil }
            if let v = obj["version"] as? Int { label = "schema\(v)" } else { label = "unknown" }
        }
        let stamp = ISO8601DateFormatter().string(from: Date()).replacingOccurrences(of: ":", with: "-")
        let dest = backupDir.appendingPathComponent("state-\(stamp)-\(label).json")
        do {
            try FileManager.default.copyItem(at: stateURL, to: dest)
            return dest.path
        } catch {
            return nil
        }
    }

    func applicationDidFinishLaunching(_ note: Notification) {
        buildMenu()
        let content = WKUserContentController()
        content.add(self, name: "bridge")
        if let saved = try? String(contentsOf: stateURL, encoding: .utf8), let lit = jsStringLiteral(saved) {
            var js = "window.__HERMES_SAVED_TEXT__ = \(lit);"
            if let path = backupIfNeeded(saved), let p = jsStringLiteral(path) { js += " window.__HERMES_BACKUP__ = \(p);" }
            content.addUserScript(WKUserScript(source: js, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        }
        let cfg = WKWebViewConfiguration()
        cfg.userContentController = content
        webView = WKWebView(frame: .zero, configuration: cfg)
        webView.uiDelegate = self

        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1500, height: 940),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "Hermes Designer"
        window.minSize = NSSize(width: 1100, height: 700)
        window.contentView = webView
        window.center()
        window.setFrameAutosaveName("HermesDesignerMain")
        window.makeKeyAndOrderFront(nil)

        let web = Bundle.main.resourceURL!.appendingPathComponent("web", isDirectory: true)
        webView.loadFileURL(web.appendingPathComponent("index.html"), allowingReadAccessTo: web)
        NSApp.activate(ignoringOtherApps: true)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ app: NSApplication) -> Bool { true }

    // MARK: bridge

    func userContentController(_ c: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let body = message.body as? [String: Any], let action = body["action"] as? String else { return }
        switch action {
        case "save":
            if let data = body["data"] as? String { try? data.write(to: stateURL, atomically: true, encoding: .utf8) }
        case "export":
            let panel = NSSavePanel()
            panel.nameFieldStringValue = (body["name"] as? String) ?? "hermes-design.json"
            panel.canCreateDirectories = true
            panel.beginSheetModal(for: window) { resp in
                guard resp == .OK, let url = panel.url, let data = body["data"] as? String else { return }
                do { try data.write(to: url, atomically: true, encoding: .utf8) }
                catch { self.alert("Could not save: \(error.localizedDescription)") }
            }
        case "import":
            let panel = NSOpenPanel()
            panel.allowedContentTypes = [.json]
            panel.allowsMultipleSelection = false
            panel.beginSheetModal(for: window) { resp in
                guard resp == .OK, let url = panel.url, let text = try? String(contentsOf: url, encoding: .utf8) else { return }
                self.webView.callAsyncJavaScript("window.HermesApp.importJSON(t)", arguments: ["t": text], in: nil, in: .page) { _ in }
            }
        default: break
        }
    }

    // JS alert/confirm/prompt support for the page.
    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
        alert(message); completionHandler()
    }
    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let a = NSAlert(); a.messageText = message
        a.addButton(withTitle: "OK"); a.addButton(withTitle: "Cancel")
        completionHandler(a.runModal() == .alertFirstButtonReturn)
    }
    func webView(_ webView: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String, defaultText: String?, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (String?) -> Void) {
        let a = NSAlert(); a.messageText = prompt
        let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 260, height: 24))
        field.stringValue = defaultText ?? ""
        a.accessoryView = field
        a.addButton(withTitle: "OK"); a.addButton(withTitle: "Cancel")
        a.window.initialFirstResponder = field
        completionHandler(a.runModal() == .alertFirstButtonReturn ? field.stringValue : nil)
    }

    func alert(_ text: String) { let a = NSAlert(); a.messageText = text; a.runModal() }

    func jsStringLiteral(_ s: String) -> String? {
        guard let d = try? JSONSerialization.data(withJSONObject: [s]), let arr = String(data: d, encoding: .utf8) else { return nil }
        return String(arr.dropFirst().dropLast())
    }

    // MARK: menu (the Edit menu makes ⌘C/⌘V/⌘A work in text fields)

    func buildMenu() {
        let main = NSMenu()
        let appItem = NSMenuItem(); main.addItem(appItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "About Hermes Designer", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Hide Hermes Designer", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(withTitle: "Quit Hermes Designer", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu

        let fileItem = NSMenuItem(); main.addItem(fileItem)
        let file = NSMenu(title: "File")
        file.addItem(withTitle: "Reveal Project Backups in Finder", action: #selector(revealBackups), keyEquivalent: "")
        fileItem.submenu = file

        let editItem = NSMenuItem(); main.addItem(editItem)
        let edit = NSMenu(title: "Edit")
        edit.addItem(withTitle: "Undo", action: Selector(("undo:")), keyEquivalent: "z")
        edit.addItem(withTitle: "Redo", action: Selector(("redo:")), keyEquivalent: "Z")
        edit.addItem(.separator())
        edit.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = edit

        let viewItem = NSMenuItem(); main.addItem(viewItem)
        let view = NSMenu(title: "View")
        view.addItem(withTitle: "Reload", action: #selector(reload), keyEquivalent: "r")
        view.addItem(withTitle: "Enter Full Screen", action: #selector(NSWindow.toggleFullScreen(_:)), keyEquivalent: "f")
        viewItem.submenu = view

        let winItem = NSMenuItem(); main.addItem(winItem)
        let win = NSMenu(title: "Window")
        win.addItem(withTitle: "Minimize", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        win.addItem(withTitle: "Close", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        winItem.submenu = win
        NSApp.mainMenu = main
    }

    @objc func reload() { webView.reload() }
    @objc func revealBackups() { NSWorkspace.shared.activateFileViewerSelecting([backupDir]) }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
